# syntax=docker/dockerfile:1.7
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# ---------------------------------------------------------------------------
# System dependencies
#   * tesseract-ocr            — pytesseract OCR backend
#   * libxml2-dev, libxslt-dev — lxml / beautifulsoup4 native deps
#   * libcairo2, libpango*,
#     libgobject-2.0-0         — weasyprint rendering stack
#   * fonts-liberation         — sane default fonts for PDF output
#   * chromium                 — playwright runtime (chromium engine)
# ---------------------------------------------------------------------------
RUN apt-get update && apt-get install --no-install-recommends -y \
        build-essential \
        curl \
        ca-certificates \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-chi-sim \
        libxml2-dev \
        libxslt-dev \
        libcairo2 \
        libgobject-2.0-0 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libffi-dev \
        shared-mime-info \
        fonts-liberation \
        chromium \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first to maximise layer caching.
COPY pyproject.toml ./
COPY packages ./packages
COPY apps ./apps
COPY scripts ./scripts
COPY alembic.ini ./alembic.ini

RUN pip install --upgrade pip \
    && pip install -e ".[dev]"

# Install playwright browsers (chromium only — system chromium above is for
# fallback; playwright manages its own pinned build).
RUN python -m playwright install chromium || true

EXPOSE 8000

CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
