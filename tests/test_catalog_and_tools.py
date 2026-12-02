"""Unit tests for synthetic catalog, preferences, deterministic math, and bookings."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tripcraft.catalog import SyntheticBookingStore
from tripcraft.tools.travel_tools import (
    calculate_trip_cost,
    confirm_mock_booking,
    get_saved_preferences,
    list_destinations,
    list_mock_bookings,
    save_traveler_preferences,
    search_activities,
    search_flights,
    search_hotels,
)


class _DummyToolContext:
    """Minimal stand-in for ADK ToolContext with a mutable `state` dict."""

    def __init__(self, initial_state: dict[str, Any] | None = None) -> None:
        self.state: dict[str, Any] = dict(initial_state or {})
        self.invocation_id = "test-inv-1"


def test_list_destinations_returns_synthetic_cities() -> None:
    res = list_destinations()
    assert res["status"] == "success"
    assert res["destinations"] == ["Banff", "Kyoto", "Lisbon"]


def test_preferences_inherit_automatically_in_searches() -> None:
    ctx = _DummyToolContext()
    saved = save_traveler_preferences(
        dietary_restrictions=["Vegetarian"],
        avoid_red_eye_flights=True,
        preferred_hotel_tier="boutique",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert saved["status"] == "success"
    assert "user:preferences" in ctx.state

    fetched = get_saved_preferences(tool_context=ctx)  # type: ignore[arg-type]
    assert fetched["preferences"]["avoid_red_eye_flights"] is True
    assert fetched["preferences"]["dietary_restrictions"] == ["vegetarian"]

    # Flights should automatically exclude red-eyes
    flights = search_flights("Kyoto", tool_context=ctx)  # type: ignore[arg-type]
    assert flights["status"] == "success"
    assert flights["avoid_red_eye_applied"] is True
    assert all(not f["is_red_eye"] for f in flights["flights"])

    # Hotels should automatically filter for vegetarian breakfast
    hotels = search_hotels("Kyoto", tool_context=ctx)  # type: ignore[arg-type]
    assert hotels["status"] == "success"
    assert hotels["vegetarian_filter_applied"] is True
    assert all(h["vegetarian_breakfast"] for h in hotels["hotels"])

    # Activities should automatically filter out non-vegetarian options
    activities = search_activities("Kyoto", tool_context=ctx)  # type: ignore[arg-type]
    assert activities["status"] == "success"
    assert all(a["vegetarian_friendly"] for a in activities["activities"])


def test_invalid_preference_returns_structured_error() -> None:
    res = save_traveler_preferences(preferred_pace="supersonic")
    assert res["status"] == "error"
    assert "preferred_pace" in res["error"]


def test_calculate_trip_cost_deterministic_math_and_violations() -> None:
    ctx = _DummyToolContext(
        {
            "user:preferences": {
                "dietary_restrictions": ["vegetarian"],
                "avoid_red_eye_flights": True,
            }
        }
    )

    # Compliant under-budget Kyoto plan:
    # Flight FL-KYO-101 ($680) + Hotel HT-KYO-101 (3 * $165 = $495)
    # + Activities AC-KYO-101/102/103 ($25+$35+$30 = $90) + Transit (4 * $14 = $56) = $1321
    ok = calculate_trip_cost(
        flight_id="FL-KYO-101",
        hotel_id="HT-KYO-101",
        nights=3,
        activity_ids=["AC-KYO-101", "AC-KYO-102", "AC-KYO-103"],
        budget_usd=1500.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert ok["status"] == "success"
    assert ok["all_checks_passed"] is True
    assert ok["breakdown"]["total_cost_usd"] == 1321.0
    assert ok["breakdown"]["remaining_budget_usd"] == 179.0
    assert ctx.state["temp:cost_check_count"] == 1

    # Violating plan: red-eye flight + non-vegetarian hotel + non-vegetarian activity + tight budget
    bad = calculate_trip_cost(
        flight_id="FL-KYO-102",
        hotel_id="HT-KYO-102",
        nights=3,
        activity_ids=["AC-KYO-104"],
        budget_usd=700.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert bad["status"] == "success"
    assert bad["all_checks_passed"] is False
    assert len(bad["policy_violations"]) == 4
    assert ctx.state["temp:cost_check_count"] == 2


def test_booking_store_and_confirm_mock_booking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRIPCRAFT_DATA_DIR", str(tmp_path))

    # Unconfirmed call is rejected even inside the tool itself
    blocked = confirm_mock_booking(
        destination="Lisbon",
        nights=2,
        flight_id="FL-LIS-201",
        hotel_id="HT-LIS-201",
        activity_ids=["AC-LIS-201"],
        total_cost_usd=900.0,
        user_confirmed=False,
    )
    assert blocked["status"] == "blocked"

    confirmed = confirm_mock_booking(
        destination="Lisbon",
        nights=2,
        flight_id="FL-LIS-201",
        hotel_id="HT-LIS-201",
        activity_ids=["AC-LIS-201"],
        total_cost_usd=900.0,
        user_confirmed=True,
    )
    assert confirmed["status"] == "success"
    assert confirmed["receipt"]["booking_id"].startswith("MOCK-")

    listed = list_mock_bookings()
    assert listed["count"] == 1
    assert listed["bookings"][0]["destination"] == "Lisbon"

    # Direct store verification
    store = SyntheticBookingStore(tmp_path / "bookings.sqlite3")
    assert len(store.list_bookings()) == 1
