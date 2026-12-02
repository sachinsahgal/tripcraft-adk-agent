"""Root ADK Agent & Application Entry Point for TripCraft Concierge.

This is the module automatically discovered by:
  - `adk web .`         (Visual chat + agent graph + trace explorer UI)
  - `adk api_server .`  (Production FastAPI endpoints)
  - `adk eval tripcraft evals/tripcraft.evalset.json`

Exports:
  - `root_agent`: The top-level conversational Coordinator (`tripcraft_concierge`).
  - `app`:        The full ADK `App` bundling `root_agent`, `EventsCompactionConfig`,
                  `TripCraftObservabilityPlugin`, and ADK's built-in `LoggingPlugin`.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import App, EventsCompactionConfig
from google.adk.models.base_llm import BaseLlm
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.tools.load_memory_tool import load_memory_tool
from google.adk.tools.preload_memory_tool import preload_memory_tool

from tripcraft.config import Settings, get_settings
from tripcraft.guardrails import (
    after_tool_guardrail,
    before_model_guardrail,
    before_tool_guardrail,
)
from tripcraft.observability import (
    TripCraftObservabilityPlugin,
    configure_opentelemetry,
)
from tripcraft.sub_agents import (
    build_booking_concierge,
    build_trip_planning_pipeline,
)
from tripcraft.tools.travel_tools import (
    get_saved_preferences,
    list_destinations,
    list_mock_bookings,
    save_traveler_preferences,
)

ModelType = str | BaseLlm


def build_root_agent(
    model: ModelType | None = None,
    *,
    enable_mcp: bool | None = None,
    max_loop_iterations: int | None = None,
) -> LlmAgent:
    """Build the complete TripCraft Concierge multi-agent hierarchy."""
    settings = get_settings()
    resolved_model: ModelType = model if model is not None else settings.model_name
    resolved_mcp = settings.enable_mcp if enable_mcp is None else enable_mcp
    resolved_loops = (
        settings.max_loop_iterations if max_loop_iterations is None else max_loop_iterations
    )

    planning_pipeline = build_trip_planning_pipeline(
        resolved_model,
        enable_mcp=resolved_mcp,
        max_loop_iterations=resolved_loops,
    )
    booking_concierge = build_booking_concierge(resolved_model)

    return LlmAgent(
        name="tripcraft_concierge",
        model=resolved_model,
        description=(
            "Friendly multi-agent travel concierge that remembers traveler preferences, "
            "plans synthetic itineraries within budget, and manages mock bookings safely."
        ),
        instruction=(
            "You are TripCraft Concierge, a helpful travel assistant operating on a "
            "100% synthetic catalog (Kyoto, Lisbon, Banff).\n\n"
            "How to handle requests:\n"
            "1. **Preferences & Memory**:\n"
            "   - Whenever the user states preferences (dietary restrictions, avoiding red-eye "
            "     flights, hotel tier, pace, interests), call `save_traveler_preferences` immediately.\n"
            "   - Use `get_saved_preferences` and `load_memory` to recall previously saved "
            "     preferences or past trips from earlier sessions.\n"
            "2. **Planning a Trip**:\n"
            "   - If the user asks to plan a trip (e.g., destination, nights/days, budget), "
            "     first save any newly mentioned preferences, then transfer control to "
            "     `trip_planning_pipeline`.\n"
            "3. **Mock Bookings**:\n"
            "   - When the user wants to confirm/book a planned itinerary or inspect bookings, "
            "     transfer control to `booking_concierge` (or use `list_mock_bookings`).\n"
            "4. **General Questions**:\n"
            "   - Use `list_destinations` to tell users which synthetic cities are available.\n"
            "Always be concise, transparent about synthetic prices, and never invent IDs."
        ),
        tools=[
            preload_memory_tool,
            load_memory_tool,
            list_destinations,
            save_traveler_preferences,
            get_saved_preferences,
            list_mock_bookings,
        ],
        sub_agents=[planning_pipeline, booking_concierge],
        before_model_callback=before_model_guardrail,
        before_tool_callback=before_tool_guardrail,
        after_tool_callback=after_tool_guardrail,
    )


def build_app(
    *,
    model: ModelType | None = None,
    settings: Settings | None = None,
    enable_mcp: bool | None = None,
    observability_plugin: TripCraftObservabilityPlugin | None = None,
    include_logging_plugin: bool = True,
) -> tuple[App, TripCraftObservabilityPlugin]:
    """Construct the production ADK `App` with compaction & observability plugins."""
    cfg = settings or get_settings()
    configure_opentelemetry(cfg)

    obs_plugin = observability_plugin or TripCraftObservabilityPlugin()
    plugins: list[object] = [obs_plugin]
    if include_logging_plugin:
        plugins.append(LoggingPlugin())

    agent = build_root_agent(
        model=model or cfg.model_name,
        enable_mcp=cfg.enable_mcp if enable_mcp is None else enable_mcp,
        max_loop_iterations=cfg.max_loop_iterations,
    )

    adk_app = App(
        name=cfg.app_name,
        root_agent=agent,
        plugins=plugins,  # type: ignore[arg-type]
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=6,
            overlap_size=2,
        ),
        context_cache_config=ContextCacheConfig(
            cache_intervals=10,
            ttl_seconds=1800,
        ),
    )
    return adk_app, obs_plugin


# Module-level exports discovered automatically by `adk web`, `adk api_server`, `adk eval`
app, observability_plugin = build_app()
root_agent = app.root_agent
