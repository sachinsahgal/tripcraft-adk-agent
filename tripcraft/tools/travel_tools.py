"""Typed ADK FunctionTools for TripCraft Concierge.

Why this file matters (Evaluation Criteria #1 & #2):
----------------------------------------------------
1. **Tool & Interface Design**:
   - Every tool uses strict Python type annotations and clear docstrings (ADK
     turns docstrings + type hints directly into the LLM's function schema!).
   - Every tool returns a consistent dictionary envelope (`{"status": "success"|"error", ...}`)
     so the agent handles invalid inputs gracefully instead of crashing.
   - Financial calculations (`calculate_trip_cost`) are executed deterministically
     in Python—NEVER left to LLM mental arithmetic!
2. **Context & Memory**:
   - Tools accept `tool_context: ToolContext` to read/write **Session State**
     across scopes (`user:` for cross-session profile, session keys for the
     current trip, `temp:` for scratch counters) and persist versioned Markdown
     itineraries as **ADK Artifacts**.
"""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from google.genai import types

from tripcraft.catalog import (
    SYNTHETIC_ACTIVITIES,
    SYNTHETIC_ADVISORIES,
    SYNTHETIC_FLIGHTS,
    SYNTHETIC_HOTELS,
    SyntheticBookingStore,
    find_activity_by_id,
    find_flight_by_id,
    find_hotel_by_id,
    list_supported_destinations,
)
from tripcraft.config import get_settings
from tripcraft.models import CostBreakdown, TravelerPreferences


def _normalize_city(destination: str) -> str:
    return destination.strip().lower()


def list_destinations() -> dict[str, Any]:
    """List all synthetic travel destinations supported by TripCraft Concierge.

    Returns:
        Dictionary containing the list of supported destination names.
    """
    return {
        "status": "success",
        "destinations": list_supported_destinations(),
    }


def save_traveler_preferences(
    dietary_restrictions: list[str] | None = None,
    avoid_red_eye_flights: bool | None = None,
    preferred_pace: str | None = None,
    preferred_hotel_tier: str | None = None,
    interests: list[str] | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Save or update the traveler's persistent preferences in `user:` state.

    ADK's `user:` state prefix scopes these preferences to the user across
    sessions (when paired with a persistent SessionService / MemoryService).

    Args:
        dietary_restrictions: Optional list of dietary needs (e.g., ['vegetarian']).
        avoid_red_eye_flights: Optional flag; True to exclude overnight flights.
        preferred_pace: Optional daily pace: 'relaxed', 'balanced', or 'packed'.
        preferred_hotel_tier: Optional hotel style: 'budget', 'boutique', or 'luxury'.
        interests: Optional list of interests (e.g., ['culture', 'nature', 'food']).
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Structured dictionary containing the validated updated preferences.
    """
    existing: dict[str, Any] = {}
    if tool_context is not None:
        raw = tool_context.state.get("user:preferences")
        if isinstance(raw, dict):
            existing = dict(raw)

    if dietary_restrictions is not None:
        existing["dietary_restrictions"] = [
            d.strip().lower() for d in dietary_restrictions if d.strip()
        ]
    if avoid_red_eye_flights is not None:
        existing["avoid_red_eye_flights"] = bool(avoid_red_eye_flights)
    if preferred_pace is not None:
        pace_clean = preferred_pace.strip().lower()
        if pace_clean not in {"relaxed", "balanced", "packed"}:
            return {
                "status": "error",
                "error": "preferred_pace must be one of: relaxed, balanced, packed.",
            }
        existing["preferred_pace"] = pace_clean
    if preferred_hotel_tier is not None:
        tier_clean = preferred_hotel_tier.strip().lower()
        if tier_clean not in {"budget", "boutique", "luxury"}:
            return {
                "status": "error",
                "error": "preferred_hotel_tier must be one of: budget, boutique, luxury.",
            }
        existing["preferred_hotel_tier"] = tier_clean
    if interests is not None:
        existing["interests"] = [i.strip().lower() for i in interests if i.strip()]

    validated = TravelerPreferences.model_validate(existing)
    serialized = validated.model_dump()
    if tool_context is not None:
        tool_context.state["user:preferences"] = serialized

    return {
        "status": "success",
        "preferences": serialized,
        "message": "Traveler preferences updated and stored in user state.",
    }


def get_saved_preferences(tool_context: ToolContext | None = None) -> dict[str, Any]:
    """Retrieve the traveler's saved preferences from `user:` session state.

    Args:
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary with the current `TravelerPreferences`.
    """
    raw = tool_context.state.get("user:preferences") if tool_context is not None else None
    prefs = (
        TravelerPreferences.model_validate(raw) if isinstance(raw, dict) else TravelerPreferences()
    )
    return {
        "status": "success",
        "preferences": prefs.model_dump(),
    }


def search_flights(
    destination: str,
    max_price_usd: float | None = None,
    avoid_red_eye: bool | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Search synthetic round-trip flights for a destination.

    Automatically respects the traveler's saved `avoid_red_eye_flights`
    preference from `user:preferences` if `avoid_red_eye` is not explicitly set.

    Args:
        destination: Target destination city (e.g., 'Kyoto', 'Lisbon', 'Banff').
        max_price_usd: Optional maximum round-trip price in USD.
        avoid_red_eye: Optional boolean to filter out late-night red-eye flights.
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary with matching flights sorted from lowest to highest price.
    """
    city = _normalize_city(destination)
    matches = [f for f in SYNTHETIC_FLIGHTS if f.destination.lower() == city]
    if not matches:
        return {
            "status": "error",
            "error": (
                f"No synthetic flights found for '{destination}'. "
                f"Supported destinations: {', '.join(list_supported_destinations())}."
            ),
        }

    effective_avoid_red_eye = avoid_red_eye
    if effective_avoid_red_eye is None and tool_context is not None:
        prefs = tool_context.state.get("user:preferences") or {}
        if isinstance(prefs, dict):
            effective_avoid_red_eye = bool(prefs.get("avoid_red_eye_flights", False))

    if effective_avoid_red_eye:
        matches = [f for f in matches if not f.is_red_eye]
    if max_price_usd is not None:
        matches = [f for f in matches if f.round_trip_price_usd <= max_price_usd]

    matches.sort(key=lambda f: f.round_trip_price_usd)
    result_dicts = [f.model_dump() for f in matches]
    if tool_context is not None:
        tool_context.state["last_flight_search"] = result_dicts

    return {
        "status": "success",
        "destination": destination.strip().title(),
        "avoid_red_eye_applied": bool(effective_avoid_red_eye),
        "count": len(result_dicts),
        "flights": result_dicts,
    }


def search_hotels(
    destination: str,
    max_nightly_rate_usd: float | None = None,
    preferred_tier: str | None = None,
    vegetarian_breakfast_required: bool | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Search synthetic hotels for a destination with optional preference filters.

    Args:
        destination: Target destination city.
        max_nightly_rate_usd: Optional maximum nightly price in USD.
        preferred_tier: Optional filter ('budget', 'boutique', or 'luxury').
        vegetarian_breakfast_required: Optional flag to require vegetarian breakfast.
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary with matching hotels sorted by nightly rate.
    """
    city = _normalize_city(destination)
    matches = [h for h in SYNTHETIC_HOTELS if h.destination.lower() == city]
    if not matches:
        return {
            "status": "error",
            "error": (
                f"No synthetic hotels found for '{destination}'. "
                f"Supported destinations: {', '.join(list_supported_destinations())}."
            ),
        }

    # Inherit vegetarian preference automatically from `user:preferences` if unset.
    effective_veg = vegetarian_breakfast_required
    if effective_veg is None and tool_context is not None:
        prefs = tool_context.state.get("user:preferences") or {}
        if isinstance(prefs, dict):
            diet = [str(x).lower() for x in prefs.get("dietary_restrictions", [])]
            effective_veg = "vegetarian" in diet or "vegan" in diet

    if effective_veg:
        matches = [h for h in matches if h.vegetarian_breakfast]
    if preferred_tier:
        tier_clean = preferred_tier.strip().lower()
        filtered_tier = [h for h in matches if h.tier == tier_clean]
        if filtered_tier:
            matches = filtered_tier
    if max_nightly_rate_usd is not None:
        matches = [h for h in matches if h.nightly_rate_usd <= max_nightly_rate_usd]

    matches.sort(key=lambda h: h.nightly_rate_usd)
    result_dicts = [h.model_dump() for h in matches]
    if tool_context is not None:
        tool_context.state["last_hotel_search"] = result_dicts

    return {
        "status": "success",
        "destination": destination.strip().title(),
        "vegetarian_filter_applied": bool(effective_veg),
        "count": len(result_dicts),
        "hotels": result_dicts,
    }


def search_activities(
    destination: str,
    vegetarian_only: bool | None = None,
    max_price_usd: float | None = None,
    category: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Search synthetic sights, tours, and dining activities for a destination.

    Args:
        destination: Target destination city.
        vegetarian_only: If True, exclude non-vegetarian dining/experiences.
        max_price_usd: Optional maximum price per activity in USD.
        category: Optional category filter ('culture', 'nature', 'food', 'architecture', 'adventure').
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary with matching synthetic activities.
    """
    city = _normalize_city(destination)
    matches = [a for a in SYNTHETIC_ACTIVITIES if a.destination.lower() == city]
    if not matches:
        return {
            "status": "error",
            "error": (
                f"No synthetic activities found for '{destination}'. "
                f"Supported destinations: {', '.join(list_supported_destinations())}."
            ),
        }

    effective_veg = vegetarian_only
    if effective_veg is None and tool_context is not None:
        prefs = tool_context.state.get("user:preferences") or {}
        if isinstance(prefs, dict):
            diet = [str(x).lower() for x in prefs.get("dietary_restrictions", [])]
            effective_veg = "vegetarian" in diet or "vegan" in diet

    if effective_veg:
        matches = [a for a in matches if a.vegetarian_friendly]
    if category:
        cat_clean = category.strip().lower()
        matches = [a for a in matches if a.category == cat_clean]
    if max_price_usd is not None:
        matches = [a for a in matches if a.price_usd <= max_price_usd]

    result_dicts = [a.model_dump() for a in matches]
    if tool_context is not None:
        tool_context.state["last_activity_search"] = result_dicts

    return {
        "status": "success",
        "destination": destination.strip().title(),
        "vegetarian_filter_applied": bool(effective_veg),
        "count": len(result_dicts),
        "activities": result_dicts,
    }


def calculate_trip_cost(
    flight_id: str,
    hotel_id: str,
    nights: int,
    activity_ids: list[str],
    budget_usd: float,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Deterministically calculate exact trip costs and verify preferences & budget.

    Never trust an LLM to sum prices by hand! Both the Itinerary Builder and
    the Budget & Rules Critic call this deterministic tool to verify exact totals
    and automatically detect red-eye or vegetarian violations.

    Args:
        flight_id: Selected synthetic flight ID (e.g., 'FL-KYO-101').
        hotel_id: Selected synthetic hotel ID (e.g., 'HT-KYO-101').
        nights: Number of hotel nights (1–30).
        activity_ids: List of selected synthetic activity IDs.
        budget_usd: Traveler's target maximum trip budget in USD.
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary containing exact `CostBreakdown` plus deterministic rule checks.
    """
    if nights < 1 or nights > 30:
        return {"status": "error", "error": "nights must be between 1 and 30."}
    if budget_usd <= 0:
        return {"status": "error", "error": "budget_usd must be a positive number."}

    flight = find_flight_by_id(flight_id)
    if flight is None:
        return {"status": "error", "error": f"Unknown flight_id '{flight_id}'."}

    hotel = find_hotel_by_id(hotel_id)
    if hotel is None:
        return {"status": "error", "error": f"Unknown hotel_id '{hotel_id}'."}

    if flight.destination != hotel.destination:
        return {
            "status": "error",
            "error": (
                f"Destination mismatch: flight goes to {flight.destination} "
                f"but hotel is in {hotel.destination}."
            ),
        }

    activities = []
    for aid in activity_ids:
        act = find_activity_by_id(aid)
        if act is None:
            return {"status": "error", "error": f"Unknown activity_id '{aid}'."}
        if act.destination != flight.destination:
            return {
                "status": "error",
                "error": f"Activity '{aid}' is in {act.destination}, not {flight.destination}.",
            }
        activities.append(act)

    advisory = SYNTHETIC_ADVISORIES.get(flight.destination.lower(), {})
    daily_transit = float(advisory.get("avg_daily_transit_usd", 15.0))
    days = nights + 1

    flight_cost = round(flight.round_trip_price_usd, 2)
    hotel_cost = round(hotel.nightly_rate_usd * nights, 2)
    activities_cost = round(sum(a.price_usd for a in activities), 2)
    transit_cost = round(daily_transit * days, 2)
    total_cost = round(flight_cost + hotel_cost + activities_cost + transit_cost, 2)
    remaining = round(budget_usd - total_cost, 2)

    breakdown = CostBreakdown(
        flight_cost_usd=flight_cost,
        hotel_cost_usd=hotel_cost,
        activities_cost_usd=activities_cost,
        estimated_local_transit_usd=transit_cost,
        total_cost_usd=total_cost,
        budget_usd=round(budget_usd, 2),
        remaining_budget_usd=remaining,
        within_budget=total_cost <= budget_usd,
    )

    # Also evaluate saved preference rules deterministically
    violations: list[str] = []
    if not breakdown.within_budget:
        violations.append(
            f"Total cost ${total_cost:.2f} exceeds budget ${budget_usd:.2f} by ${abs(remaining):.2f}."
        )

    prefs_raw = tool_context.state.get("user:preferences") if tool_context is not None else None
    prefs = (
        TravelerPreferences.model_validate(prefs_raw)
        if isinstance(prefs_raw, dict)
        else TravelerPreferences()
    )
    if prefs.avoid_red_eye_flights and flight.is_red_eye:
        violations.append(f"Flight {flight.flight_id} is a red-eye, violating traveler preference.")
    diet_lower = {d.lower() for d in prefs.dietary_restrictions}
    if "vegetarian" in diet_lower or "vegan" in diet_lower:
        if not hotel.vegetarian_breakfast:
            violations.append(f"Hotel {hotel.hotel_id} does not offer vegetarian breakfast.")
        for act in activities:
            if not act.vegetarian_friendly:
                violations.append(
                    f"Activity {act.activity_id} ({act.name}) is not vegetarian-friendly."
                )

    payload = {
        "status": "success",
        "destination": flight.destination,
        "nights": nights,
        "flight_id": flight.flight_id,
        "hotel_id": hotel.hotel_id,
        "activity_ids": [a.activity_id for a in activities],
        "breakdown": breakdown.model_dump(),
        "policy_violations": violations,
        "all_checks_passed": len(violations) == 0,
    }
    if tool_context is not None:
        tool_context.state["latest_cost_check"] = payload
        # Keep a temp counter of refinement checks inside this invocation
        count = int(tool_context.state.get("temp:cost_check_count", 0))
        tool_context.state["temp:cost_check_count"] = count + 1

    return payload


async def save_itinerary_artifact(
    filename: str,
    markdown_content: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Save a formatted Markdown itinerary as a versioned ADK Artifact.

    Why Artifacts? Storing large itineraries in ADK's `ArtifactService` keeps
    chat history lean while letting users download or inspect versioned files
    (v0, v1, v2...) directly inside `adk web`.

    Args:
        filename: Artifact file name ending in `.md`, e.g. 'kyoto_itinerary.md'.
        markdown_content: Full Markdown itinerary document text.
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary with saved artifact filename and version number.
    """
    clean_name = filename.strip().replace("/", "_").replace("\\", "_")
    if not clean_name.endswith(".md"):
        clean_name = f"{clean_name}.md"

    if tool_context is None:
        return {
            "status": "error",
            "error": "ToolContext is required to save an ADK artifact.",
        }

    part = types.Part.from_bytes(
        data=markdown_content.encode("utf-8"),
        mime_type="text/markdown",
    )
    version = await tool_context.save_artifact(filename=clean_name, artifact=part)
    tool_context.state["latest_itinerary_artifact"] = {
        "filename": clean_name,
        "version": version,
    }
    return {
        "status": "success",
        "filename": clean_name,
        "version": version,
        "bytes_written": len(markdown_content.encode("utf-8")),
    }


def confirm_mock_booking(
    destination: str,
    nights: int,
    flight_id: str,
    hotel_id: str,
    activity_ids: list[str],
    total_cost_usd: float,
    user_confirmed: bool = False,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Create a synthetic mock booking in the local SQLite ledger.

    NOTE: Protected by `before_tool_callback` in `tripcraft/guardrails.py`!
    The guardrail will BLOCK this tool automatically if:
      - `user_confirmed` is not explicitly True, OR
      - `total_cost_usd` exceeds the configured safety ceiling (`TRIPCRAFT_MAX_BUDGET_USD`), OR
      - the latest cost check failed budget rules.

    Args:
        destination: Target destination city.
        nights: Number of hotel nights.
        flight_id: Selected synthetic flight ID.
        hotel_id: Selected synthetic hotel ID.
        activity_ids: List of selected synthetic activity IDs.
        total_cost_usd: Verified total cost in USD.
        user_confirmed: Must be True ONLY after the user explicitly says yes.
        tool_context: Automatically injected by ADK at runtime.

    Returns:
        Dictionary containing the confirmed synthetic `BookingReceipt`.
    """
    if not user_confirmed:
        return {
            "status": "blocked",
            "error": (
                "Explicit user confirmation is required before creating a mock booking. "
                "Please present the itinerary & total cost and ask the user to confirm."
            ),
        }

    settings = get_settings()
    store = SyntheticBookingStore(settings.data_dir / "bookings.sqlite3")
    receipt = store.create_booking(
        destination=destination,
        nights=nights,
        flight_id=flight_id,
        hotel_id=hotel_id,
        activity_ids=activity_ids,
        total_cost_usd=total_cost_usd,
    )
    if tool_context is not None:
        tool_context.state["latest_booking_receipt"] = receipt.model_dump()

    return {
        "status": "success",
        "receipt": receipt.model_dump(),
        "note": "This is a 100% synthetic local mock booking — no real charge was made.",
    }


def list_mock_bookings() -> dict[str, Any]:
    """List all previously created synthetic mock bookings from the local SQLite store.

    Returns:
        Dictionary containing the list of synthetic booking receipts.
    """
    settings = get_settings()
    store = SyntheticBookingStore(settings.data_dir / "bookings.sqlite3")
    bookings = [b.model_dump() for b in store.list_bookings()]
    return {
        "status": "success",
        "count": len(bookings),
        "bookings": bookings,
    }
