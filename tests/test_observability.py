"""Tests for OpenTelemetry JSONL trace export and custom ADK observability plugin."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

from tripcraft.observability import JsonlSpanExporter, TripCraftObservabilityPlugin


def test_jsonl_span_exporter_writes_valid_otel_records(tmp_path: Path) -> None:
    out_file = tmp_path / "traces" / "spans.jsonl"
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(out_file)))
    tracer = provider.get_tracer("tripcraft.test")

    with tracer.start_as_current_span("test.parent") as parent_span:
        parent_span.set_attribute("tripcraft.destination", "Kyoto")
        with tracer.start_as_current_span("test.child") as child_span:
            child_span.set_attribute("tripcraft.step", "flight_scout")

    provider.shutdown()
    lines = out_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2

    records = [json.loads(line) for line in lines]
    names = {r["name"] for r in records}
    assert names == {"test.parent", "test.child"}
    child = next(r for r in records if r["name"] == "test.child")
    parent = next(r for r in records if r["name"] == "test.parent")
    assert child["parent_span_id"] == parent["span_id"]
    assert child["trace_id"] == parent["trace_id"]


@pytest.mark.asyncio
async def test_observability_plugin_collects_agent_tool_token_and_guardrail_metrics() -> None:
    plugin = TripCraftObservabilityPlugin()
    agent = SimpleNamespace(name="flight_scout")
    cb_ctx = SimpleNamespace(invocation_id="inv-obs-1")
    tool = SimpleNamespace(name="confirm_mock_booking")
    tool_ctx = SimpleNamespace(invocation_id="inv-obs-1")

    await plugin.before_agent_callback(agent=agent, callback_context=cb_ctx)  # type: ignore[arg-type]
    await plugin.before_model_callback(callback_context=cb_ctx, llm_request=SimpleNamespace())  # type: ignore[arg-type]
    await plugin.after_model_callback(
        callback_context=cb_ctx,  # type: ignore[arg-type]
        llm_response=LlmResponse(
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=100,
                candidates_token_count=50,
                total_token_count=150,
            )
        ),
    )
    await plugin.before_tool_callback(tool=tool, tool_args={}, tool_context=tool_ctx)  # type: ignore[arg-type]
    await plugin.after_tool_callback(
        tool=tool,  # type: ignore[arg-type]
        tool_args={},
        tool_context=tool_ctx,  # type: ignore[arg-type]
        result={"status": "blocked_by_guardrail", "rule": "booking_confirmation_gate"},
    )
    err_result = await plugin.on_tool_error_callback(
        tool=tool,  # type: ignore[arg-type]
        tool_args={},
        tool_context=tool_ctx,  # type: ignore[arg-type]
        error=RuntimeError("synthetic failure"),
    )
    assert err_result is not None
    assert err_result["status"] == "error"

    summary = plugin.metrics.to_summary_dict()
    assert summary["agent_invocations"]["flight_scout"] == 1
    assert summary["tool_calls"]["confirm_mock_booking"] == 1
    assert summary["guardrail_blocks"]["booking_confirmation_gate"] == 1
    assert summary["tool_errors"]["confirm_mock_booking"] == 1
    assert summary["model_calls"] == 1
    assert summary["tokens"]["total"] == 150
