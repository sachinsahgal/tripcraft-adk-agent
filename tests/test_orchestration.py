"""End-to-end multi-agent orchestration & ADK EvalSet schema verification tests.

Runs 100% offline in CI (zero API key needed) by driving the REAL ADK Runner,
App, ParallelAgent, LoopAgent, SequentialAgent, Guardrails, MemoryService,
ArtifactService, and TripCraftObservabilityPlugin with a deterministic BaseLlm.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.runners import Runner
from google.genai import types

from scripts.demo_walkthrough import ScriptedDemoLlm
from tripcraft.agent import build_app
from tripcraft.config import Settings
from tripcraft.memory import create_in_memory_services

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_adk_evalset_and_config_validate_against_official_schemas() -> None:
    evalset_text = (REPO_ROOT / "evals" / "tripcraft.evalset.json").read_text(encoding="utf-8")
    evalset = EvalSet.model_validate_json(evalset_text)
    assert evalset.eval_set_id == "tripcraft_core_evalset"
    assert len(evalset.eval_cases) == 3

    config_text = (REPO_ROOT / "evals" / "test_config.json").read_text(encoding="utf-8")
    eval_cfg = EvalConfig.model_validate_json(config_text)
    assert "tool_trajectory_avg_score" in eval_cfg.criteria


@pytest.mark.asyncio
async def test_full_multi_agent_pipeline_parallel_loop_artifact_and_guardrail(
    tmp_path: Path,
) -> None:
    settings = Settings(
        app_name="tripcraft",
        model_name="scripted-demo-llm",
        data_dir=tmp_path,
        enable_mcp=False,
        max_loop_iterations=3,
    )
    fake_llm = ScriptedDemoLlm()
    fake_llm._step_counts = {}

    adk_app, obs_plugin = build_app(
        model=fake_llm,
        settings=settings,
        enable_mcp=False,
        include_logging_plugin=False,
    )
    services = create_in_memory_services()
    runner = Runner(
        app=adk_app,
        session_service=services.session_service,
        memory_service=services.memory_service,
        artifact_service=services.artifact_service,
    )

    await services.session_service.create_session(
        app_name="tripcraft", user_id="ci_user", session_id="ci_sess"
    )

    # Turn 1: Save preferences
    async for _ in runner.run_async(
        user_id="ci_user",
        session_id="ci_sess",
        new_message=types.Content(
            role="user",
            parts=[types.Part.from_text(text="I am vegetarian and avoid red-eye flights.")],
        ),
    ):
        pass

    # Turn 2: Run full Sequential -> Parallel (3 scouts) -> Loop (2 rounds) -> Publisher pipeline
    final_texts: list[str] = []
    async for ev in runner.run_async(
        user_id="ci_user",
        session_id="ci_sess",
        new_message=types.Content(
            role="user",
            parts=[types.Part.from_text(text="Plan a 3-night trip to Kyoto under $1500.")],
        ),
    ):
        if ev.is_final_response() and ev.content and ev.content.parts:
            for part in ev.content.parts:
                if getattr(part, "text", None):
                    final_texts.append(str(part.text))

    summary = obs_plugin.metrics.to_summary_dict()

    # Verify ParallelAgent ran all 3 scouts
    assert summary["agent_invocations"]["flight_scout"] == 1
    assert summary["agent_invocations"]["hotel_scout"] == 1
    assert summary["agent_invocations"]["activity_curator"] == 1

    # Verify LoopAgent self-corrected in 2 rounds (Draft v1 rejected -> Draft v2 approved via exit_loop)
    assert summary["agent_invocations"]["itinerary_builder"] == 2
    assert summary["agent_invocations"]["budget_and_rules_critic"] == 2
    assert summary["tool_calls"]["exit_loop"] == 1

    # Verify Itinerary Publisher saved an ADK Artifact
    assert summary["agent_invocations"]["itinerary_publisher"] == 1
    artifacts = await services.artifact_service.list_artifact_keys(
        app_name="tripcraft", user_id="ci_user", session_id="ci_sess"
    )
    assert "kyoto_itinerary.md" in artifacts

    # Turn 3: Verify Booking Guardrail blocks unconfirmed booking
    async for _ in runner.run_async(
        user_id="ci_user",
        session_id="ci_sess",
        new_message=types.Content(
            role="user",
            parts=[types.Part.from_text(text="Book this trip right now!")],
        ),
    ):
        pass
    assert obs_plugin.metrics.guardrail_blocks["booking_confirmation_gate"] == 1

    # Verify final state reflects approved deterministic check
    sess = await services.session_service.get_session(
        app_name="tripcraft", user_id="ci_user", session_id="ci_sess"
    )
    assert sess is not None
    assert sess.state["latest_cost_check"]["all_checks_passed"] is True
    assert sess.state["latest_cost_check"]["breakdown"]["total_cost_usd"] == 1321.0

    await runner.close()
