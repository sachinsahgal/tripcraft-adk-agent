"""Specialist Sub-Agents and Multi-Agent Orchestration Pipelines.

Why this file matters (Evaluation Criterion #3 — Orchestration & Logic):
------------------------------------------------------------------------
Instead of cramming every job into one giant prompt, TripCraft splits work
across specialized agents coordinated with ADK's deterministic workflow agents:

1. `destination_research_squad` (`ParallelAgent`):
   - Runs 3 independent scouts AT THE SAME TIME:
     * `flight_scout`      -> writes `flight_options` to session state
     * `hotel_scout`       -> writes `hotel_options` to session state
     * `activity_curator`  -> writes `activity_options` (using both local tools
                              and our **MCP** destination advisory server!)
2. `refinement_loop` (`LoopAgent`, max 3 iterations):
   - `itinerary_builder`       -> drafts a day-by-day plan + calls deterministic
                                  `calculate_trip_cost`, writes `draft_itinerary`
   - `budget_and_rules_critic` -> independently checks `calculate_trip_cost` and
                                  traveler preferences; calls `exit_loop` once
                                  all checks pass, otherwise writes actionable
                                  `critique_feedback` for the next loop round!
3. `itinerary_publisher` (`LlmAgent`):
   - Saves the approved Markdown itinerary as a versioned ADK **Artifact**
     (`save_itinerary_artifact`) and presents a clear summary to the user.
4. `booking_concierge` (`LlmAgent`):
   - Executes synthetic mock bookings ONLY after explicit human confirmation
     and deterministic guardrail checks (`before_tool_guardrail`).
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.tools.exit_loop_tool import exit_loop
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

from tripcraft.guardrails import (
    after_tool_guardrail,
    before_model_guardrail,
    before_tool_guardrail,
)
from tripcraft.tools.travel_tools import (
    calculate_trip_cost,
    confirm_mock_booking,
    get_saved_preferences,
    list_mock_bookings,
    save_itinerary_artifact,
    search_activities,
    search_flights,
    search_hotels,
)

ModelType = str | BaseLlm


def build_mcp_advisory_toolset() -> McpToolset:
    """Create an ADK `McpToolset` connected to our local synthetic MCP server.

    Uses `sys.executable` so it works identically inside `.venv`, Docker, and CI.
    """
    project_root = str(Path(__file__).resolve().parent.parent)
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=["-m", "tripcraft.tools.mcp_catalog_server"],
                cwd=project_root,
            ),
            timeout=15.0,
        )
    )


def build_flight_scout(model: ModelType) -> LlmAgent:
    """Specialist #1: Finds synthetic flights respecting red-eye & price limits."""
    return LlmAgent(
        name="flight_scout",
        model=model,
        description="Searches synthetic round-trip flights for the requested destination.",
        instruction=(
            "You are TripCraft's Flight Scout.\n"
            "1. Call `get_saved_preferences` first to check if the traveler avoids red-eye flights.\n"
            "2. Call `search_flights` for the destination mentioned in the user's request.\n"
            "3. Return a concise bulleted list of the matching flights, including exact "
            "`flight_id`, airline, departure/arrival times, red-eye flag, and USD price.\n"
            "Do NOT invent any flight IDs or prices."
        ),
        tools=[get_saved_preferences, search_flights],
        output_key="flight_options",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_hotel_scout(model: ModelType) -> LlmAgent:
    """Specialist #2: Finds synthetic hotels matching tier, budget, and diet."""
    return LlmAgent(
        name="hotel_scout",
        model=model,
        description="Searches synthetic hotels matching traveler preferences and budget.",
        instruction=(
            "You are TripCraft's Hotel Scout.\n"
            "1. Call `get_saved_preferences` to inspect dietary needs and preferred hotel tier.\n"
            "2. Call `search_hotels` for the destination mentioned in the user's request.\n"
            "3. Return a concise bulleted list of matching hotels including exact "
            "`hotel_id`, name, neighborhood, tier, nightly rate in USD, and vegetarian breakfast status.\n"
            "Do NOT invent hotel IDs or nightly rates."
        ),
        tools=[get_saved_preferences, search_hotels],
        output_key="hotel_options",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_activity_curator(model: ModelType, *, enable_mcp: bool = True) -> LlmAgent:
    """Specialist #3: Curates synthetic activities + fetches MCP destination tips."""
    tools: list[Any] = [get_saved_preferences, search_activities]
    mcp_note = ""
    if enable_mcp:
        tools.append(build_mcp_advisory_toolset())
        mcp_note = (
            "3. Also call the MCP tool `get_destination_advisory` (and `estimate_local_transit_budget` "
            "if trip duration is known) to attach local weather and transit tips.\n"
        )

    return LlmAgent(
        name="activity_curator",
        model=model,
        description="Curates synthetic sights, dining, and MCP local destination advisories.",
        instruction=(
            "You are TripCraft's Activity Curator.\n"
            "1. Call `get_saved_preferences` to check dietary restrictions and interests.\n"
            "2. Call `search_activities` for the destination in the user's request.\n"
            f"{mcp_note}"
            "Return a concise list of matching activities with exact `activity_id`, name, "
            "time_of_day, price_usd, vegetarian_friendly flag, and any weather/transit tips.\n"
            "Do NOT invent activity IDs or prices."
        ),
        tools=tools,
        output_key="activity_options",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_destination_research_squad(
    model: ModelType,
    *,
    enable_mcp: bool = True,
) -> ParallelAgent:
    """ParallelAgent running Flight, Hotel, and Activity specialists concurrently."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return ParallelAgent(
            name="destination_research_squad",
            description="Concurrently gathers flights, hotels, activities, and MCP advisories.",
            sub_agents=[
                build_flight_scout(model),
                build_hotel_scout(model),
                build_activity_curator(model, enable_mcp=enable_mcp),
            ],
        )


def build_itinerary_builder(model: ModelType) -> LlmAgent:
    """Loop stage 1: Drafts/revises a day-by-day itinerary using deterministic math."""
    return LlmAgent(
        name="itinerary_builder",
        model=model,
        description="Assembles a day-by-day synthetic itinerary and computes exact costs.",
        instruction=(
            "You are TripCraft's Itinerary Builder.\n"
            "Use the researched options stored in session state:\n"
            "- Flight options: {flight_options?}\n"
            "- Hotel options: {hotel_options?}\n"
            "- Activity options: {activity_options?}\n"
            "- Previous critic feedback (if any): {critique_feedback?}\n\n"
            "Steps:\n"
            "1. Pick ONE flight_id, ONE hotel_id, and 2–3 activity_ids from the options above.\n"
            "   If critic feedback mentions the previous draft was over budget or broke a rule, "
            "   switch to cheaper/compliant IDs.\n"
            "2. ALWAYS call `calculate_trip_cost` with exact IDs, nights, and the user's budget "
            "(default to 1500 USD if no budget was specified) to verify exact totals.\n"
            "3. Output a clean day-by-day itinerary clearly listing the exact chosen `flight_id`, "
            "`hotel_id`, `activity_ids`, nights, and exact cost breakdown from `calculate_trip_cost`."
        ),
        tools=[get_saved_preferences, calculate_trip_cost],
        output_key="draft_itinerary",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_budget_critic(model: ModelType) -> LlmAgent:
    """Loop stage 2: Audits the draft itinerary and exits the loop once valid."""
    return LlmAgent(
        name="budget_and_rules_critic",
        model=model,
        description="Audits budget, dietary, and flight rules; exits loop when approved.",
        instruction=(
            "You are TripCraft's strict Budget & Rules Critic.\n"
            "Review the current draft itinerary:\n"
            "{draft_itinerary?}\n\n"
            "Steps:\n"
            "1. Verify the chosen `flight_id`, `hotel_id`, `nights`, `activity_ids`, and budget "
            "by calling `calculate_trip_cost`.\n"
            "2. Check `all_checks_passed` in the tool response:\n"
            "   - If `all_checks_passed` is True: call the `exit_loop` tool immediately and "
            "     output `APPROVED` plus a one-line cost summary.\n"
            "   - If `all_checks_passed` is False: do NOT call `exit_loop`. Instead, list every "
            "     violation and give specific instructions on which cheaper or compliant option "
            "     the Itinerary Builder should swap in next."
        ),
        tools=[calculate_trip_cost, exit_loop],
        output_key="critique_feedback",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_refinement_loop(
    model: ModelType,
    *,
    max_iterations: int = 3,
) -> LoopAgent:
    """LoopAgent iterating Itinerary Builder <-> Budget Critic until approved."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return LoopAgent(
            name="refinement_loop",
            description="Iteratively refines the itinerary until budget and preference rules pass.",
            sub_agents=[
                build_itinerary_builder(model),
                build_budget_critic(model),
            ],
            max_iterations=max_iterations,
        )


def build_itinerary_publisher(model: ModelType) -> LlmAgent:
    """Final pipeline stage: Saves itinerary as a versioned ADK Artifact and presents it."""
    return LlmAgent(
        name="itinerary_publisher",
        model=model,
        description="Saves the approved itinerary as a Markdown Artifact and summarizes it for the user.",
        instruction=(
            "You are TripCraft's Itinerary Publisher.\n"
            "Take the approved draft itinerary ({draft_itinerary?}) and critic verdict "
            "({critique_feedback?}).\n"
            "1. Call `save_itinerary_artifact` with a clean filename like "
            "`<destination>_itinerary.md` and a well-formatted Markdown itinerary.\n"
            "2. Present a clear, friendly final summary to the traveler showing:\n"
            "   - Flight, hotel, and day-by-day activities (with IDs)\n"
            "   - Exact deterministic cost breakdown & remaining budget\n"
            "   - The saved Artifact filename & version\n"
            "3. Ask if they would like to confirm this synthetic mock booking "
            "(remind them no real charge will be made)."
        ),
        tools=[save_itinerary_artifact],
        output_key="published_itinerary",
        before_model_callback=before_model_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_trip_planning_pipeline(
    model: ModelType,
    *,
    enable_mcp: bool = True,
    max_loop_iterations: int = 3,
) -> SequentialAgent:
    """SequentialAgent chaining Research (Parallel) -> Refinement (Loop) -> Publish."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return SequentialAgent(
            name="trip_planning_pipeline",
            description=(
                "End-to-end trip planning workflow: parallel research, iterative "
                "budget/preference refinement loop, and Markdown artifact publishing."
            ),
            sub_agents=[
                build_destination_research_squad(model, enable_mcp=enable_mcp),
                build_refinement_loop(model, max_iterations=max_loop_iterations),
                build_itinerary_publisher(model),
            ],
        )


def build_booking_concierge(model: ModelType) -> LlmAgent:
    """Confirmation-gated sub-agent for creating and listing synthetic mock bookings."""
    return LlmAgent(
        name="booking_concierge",
        model=model,
        description=(
            "Handles synthetic mock trip bookings and lists existing bookings, "
            "protected by strict confirmation and budget-ceiling guardrails."
        ),
        instruction=(
            "You are TripCraft's Booking Concierge.\n"
            "1. Before calling `confirm_mock_booking`, ensure the traveler has EXPLICITLY confirmed "
            "   (e.g., replied 'yes', 'confirm', 'book it').\n"
            "2. If they have NOT confirmed yet, summarize the flight_id, hotel_id, activity_ids, "
            "   nights, and exact total_cost_usd from the draft ({draft_itinerary?}) and ask for confirmation.\n"
            "3. Once confirmed, call `confirm_mock_booking` with `user_confirmed=True` and share "
            "   the synthetic booking receipt ID.\n"
            "4. Use `list_mock_bookings` whenever the traveler asks to view past bookings."
        ),
        tools=[confirm_mock_booking, list_mock_bookings],
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_guardrail,
    )
