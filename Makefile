.PHONY: help setup run-web run-cli run-api test lint typecheck eval demo docker-up docker-down zip

PYTHON := .venv/bin/python
ADK := .venv/bin/adk
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff
MYPY := .venv/bin/mypy
ALLOW_ORIGINS ?= regex:.*

help:
	@echo "TripCraft Concierge — Common Commands"
	@echo "  make setup        Install dependencies into .venv"
	@echo "  make run-web      Launch visual ADK Web UI (http://localhost:8000)"
	@echo "  make run-cli      Launch interactive terminal chat with cross-session memory"
	@echo "  make run-api      Launch ADK FastAPI server (http://localhost:8000)"
	@echo "  make demo         Run the scripted rubric walkthrough (offline-safe)"
	@echo "  make test         Run unit, guardrail, MCP, memory, telemetry & workflow tests"
	@echo "  make lint         Run Ruff linter & formatter check"
	@echo "  make typecheck    Run Mypy static type checker"
	@echo "  make eval         Run ADK evaluation suite (requires GOOGLE_API_KEY)"
	@echo "  make docker-up    Start TripCraft + Jaeger trace viewer with Docker Compose"
	@echo "  make docker-down  Stop Docker Compose stack"
	@echo "  make zip          Create a clean public-safe submission ZIP archive"

setup:
	python3 -m venv .venv
	.venv/bin/pip install -e ".[dev]"

run-web:
	$(ADK) web --host 0.0.0.0 --port 8000 --allow_origins="$(ALLOW_ORIGINS)" .

run-cli:
	$(PYTHON) cli.py

run-api:
	$(ADK) api_server --host 0.0.0.0 --port 8000 --allow_origins="$(ALLOW_ORIGINS)" .

demo:
	$(PYTHON) scripts/demo_walkthrough.py

test:
	$(PYTEST)

lint:
	$(RUFF) check tripcraft tests cli.py scripts
	$(RUFF) format --check tripcraft tests cli.py scripts

typecheck:
	$(MYPY) tripcraft

eval:
	$(ADK) eval tripcraft evals/tripcraft.evalset.json --config_file_path evals/test_config.json

docker-up:
	docker compose up --build

docker-down:
	docker compose down

zip:
	bash scripts/export_submission_zip.sh
