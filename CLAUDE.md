# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Multi-tenant SaaS that ingests resumes/LinkedIn data, scrapes job sites via Playwright, generates job-tailored CVs through a pluggable LLM gateway, auto-fills application forms, and tracks applications. Backend is FastAPI + Celery + SQLite (WAL); frontend is React 18 + Vite + TypeScript. See `openJobsPredator-PRD_v1.0.md` for the authoritative spec — code comments often reference its sections (e.g. "PRD §5.3", "§F3.4").

## Commands

All commands are run from the repo root (`D:\workspace\openJobsPredator`) in PowerShell.

### First-time setup
```powershell
docker compose up -d redis
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
playwright install chromium
python -m scripts.make_master_kek      # paste output into .env as MASTER_KEK_BASE64
alembic upgrade head
python scripts/bootstrap_admin.py      # seeds admin/admin123
python scripts/seed_sites.py
python scripts/seed_llm_configs.py
```

### Run
```powershell
uvicorn apps.api.main:app --reload --port 18000
celery -A apps.worker.celery_app worker -l info -Q default,scrape,cv,apply
cd apps/web; npm install; npm run dev   # http://localhost:15173
# Or all-in-one:
docker compose up --build
```

### Migrations
```powershell
alembic revision -m "describe change"     # autogenerate is OFF; write SQL/ops by hand
alembic upgrade head
alembic downgrade -1
```

### Tests / lint / typecheck
```powershell
pytest                                    # pytest-asyncio is in auto mode (pyproject.toml)
pytest tests/path/to/test_file.py::test_name
pytest -k "pattern"
ruff check .                              # lint (rules: E,F,W,I,UP,B,SIM,RUF; line-length 100)
ruff format .
mypy .                                    # strict mode
cd apps/web; npm run lint                 # eslint --max-warnings 0
cd apps/web; npm run build                # tsc -b && vite build
```

### Dev reset (destructive — drops DB and attachments, re-seeds)
```powershell
python -m scripts.dev_reset               # refuses to run unless APP_ENV=development
```

## Architecture

### Monorepo layout
- `apps/api/` — FastAPI. Entry: `apps/api/main.py::create_app()`. Routers auto-loaded from `apps/api/routers/` and mounted under `/api/v1`. WebSockets under `/ws` (search progress, apply progress).
- `apps/worker/` — Celery. Entry: `apps/worker/celery_app.py`. Tasks auto-discovered from `apps/worker/tasks/`; routed to 4 queues by module: `search.*→scrape`, `cv_generate.*→cv`, `apply.*→apply`, `profile_import.*→default`.
- `apps/web/` — Vite + React + TS + Tailwind + shadcn/Radix. State: TanStack Query (server) + Zustand (UI).
- `packages/` — backend libraries shared by api and worker (never import from `apps/` here).
- `scripts/` — bootstrap + seed utilities, invoked as `python -m scripts.<name>` or `python scripts/<name>.py`.

### Tenant isolation (load-bearing)
Every tenant-scoped table carries `tenant_id`. Enforcement happens at two layers:
1. **JWT → request.state**: `apps/api/middleware/tenant_scope.py` decodes the bearer token and populates `request.state.tenant_id` / `user_id`.
2. **Dependency-injected scoping**: routers use `apps/api/deps.py` helpers — `get_current_user`, `get_tenant_id`, `require_permission("perm.code")`, `require_platform_admin`. `is_platform_admin == 1` bypasses RBAC checks. Repository-layer queries must filter by `tenant_id`; cross-tenant access raises `TenantIsolationError` (mapped to 404 by `packages/common/errors.register_error_handlers`).

When adding endpoints: declare permission dependencies, never trust client-supplied `tenant_id`.

### Database
- SQLite via `aiosqlite`, WAL mode, `foreign_keys=ON`, set in `packages/db/session.py` via a `connect` event listener. All access is async (`AsyncSession`).
- Models in `packages/db/models.py` mirror PRD §5.3 DDL. JSON columns are `String` here; `json_valid(...)` CHECK constraints live in the migrations.
- FTS5 virtual tables (`profiles_fts`, `jobs_fts`) are raw SQL in Alembic migrations — **not** SQLAlchemy models.
- IDs are UUIDv7 strings (`packages/common/ids.py`), sortable.
- Repositories in `packages/db/repositories/` are the right place for tenant-scoped queries; routers should call repos rather than constructing SQL inline.

### LLM gateway
`packages/llm/gateway.py::LLMGateway` is the single entry point for prompt calls.
- Built from an `llm_configs` row via `LLMGateway.from_config_row(row)` — decrypts `api_key_enc` with the master KEK (`packages/security/crypto.open_with_kek`).
- Providers in `packages/llm/providers/` (openai, anthropic, gemini, doubao, qwen) implement `LLMProvider` from `packages/llm/base.py`; resolved by `get_provider(name, api_key=..., base_url=...)`.
- Prompts are versioned markdown files in `packages/llm/prompts/<name>.md` with `## SYSTEM` and `## USER` sections; placeholders are `{{name}}`. Constants: `CV_GENERATE_PROMPT_VERSION`, `MATCH_SCORE_PROMPT_VERSION`, `FORM_UNDERSTAND_PROMPT_VERSION`, `JD_KEYSKILLS_PROMPT_VERSION`. When changing prompt semantics, bump the version (new file) — do not edit in place.
- Calls validate output against Pydantic schemas; on JSON/schema failure the gateway retries once with `STRICTER_RETRY_SUFFIX`. Returned dicts include a `_meta` block (provider, model, prompt_version, tokens_in/out, retried).

### Scrapers vs Adapters (don't confuse them)
- **Scrapers** (`packages/scrapers/`): site-specific job-search readers (LinkedIn Jobs, Glassdoor, foundit.sg, careers.ibm.com, credly, linkedin profile). Implement the `JobScraper` protocol in `scrapers/base.py` and yield `JobListing` from `search(ctx, SearchInput)`.
- **Adapters** (`packages/adapters/`): site-specific application-form fillers (workday, greenhouse, lever, ibm_kenexa, plus the LLM-driven `generic_dom_visual`). Implement the `FormAdapter` protocol in `adapters/base.py` with `matches → plan → execute`.
- Both run inside a Playwright `BrowserContext` from `scrapers/base.open_browser_context()`. Per-site cookies/credentials are stored encrypted (per-tenant DEK sealed by the master KEK).

### Encryption at rest
`packages/security/crypto.py` uses AES-256-GCM. The master KEK is 32 bytes base64-encoded in `MASTER_KEK_BASE64` (env). Pattern: generate per-tenant DEKs with `generate_dek()`, seal payloads (cookies, API keys, MFA secrets) with the DEK, store the DEK sealed under the master KEK. `seal_with_kek` / `open_with_kek` are the shortcuts used by `llm_configs.api_key_enc` and similar columns.

### Document parsing & rendering
- Parsing: `packages/parsers/` — pdf (`pdfplumber`/`pypdf`), docx (`python-docx`/`mammoth`), images (Tesseract via `packages/ocr/`).
- Rendering: `packages/rendering/` — Jinja2 HTML templates (`templates/default.html`, `modern.html`, `classic.html`, `print.css`), PDF via WeasyPrint (`html_to_pdf.py`), DOCX via `docx_renderer.py`.

## Conventions

- Python: `from __future__ import annotations` throughout; type hints are strict (mypy strict). Use `structlog`-style key/value logs via `packages.common.logging.get_logger(__name__)` — don't use plain `print` outside scripts.
- Times: store and emit UTC ISO-8601 strings (`packages/common/time.utc_now_iso`).
- Errors: raise the domain errors from `packages/common/errors` (e.g. `UnauthorizedError`, `ForbiddenError`, `TenantIsolationError`) — they have registered handlers that produce correct HTTP status codes.
- Settings: use `packages.common.config.get_settings()` (cached); add new env-backed config as fields on `Settings`, mirroring `.env.example`.
- Async only at the data layer — no sync DB calls. Workers use the same `packages.db.session` engine.
