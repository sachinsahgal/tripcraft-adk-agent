#!/usr/bin/env bash
# ==============================================================================
# Package TripCraft Concierge into a clean, public-safe ZIP for submission or
# copying to your personal laptop.
#
# Automatically excludes:
#   - `.env` (secrets)
#   - `.venv/` (local virtual environment)
#   - `.tripcraft_data/` (local traces, memory, SQLite bookings)
#   - Python / pytest / mypy / ruff caches and `.git/`
# ==============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_ZIP="${PROJECT_DIR}/tripcraft-adk-agent-submission.zip"

cd "${PROJECT_DIR}"

echo "[1/3] Running public-safety secret check..."
python3 - << 'EOF'
import pathlib, re, sys

forbidden = [
    (r"AIza[0-9A-Za-z\-_]{35}", "Possible hardcoded Google API key"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "Possible private key material"),
    (r"ghp_[0-9A-Za-z]{36}", "Possible GitHub personal access token"),
]
skip_dirs = {".git", ".venv", ".tripcraft_data", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
issues = []
for path in pathlib.Path(".").rglob("*"):
    if not path.is_file():
        continue
    if any(part in skip_dirs for part in path.parts) or path.name == ".env" or path.suffix == ".zip":
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    for pattern, label in forbidden:
        if re.search(pattern, text):
            issues.append(f"  - {path}: {label}")
if issues:
    print("ERROR: Found potential secrets:\n" + "\n".join(issues))
    sys.exit(1)
print("OK: No secrets detected in files to be packaged.")
EOF

echo "[2/3] Creating clean archive at ${OUT_ZIP}..."
rm -f "${OUT_ZIP}"
zip -r "${OUT_ZIP}" . \
  -x ".git/*" \
  -x ".venv/*" \
  -x ".env" \
  -x ".env.*" \
  -x "!.env.example" \
  -x ".tripcraft_data/*" \
  -x "**/.adk/*" \
  -x ".adk/*" \
  -x "*.db" \
  -x "*.egg-info/*" \
  -x "**/__pycache__/*" \
  -x ".pytest_cache/*" \
  -x ".mypy_cache/*" \
  -x ".ruff_cache/*" \
  -x "*.pyc" \
  -x "*.zip"

# Re-add .env.example explicitly in case zip glob excluded .env.*
zip -u "${OUT_ZIP}" .env.example >/dev/null

echo "[3/3] Done! Archive size:"
ls -lh "${OUT_ZIP}"
