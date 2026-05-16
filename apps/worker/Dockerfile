# syntax=docker/dockerfile:1.7
# openJobsPredator — Celery worker image
#
# Builds a Playwright-capable Python runtime that can:
#   * scrape job boards (linkedin / glassdoor / foundit / IBM careers, etc.)
#   * OCR scanned CV files via Tesseract
#   * render HTML -> PDF via headless Chromium
#   * drive RPA form fills against target ATSes (Workday / Greenhouse / etc.)
#
# Queues consumed: default, scrape, cv, apply (see celery_app.task_routes).
#
# Build:
#   docker build -f apps/worker/Dockerfile -t openJobsPredator-worker:dev .
# Run:
#   docker run --rm --env-file .env openJobsPredator-worker:dev
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DEBIAN_FRONTEND=noninteractive

# ---------------------------------------------------------------------------
# System dependencies
#   * tesseract-ocr + chi_sim/eng language packs for image_ocr imports
#   * fonts-liberation for consistent PDF rendering
#   * libs required by Playwright's chromium build
# ---------------------------------------------------------------------------
RUN apt-get update && apt-get install --no-install-recommends -y \
        ca-certificates \
        curl \
        git \
        build-essential \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-chi-sim \
        fonts-liberation \
        fonts-noto-cjk \
        libnss3 \
        libnspr4 \
        libatk1.0-0 \
        libatk-bridge2.0-0 \
        libcups2 \
        libdrm2 \
        libxkbcommon0 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxrandr2 \
        libgbm1 \
        libpango-1.0-0 \
        libpangocairo-1.0-0 \
        libcairo2 \
        libasound2 \
        libatspi2.0-0 \
        libwayland-client0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ---------------------------------------------------------------------------
# Python dependencies — copy the project and install editable.
# ---------------------------------------------------------------------------
COPY pyproject.toml README.md /app/
COPY packages /app/packages
COPY apps /app/apps

RUN pip install --upgrade pip \
 && pip install -e .[dev]

# Install Playwright chromium with its system deps already provisioned above.
RUN playwright install --with-deps chromium

# ---------------------------------------------------------------------------
# Runtime config
# ---------------------------------------------------------------------------
ENV PYTHONPATH=/app \
    C_FORCE_ROOT=1

# Non-root user for safety (Playwright is fine running rootless once the
# /ms-playwright cache is world-readable).
RUN useradd --create-home --shell /bin/bash worker \
 && chown -R worker:worker /app /ms-playwright

USER worker

CMD ["celery", "-A", "apps.worker.celery_app", "worker", "-l", "info", "-Q", "default,scrape,cv,apply"]
