"""Tests for persistent Session, Long-Term Memory, Artifact storage, and State Scopes."""

from __future__ import annotations

from pathlib import Path

import pytest
from google.adk.events import Event
from google.genai import types

from tripcraft.config import Settings
from tripcraft.memory import (
    archive_session_to_memory,
    create_persistent_services,
    summarize_state_scopes,
)


def test_summarize_state_scopes() -> None:
    grouped = summarize_state_scopes(
        {
            "user:preferences": {},
            "app:catalog_version": "1.0",
            "temp:cost_check_count": 2,
            "draft_itinerary": "Kyoto Plan",
        }
    )
    assert grouped == {
        "user": ["user:preferences"],
        "app": ["app:catalog_version"],
        "temp": ["temp:cost_check_count"],
        "session": ["draft_itinerary"],
    }


@pytest.mark.asyncio
async def test_persistent_sqlite_memory_and_file_artifacts(tmp_path: Path) -> None:
    settings = Settings(app_name="tripcraft", data_dir=tmp_path)
    services = create_persistent_services(settings)

    # Create Session 1 with a user message stating dietary & flight preferences
    session = await services.session_service.create_session(
        app_name="tripcraft",
        user_id="traveler_42",
        session_id="session_alpha",
    )
    event = Event(
        invocation_id="inv-mem-1",
        author="user",
        content=types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text="Please remember I am strictly vegetarian and avoid red-eye flights."
                )
            ],
        ),
    )
    await services.session_service.append_event(session=session, event=event)

    archived = await archive_session_to_memory(
        services,
        app_name="tripcraft",
        user_id="traveler_42",
        session_id="session_alpha",
    )
    assert archived is True

    # Simulate restart by constructing a brand-new services instance on the same data_dir
    restarted_services = create_persistent_services(settings)
    search_resp = await restarted_services.memory_service.search_memory(
        app_name="tripcraft",
        user_id="traveler_42",
        query="vegetarian red-eye",
    )
    assert len(search_resp.memories) >= 1
    combined_text = " ".join(
        p.text
        for m in search_resp.memories
        if m.content and m.content.parts
        for p in m.content.parts
        if getattr(p, "text", None)
    )
    assert "vegetarian" in combined_text.lower()

    # Verify FileArtifactService persists versioned Markdown artifacts
    v0 = await restarted_services.artifact_service.save_artifact(
        app_name="tripcraft",
        user_id="traveler_42",
        session_id="session_alpha",
        filename="kyoto_itinerary.md",
        artifact=types.Part.from_bytes(data=b"# Kyoto v0", mime_type="text/markdown"),
    )
    v1 = await restarted_services.artifact_service.save_artifact(
        app_name="tripcraft",
        user_id="traveler_42",
        session_id="session_alpha",
        filename="kyoto_itinerary.md",
        artifact=types.Part.from_bytes(data=b"# Kyoto v1", mime_type="text/markdown"),
    )
    assert v0 == 0
    assert v1 == 1
    loaded = await restarted_services.artifact_service.load_artifact(
        app_name="tripcraft",
        user_id="traveler_42",
        session_id="session_alpha",
        filename="kyoto_itinerary.md",
        version=1,
    )
    assert loaded is not None
    assert loaded.inline_data is not None
    assert loaded.inline_data.data == b"# Kyoto v1"
