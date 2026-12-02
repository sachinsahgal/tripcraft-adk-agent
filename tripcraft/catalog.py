"""100% synthetic travel catalog and local SQLite mock booking store.

Security & Reproducibility Note:
--------------------------------
Every airline, flight ID, hotel, restaurant, price, and advisory in this file
is completely fictional. No external travel APIs, credentials, or real user
records are used anywhere in this repository.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tripcraft.models import (
    ActivityOption,
    BookingReceipt,
    FlightOption,
    HotelOption,
)

# ---------------------------------------------------------------------------
# Synthetic Destinations Catalog (Kyoto, Lisbon, Banff)
# Designed intentionally with red-eye vs daytime flights, budget vs luxury
# hotels, and vegetarian vs non-vegetarian activities so preferences & critic
# loops produce clear, verifiable behavior!
# ---------------------------------------------------------------------------

SYNTHETIC_FLIGHTS: list[FlightOption] = [
    # Kyoto
    FlightOption(
        flight_id="FL-KYO-101",
        destination="Kyoto",
        airline="Sakura Sky (Synthetic)",
        departure_time="09:15",
        arrival_time="15:40",
        is_red_eye=False,
        round_trip_price_usd=680.0,
        stops=1,
    ),
    FlightOption(
        flight_id="FL-KYO-102",
        destination="Kyoto",
        airline="Midnight Express Air (Synthetic)",
        departure_time="23:45",
        arrival_time="06:10",
        is_red_eye=True,
        round_trip_price_usd=520.0,
        stops=0,
    ),
    FlightOption(
        flight_id="FL-KYO-103",
        destination="Kyoto",
        airline="Pacific Crest Airlines (Synthetic)",
        departure_time="11:00",
        arrival_time="16:30",
        is_red_eye=False,
        round_trip_price_usd=980.0,
        stops=0,
    ),
    # Lisbon
    FlightOption(
        flight_id="FL-LIS-201",
        destination="Lisbon",
        airline="Atlantic Breeze (Synthetic)",
        departure_time="10:20",
        arrival_time="17:05",
        is_red_eye=False,
        round_trip_price_usd=540.0,
        stops=0,
    ),
    FlightOption(
        flight_id="FL-LIS-202",
        destination="Lisbon",
        airline="OwlWing Air (Synthetic)",
        departure_time="23:55",
        arrival_time="06:30",
        is_red_eye=True,
        round_trip_price_usd=410.0,
        stops=1,
    ),
    FlightOption(
        flight_id="FL-LIS-203",
        destination="Lisbon",
        airline="SunCoast Jet (Synthetic)",
        departure_time="13:10",
        arrival_time="19:50",
        is_red_eye=False,
        round_trip_price_usd=790.0,
        stops=0,
    ),
    # Banff
    FlightOption(
        flight_id="FL-BNF-301",
        destination="Banff",
        airline="Alpine Horizon Air (Synthetic)",
        departure_time="08:40",
        arrival_time="12:15",
        is_red_eye=False,
        round_trip_price_usd=390.0,
        stops=0,
    ),
    FlightOption(
        flight_id="FL-BNF-302",
        destination="Banff",
        airline="NightStar Hopper (Synthetic)",
        departure_time="23:30",
        arrival_time="03:05",
        is_red_eye=True,
        round_trip_price_usd=280.0,
        stops=1,
    ),
    FlightOption(
        flight_id="FL-BNF-303",
        destination="Banff",
        airline="Glacier Wings (Synthetic)",
        departure_time="12:00",
        arrival_time="15:30",
        is_red_eye=False,
        round_trip_price_usd=610.0,
        stops=0,
    ),
]

SYNTHETIC_HOTELS: list[HotelOption] = [
    # Kyoto
    HotelOption(
        hotel_id="HT-KYO-101",
        destination="Kyoto",
        name="Maple Courtyard Inn (Synthetic)",
        neighborhood="Higashiyama",
        tier="boutique",
        nightly_rate_usd=165.0,
        rating=4.7,
        vegetarian_breakfast=True,
    ),
    HotelOption(
        hotel_id="HT-KYO-102",
        destination="Kyoto",
        name="Capsule Zen Pod Stay (Synthetic)",
        neighborhood="Shimogyo",
        tier="budget",
        nightly_rate_usd=85.0,
        rating=4.2,
        vegetarian_breakfast=False,
    ),
    HotelOption(
        hotel_id="HT-KYO-103",
        destination="Kyoto",
        name="Imperial Bamboo Suites (Synthetic)",
        neighborhood="Arashiyama",
        tier="luxury",
        nightly_rate_usd=420.0,
        rating=4.9,
        vegetarian_breakfast=True,
    ),
    # Lisbon
    HotelOption(
        hotel_id="HT-LIS-201",
        destination="Lisbon",
        name="Tilework Terrace Boutique (Synthetic)",
        neighborhood="Alfama",
        tier="boutique",
        nightly_rate_usd=150.0,
        rating=4.8,
        vegetarian_breakfast=True,
    ),
    HotelOption(
        hotel_id="HT-LIS-202",
        destination="Lisbon",
        name="Tramline Hostel & Rooms (Synthetic)",
        neighborhood="Baixa",
        tier="budget",
        nightly_rate_usd=75.0,
        rating=4.3,
        vegetarian_breakfast=True,
    ),
    HotelOption(
        hotel_id="HT-LIS-203",
        destination="Lisbon",
        name="Tagus Palace Grand (Synthetic)",
        neighborhood="Chiado",
        tier="luxury",
        nightly_rate_usd=380.0,
        rating=4.9,
        vegetarian_breakfast=True,
    ),
    # Banff
    HotelOption(
        hotel_id="HT-BNF-301",
        destination="Banff",
        name="Pinecone Timber Lodge (Synthetic)",
        neighborhood="Downtown Banff",
        tier="boutique",
        nightly_rate_usd=190.0,
        rating=4.7,
        vegetarian_breakfast=True,
    ),
    HotelOption(
        hotel_id="HT-BNF-302",
        destination="Banff",
        name="Trailhead Bunkhouse (Synthetic)",
        neighborhood="Banff Avenue",
        tier="budget",
        nightly_rate_usd=95.0,
        rating=4.1,
        vegetarian_breakfast=False,
    ),
    HotelOption(
        hotel_id="HT-BNF-303",
        destination="Banff",
        name="Emerald Peak Chateau (Synthetic)",
        neighborhood="Spray Valley",
        tier="luxury",
        nightly_rate_usd=460.0,
        rating=4.9,
        vegetarian_breakfast=True,
    ),
]

SYNTHETIC_ACTIVITIES: list[ActivityOption] = [
    # Kyoto
    ActivityOption(
        activity_id="AC-KYO-101",
        destination="Kyoto",
        name="Dawn Bamboo Grove Walk & Tea Pavilion (Synthetic)",
        category="nature",
        duration_hours=2.5,
        price_usd=25.0,
        vegetarian_friendly=True,
        time_of_day="morning",
    ),
    ActivityOption(
        activity_id="AC-KYO-102",
        destination="Kyoto",
        name="Temple Shojin-Ryori Vegetarian Lunch (Synthetic)",
        category="food",
        duration_hours=1.5,
        price_usd=35.0,
        vegetarian_friendly=True,
        time_of_day="afternoon",
    ),
    ActivityOption(
        activity_id="AC-KYO-103",
        destination="Kyoto",
        name="Lantern Alley Heritage Architecture Tour (Synthetic)",
        category="culture",
        duration_hours=2.0,
        price_usd=30.0,
        vegetarian_friendly=True,
        time_of_day="evening",
    ),
    ActivityOption(
        activity_id="AC-KYO-104",
        destination="Kyoto",
        name="Charcoal Wagyu & Seafood Tasting (Synthetic)",
        category="food",
        duration_hours=2.0,
        price_usd=110.0,
        vegetarian_friendly=False,
        time_of_day="evening",
    ),
    # Lisbon
    ActivityOption(
        activity_id="AC-LIS-201",
        destination="Lisbon",
        name="Historic Tram & Miradouro Walking Tour (Synthetic)",
        category="architecture",
        duration_hours=3.0,
        price_usd=28.0,
        vegetarian_friendly=True,
        time_of_day="morning",
    ),
    ActivityOption(
        activity_id="AC-LIS-202",
        destination="Lisbon",
        name="Botanical Garden & Plant-Based Tapas Class (Synthetic)",
        category="food",
        duration_hours=2.5,
        price_usd=48.0,
        vegetarian_friendly=True,
        time_of_day="afternoon",
    ),
    ActivityOption(
        activity_id="AC-LIS-203",
        destination="Lisbon",
        name="Riverfront Sunset Acoustic Concert (Synthetic)",
        category="culture",
        duration_hours=2.0,
        price_usd=32.0,
        vegetarian_friendly=True,
        time_of_day="evening",
    ),
    ActivityOption(
        activity_id="AC-LIS-204",
        destination="Lisbon",
        name="Atlantic Shellfish Wharf Feast (Synthetic)",
        category="food",
        duration_hours=2.0,
        price_usd=85.0,
        vegetarian_friendly=False,
        time_of_day="evening",
    ),
    # Banff
    ActivityOption(
        activity_id="AC-BNF-301",
        destination="Banff",
        name="Turquoise Lake Guided Canoe Paddle (Synthetic)",
        category="adventure",
        duration_hours=3.0,
        price_usd=55.0,
        vegetarian_friendly=True,
        time_of_day="morning",
    ),
    ActivityOption(
        activity_id="AC-BNF-302",
        destination="Banff",
        name="Alpine Meadow Botanical Hike & Picnic (Synthetic)",
        category="nature",
        duration_hours=3.5,
        price_usd=35.0,
        vegetarian_friendly=True,
        time_of_day="afternoon",
    ),
    ActivityOption(
        activity_id="AC-BNF-303",
        destination="Banff",
        name="Mountain Observatory Stargazing & Hearth Soup (Synthetic)",
        category="culture",
        duration_hours=2.0,
        price_usd=40.0,
        vegetarian_friendly=True,
        time_of_day="evening",
    ),
    ActivityOption(
        activity_id="AC-BNF-304",
        destination="Banff",
        name="Ranch Bison Smokehouse Dinner (Synthetic)",
        category="food",
        duration_hours=2.0,
        price_usd=95.0,
        vegetarian_friendly=False,
        time_of_day="evening",
    ),
]

# Synthetic destination advisories served by the local MCP server
SYNTHETIC_ADVISORIES: dict[str, dict[str, Any]] = {
    "kyoto": {
        "destination": "Kyoto",
        "avg_daily_transit_usd": 14.0,
        "typical_weather": "Mild spring/autumn temperatures (14°C–22°C), light rain possible.",
        "local_transit_tip": "Use the synthetic IC Transit Pass for local buses and subways.",
        "vegetarian_note": "Shojin-ryori temple cuisine is traditionally 100% plant-based.",
        "safety_advisory": "Level 1 — Standard synthetic travel precautions.",
    },
    "lisbon": {
        "destination": "Lisbon",
        "avg_daily_transit_usd": 10.0,
        "typical_weather": "Sunny coastal climate (16°C–25°C) with evening breeze.",
        "local_transit_tip": "Wear comfortable walking shoes for steep cobblestone hills; 24h tram cards save money.",
        "vegetarian_note": "Plant-based cafés and Mediterranean dishes are widely available in Alfama and Chiado.",
        "safety_advisory": "Level 1 — Standard synthetic travel precautions.",
    },
    "banff": {
        "destination": "Banff",
        "avg_daily_transit_usd": 18.0,
        "typical_weather": "Crisp mountain air (6°C–19°C); layer clothing for chilly evenings.",
        "local_transit_tip": "Reserve synthetic park shuttles early to reach mountain lakes.",
        "vegetarian_note": "Most downtown lodges offer hearty plant-based soups and grain bowls.",
        "safety_advisory": "Level 1 — Carry water and check synthetic trail status before hiking.",
    },
}


def list_supported_destinations() -> list[str]:
    """Return sorted list of supported synthetic destination names."""
    return sorted({f.destination for f in SYNTHETIC_FLIGHTS})


def find_flight_by_id(flight_id: str) -> FlightOption | None:
    """Look up a synthetic flight by exact ID (case-insensitive)."""
    target = flight_id.strip().upper()
    for flight in SYNTHETIC_FLIGHTS:
        if flight.flight_id.upper() == target:
            return flight
    return None


def find_hotel_by_id(hotel_id: str) -> HotelOption | None:
    """Look up a synthetic hotel by exact ID (case-insensitive)."""
    target = hotel_id.strip().upper()
    for hotel in SYNTHETIC_HOTELS:
        if hotel.hotel_id.upper() == target:
            return hotel
    return None


def find_activity_by_id(activity_id: str) -> ActivityOption | None:
    """Look up a synthetic activity by exact ID (case-insensitive)."""
    target = activity_id.strip().upper()
    for activity in SYNTHETIC_ACTIVITIES:
        if activity.activity_id.upper() == target:
            return activity
    return None


class SyntheticBookingStore:
    """Lightweight SQLite store for mock bookings (idempotent & strictly local)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mock_bookings (
                    booking_id TEXT PRIMARY KEY,
                    destination TEXT NOT NULL,
                    nights INTEGER NOT NULL,
                    flight_id TEXT NOT NULL,
                    hotel_id TEXT NOT NULL,
                    activity_ids_json TEXT NOT NULL,
                    total_cost_usd REAL NOT NULL,
                    status TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def create_booking(
        self,
        destination: str,
        nights: int,
        flight_id: str,
        hotel_id: str,
        activity_ids: list[str],
        total_cost_usd: float,
    ) -> BookingReceipt:
        """Persist a synthetic booking receipt and return it."""
        receipt = BookingReceipt(
            booking_id=f"MOCK-{uuid.uuid4().hex[:8].upper()}",
            destination=destination,
            nights=nights,
            flight_id=flight_id,
            hotel_id=hotel_id,
            activity_ids=activity_ids,
            total_cost_usd=round(total_cost_usd, 2),
            status="CONFIRMED",
            created_at_utc=datetime.now(UTC).isoformat(),
        )
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO mock_bookings (
                    booking_id, destination, nights, flight_id, hotel_id,
                    activity_ids_json, total_cost_usd, status, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt.booking_id,
                    receipt.destination,
                    receipt.nights,
                    receipt.flight_id,
                    receipt.hotel_id,
                    json.dumps(receipt.activity_ids),
                    receipt.total_cost_usd,
                    receipt.status,
                    receipt.created_at_utc,
                ),
            )
            conn.commit()
        return receipt

    def list_bookings(self) -> list[BookingReceipt]:
        """Return all stored mock bookings ordered newest first."""
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT booking_id, destination, nights, flight_id, hotel_id,
                       activity_ids_json, total_cost_usd, status, created_at_utc
                FROM mock_bookings
                ORDER BY created_at_utc DESC
                """
            ).fetchall()
        return [
            BookingReceipt(
                booking_id=r[0],
                destination=r[1],
                nights=r[2],
                flight_id=r[3],
                hotel_id=r[4],
                activity_ids=json.loads(r[5]),
                total_cost_usd=r[6],
                status=r[7],
                created_at_utc=r[8],
            )
            for r in rows
        ]
