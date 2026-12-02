# syntax=docker/dockerfile:1
# ==============================================================================
# TripCraft Concierge — Production-Ready Multi-Stage Dockerfile
# ==============================================================================
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY tripcraft ./tripcraft
COPY cli.py ./

RUN pip install --upgrade pip && \
    pip wheel --wheel-dir /wheels .

# ---- Runtime stage (lean, non-root user for security) ------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    TRIPCRAFT_DATA_DIR=/tmp/tripcraft_data

RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels

COPY tripcraft ./tripcraft
COPY evals ./evals
COPY cli.py ./

RUN mkdir -p /tmp/tripcraft_data && chown -R appuser:appuser /app /tmp/tripcraft_data
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/list-apps')" || exit 1

CMD ["adk", "web", "--host", "0.0.0.0", "--port", "8000", "."]
