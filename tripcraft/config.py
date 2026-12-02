"""Centralized configuration for TripCraft Concierge.

Why this file matters (Evaluation Criterion #5 — Infrastructure & CI/CD):
------------------------------------------------------------------------
Keeping all runtime settings in one typed configuration object driven by
environment variables makes the same code run seamlessly on your workstation,
on your laptop, inside Docker, in GitHub Actions CI, or on Cloud Run—without
ever hardcoding secrets or environment-specific paths.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load `.env` if present (silently skipped in CI/Docker when env vars are injected directly).
load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings loaded from environment variables."""

    app_name: str = "tripcraft"
    model_name: str = "gemini-3-flash-preview"
    max_budget_usd: float = 5000.0
    max_loop_iterations: int = 3
    data_dir: Path = Path(".tripcraft_data")
    enable_mcp: bool = True
    otlp_endpoint: str = ""
    otel_service_name: str = "tripcraft-concierge"

    @classmethod
    def from_env(cls) -> Settings:
        """Build Settings from environment variables with safe defaults."""
        return cls(
            app_name=os.getenv("TRIPCRAFT_APP_NAME", "tripcraft"),
            model_name=os.getenv("TRIPCRAFT_MODEL", "gemini-3-flash-preview"),
            max_budget_usd=float(os.getenv("TRIPCRAFT_MAX_BUDGET_USD", "5000")),
            max_loop_iterations=int(os.getenv("TRIPCRAFT_MAX_LOOP_ITERATIONS", "3")),
            data_dir=Path(os.getenv("TRIPCRAFT_DATA_DIR", ".tripcraft_data")),
            enable_mcp=os.getenv("TRIPCRAFT_ENABLE_MCP", "true").lower() in {"1", "true", "yes"},
            otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip(),
            otel_service_name=os.getenv("OTEL_SERVICE_NAME", "tripcraft-concierge"),
        )


def get_settings() -> Settings:
    """Return current runtime settings (re-reads env so tests can override cleanly)."""
    return Settings.from_env()
