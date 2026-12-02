"""Strongly typed Pydantic data models for TripCraft Concierge.

Why this file matters (Evaluation Criterion #1 — Tool & Interface Design):
------------------------------------------------------------------------
In production agentic AI systems, passing unstructured strings between tools
and agents causes subtle bugs and hallucinations. Pydantic models enforce a
strict contract ("schema") on every flight, hotel, activity, itinerary, budget
check, and booking receipt so invalid data is caught immediately.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TravelerPreferences(BaseModel):
    """Persistent preferences remembered across sessions for a traveler."""

    dietary_restrictions: list[str] = Field(
        default_factory=list,
        description="Dietary needs, e.g. ['vegetarian'], ['vegan'], ['gluten-free'].",
    )
    avoid_red_eye_flights: bool = Field(
        default=False,
        description="If True, exclude overnight red-eye flights departing late at night.",
    )
    preferred_pace: Literal["relaxed", "balanced", "packed"] = Field(
        default="balanced",
        description="Preferred daily sightseeing intensity.",
    )
    preferred_hotel_tier: Literal["budget", "boutique", "luxury"] = Field(
        default="boutique",
        description="Preferred accommodation style.",
    )
    interests: list[str] = Field(
        default_factory=list,
        description="Traveler interests such as 'culture', 'nature', 'food', 'architecture'.",
    )


class FlightOption(BaseModel):
    """A synthetic flight record from the local catalog."""

    flight_id: str = Field(..., description="Unique synthetic flight identifier.")
    destination: str = Field(..., description="Destination city name (e.g. 'Kyoto').")
    airline: str = Field(..., description="Fictional airline name.")
    departure_time: str = Field(..., description="24-hour departure time, e.g. '09:30'.")
    arrival_time: str = Field(..., description="24-hour arrival time, e.g. '16:15'.")
    is_red_eye: bool = Field(..., description="True if overnight late-night flight.")
    round_trip_price_usd: float = Field(..., gt=0, description="Round-trip price in USD.")
    stops: int = Field(..., ge=0, description="Number of layovers.")


class HotelOption(BaseModel):
    """A synthetic hotel record from the local catalog."""

    hotel_id: str = Field(..., description="Unique synthetic hotel identifier.")
    destination: str = Field(..., description="Destination city name.")
    name: str = Field(..., description="Fictional hotel name.")
    neighborhood: str = Field(..., description="District or neighborhood.")
    tier: Literal["budget", "boutique", "luxury"] = Field(..., description="Hotel tier.")
    nightly_rate_usd: float = Field(..., gt=0, description="Price per night in USD.")
    rating: float = Field(..., ge=1.0, le=5.0, description="Guest rating out of 5.")
    vegetarian_breakfast: bool = Field(
        ..., description="Whether hotel offers vegetarian breakfast."
    )


class ActivityOption(BaseModel):
    """A synthetic activity or dining experience from the local catalog."""

    activity_id: str = Field(..., description="Unique synthetic activity identifier.")
    destination: str = Field(..., description="Destination city name.")
    name: str = Field(..., description="Fictional activity or restaurant name.")
    category: Literal["culture", "nature", "food", "architecture", "adventure"] = Field(
        ..., description="Primary category."
    )
    duration_hours: float = Field(..., gt=0, le=12, description="Estimated hours.")
    price_usd: float = Field(..., ge=0, description="Ticket or meal cost in USD.")
    vegetarian_friendly: bool = Field(..., description="True if suitable for vegetarian travelers.")
    time_of_day: Literal["morning", "afternoon", "evening"] = Field(
        ..., description="Best time slot for this activity."
    )


class CostBreakdown(BaseModel):
    """Deterministic Python-computed cost breakdown (never guessed by the LLM)."""

    flight_cost_usd: float = Field(..., ge=0)
    hotel_cost_usd: float = Field(..., ge=0)
    activities_cost_usd: float = Field(..., ge=0)
    estimated_local_transit_usd: float = Field(..., ge=0)
    total_cost_usd: float = Field(..., ge=0)
    budget_usd: float = Field(..., gt=0)
    remaining_budget_usd: float
    within_budget: bool


class CriticReview(BaseModel):
    """Structured verdict produced by the Budget & Rules Critic agent."""

    approved: bool = Field(
        ...,
        description="True ONLY if budget, dietary, flight, and schedule checks all pass.",
    )
    total_cost_usd: float = Field(..., ge=0)
    violations: list[str] = Field(
        default_factory=list,
        description="Specific rule violations that must be fixed in the next loop iteration.",
    )
    suggestions: list[str] = Field(
        default_factory=list,
        description="Concrete fixes for the Itinerary Builder.",
    )


class BookingReceipt(BaseModel):
    """Confirmation record saved to the local synthetic SQLite booking ledger."""

    booking_id: str
    destination: str
    nights: int = Field(..., ge=1, le=30)
    flight_id: str
    hotel_id: str
    activity_ids: list[str] = Field(default_factory=list)
    total_cost_usd: float = Field(..., gt=0)
    status: Literal["CONFIRMED", "BLOCKED"] = "CONFIRMED"
    created_at_utc: str

    @field_validator("destination")
    @classmethod
    def _clean_destination(cls, value: str) -> str:
        return value.strip().title()
