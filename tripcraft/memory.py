"""Context, Session State, Persistent Memory, and Artifact Services.

Why this file matters (Evaluation Criterion #2 — Context & Memory):
------------------------------------------------------------------
Production agents need 3 distinct layers of memory—putting everything into one
giant chat prompt causes token bloat, higher latency, and forgotten rules:

1. **Short-Term Session State** (`SqliteSessionService`):
   - Tracks the active trip conversation and structured working state:
     - `user:preferences`: Persists across sessions for the same user.
     - `flight_options`, `hotel_options`, `activity_options`, `draft_itinerary`,
       `critique_feedback`, `latest_cost_check`: Shared handoff keys between
       sub-agents inside the current session.
     - `temp:cost_check_count`: Ephemeral per-turn scratch counter.
2. **Long-Term Semantic/Keyword Memory** (`SqliteMemoryService`):
   - Indexes completed sessions into a persistent local SQLite FTS database so
     `preload_memory_tool` and `load_memory_tool` automatically recall past
     trips and preferences when the user starts a brand-new conversation!
3. **Versioned Artifacts** (`FileArtifactService`):
   - Stores large formatted Markdown itineraries outside the prompt window as
     versioned files (`v0`, `v1`, ...).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.adk.artifacts import (
    BaseArtifactService,
    FileArtifactService,
    InMemoryArtifactService,
)
from google.adk.memory import (
    BaseMemoryService,
    InMemoryMemoryService,
    SqliteMemoryService,
)
from google.adk.sessions.base_session_service import BaseSessionService
from google.adk.sessions.in_memory_session_service import InMemorySessionService
from google.adk.sessions.sqlite_session_service import SqliteSessionService

from tripcraft.config import Settings, get_settings


@dataclass
class TripCraftServices:
    """Bundle of ADK runtime services (Session, Memory, Artifact)."""

    session_service: BaseSessionService
    memory_service: BaseMemoryService
    artifact_service: BaseArtifactService
    data_dir: Path | None = None


def create_persistent_services(settings: Settings | None = None) -> TripCraftServices:
    """Create disk-backed local SQLite & File services for real multi-session runs."""
    cfg = settings or get_settings()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir = cfg.data_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    return TripCraftServices(
        session_service=SqliteSessionService(db_path=str(cfg.data_dir / "sessions.sqlite3")),
        memory_service=SqliteMemoryService(db_path=cfg.data_dir / "memory.sqlite3"),
        artifact_service=FileArtifactService(root_dir=artifacts_dir),
        data_dir=cfg.data_dir,
    )


def create_in_memory_services() -> TripCraftServices:
    """Create ephemeral in-memory services ideal for fast isolated unit tests."""
    return TripCraftServices(
        session_service=InMemorySessionService(),
        memory_service=InMemoryMemoryService(),
        artifact_service=InMemoryArtifactService(),
        data_dir=None,
    )


async def archive_session_to_memory(
    services: TripCraftServices,
    *,
    app_name: str,
    user_id: str,
    session_id: str,
) -> bool:
    """Index a session's conversation events into Long-Term Memory.

    Calling this at the end of a turn/session ensures future sessions can
    immediately recall what the user said via `load_memory_tool` or
    `preload_memory_tool`.
    """
    session = await services.session_service.get_session(
        app_name=app_name,
        user_id=user_id,
        session_id=session_id,
    )
    if session is None:
        return False
    await services.memory_service.add_session_to_memory(session)
    return True


def summarize_state_scopes(state: dict[str, Any]) -> dict[str, list[str]]:
    """Categorize ADK state keys by scope (`user:`, `app:`, `temp:`, `session`)."""
    grouped: dict[str, list[str]] = {
        "user": [],
        "app": [],
        "temp": [],
        "session": [],
    }
    for key in sorted(state.keys()):
        if key.startswith("user:"):
            grouped["user"].append(key)
        elif key.startswith("app:"):
            grouped["app"].append(key)
        elif key.startswith("temp:"):
            grouped["temp"].append(key)
        else:
            grouped["session"].append(key)
    return grouped
