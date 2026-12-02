"""Interactive Terminal CLI for TripCraft Concierge.

Why this script exists:
-----------------------
While `adk web .` gives you a visual browser interface, this CLI demonstrates
how to wire an ADK `Runner` programmatically with persistent local SQLite
sessions, persistent SQLite Long-Term Memory, File Artifacts, and live
observability metrics.

Special learning commands inside the chat:
  /new       - Archive the current session into Long-Term Memory and start a
               brand-new session (great for testing cross-session recall!).
  /state     - Inspect current session state grouped by ADK scope (`user:`, `session`, `temp:`).
  /metrics   - Print live observability telemetry (agent calls, tool latencies, tokens).
  /artifacts - List saved Markdown itinerary artifacts on disk.
  /quit      - Archive session to memory and exit cleanly.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid

from google.adk.runners import Runner
from google.genai import types

from tripcraft.agent import build_app
from tripcraft.config import get_settings
from tripcraft.memory import (
    archive_session_to_memory,
    create_persistent_services,
    summarize_state_scopes,
)


async def run_cli() -> None:
    """Run an interactive multi-session terminal conversation with TripCraft."""
    settings = get_settings()
    if (
        not os.getenv("GOOGLE_API_KEY")
        and os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE").upper() != "TRUE"
    ):
        print(
            "WARNING: GOOGLE_API_KEY is not set in your environment or `.env`.\n"
            "  1. Copy `.env.example` to `.env` and add your Gemini API key.\n"
            "  2. Or run `make demo` / `make test` to try the offline walkthrough without an API key.\n"
        )
        sys.exit(1)

    adk_app, obs_plugin = build_app(settings=settings, include_logging_plugin=False)
    services = create_persistent_services(settings)
    runner = Runner(
        app=adk_app,
        session_service=services.session_service,
        memory_service=services.memory_service,
        artifact_service=services.artifact_service,
    )

    user_id = os.getenv("TRIPCRAFT_USER_ID", "demo_traveler")
    session_id = f"session-{uuid.uuid4().hex[:8]}"
    await services.session_service.create_session(
        app_name=adk_app.name,
        user_id=user_id,
        session_id=session_id,
    )

    print("=" * 72)
    print("TripCraft Concierge — Interactive Multi-Agent CLI (100% Synthetic)")
    print(f"User: {user_id} | Session: {session_id} | Model: {settings.model_name}")
    print("Commands: /new  /state  /metrics  /artifacts  /quit")
    print("=" * 72)

    try:
        while True:
            try:
                user_input = input("\nYou > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting...")
                break

            if not user_input:
                continue

            if user_input == "/quit":
                await archive_session_to_memory(
                    services,
                    app_name=adk_app.name,
                    user_id=user_id,
                    session_id=session_id,
                )
                print("Session archived to Long-Term Memory. Goodbye!")
                break

            if user_input == "/new":
                await archive_session_to_memory(
                    services,
                    app_name=adk_app.name,
                    user_id=user_id,
                    session_id=session_id,
                )
                session_id = f"session-{uuid.uuid4().hex[:8]}"
                await services.session_service.create_session(
                    app_name=adk_app.name,
                    user_id=user_id,
                    session_id=session_id,
                )
                print(f"[Memory] Previous session indexed! Started fresh session: {session_id}")
                continue

            if user_input == "/state":
                sess = await services.session_service.get_session(
                    app_name=adk_app.name,
                    user_id=user_id,
                    session_id=session_id,
                )
                state = dict(sess.state) if sess else {}
                print("[State Scopes]", json.dumps(summarize_state_scopes(state), indent=2))
                print("[user:preferences]", json.dumps(state.get("user:preferences", {}), indent=2))
                continue

            if user_input == "/metrics":
                print("[Observability Metrics]")
                print(json.dumps(obs_plugin.metrics.to_summary_dict(), indent=2))
                continue

            if user_input == "/artifacts":
                keys = await services.artifact_service.list_artifact_keys(
                    app_name=adk_app.name,
                    user_id=user_id,
                    session_id=session_id,
                )
                print("[Saved Artifacts]", keys or "(none yet in this session)")
                continue

            content = types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_input)],
            )
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=content,
            ):
                if event.content and event.content.parts:
                    text_parts = [p.text for p in event.content.parts if getattr(p, "text", None)]
                    if text_parts and event.is_final_response():
                        print(f"\n[{event.author}] > " + "\n".join(text_parts))

            # Archive after each turn so Long-Term Memory stays up to date
            await archive_session_to_memory(
                services,
                app_name=adk_app.name,
                user_id=user_id,
                session_id=session_id,
            )
    finally:
        await runner.close()


if __name__ == "__main__":
    asyncio.run(run_cli())
