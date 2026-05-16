# openJobsPredator

Multi-tenant SaaS web application that helps job seekers build rich professional profiles, find matching jobs across a configurable matrix of job sites via Playwright-based RPA, generate job-tailored CVs with a pluggable LLM (Doubao / Qwen / OpenAI / Anthropic / Gemini), auto-fill application forms on target career sites, and track every application end-to-end. The platform ships with an administrative tenant (seeded `admin / admin123`) for managing roles, permissions, and tenants via RBAC.

## Tech stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.x (async), SQLite (WAL), Celery + Redis, Playwright, Pydantic v2
- **Frontend:** React 18 + Vite + TypeScript + Tailwind + shadcn / Radix

## Quick start

```powershell
# Windows PowerShell — from D:\workspace\openJobsPredator
docker compose up -d redis
python -m venv .venv && .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
playwright install chromium
alembic upgrade head
python scripts/bootstrap_admin.py
python scripts/seed_sites.py
python scripts/seed_llm_configs.py

# In another terminal
uvicorn apps.api.main:app --reload --port 18000

# In another terminal
cd apps/web && npm install && npm run dev

# All-in-one once stable
docker compose up --build
```

## Project layout (top level)

```
.
├── apps/
│   ├── api/        # FastAPI service
│   ├── worker/     # Celery worker (RPA / CV / Apply queues)
│   └── web/        # React + Vite frontend
├── packages/
│   └── db/         # Shared DB models + Alembic migrations
├── data/
│   ├── sqlite/     # SQLite database files (gitignored)
│   └── attachments/# User-uploaded artifacts (gitignored)
├── scripts/        # Bootstrap & seed scripts
├── pyproject.toml
├── docker-compose.yml
├── alembic.ini
└── .env.example
```

## Configuration

Copy `.env.example` to `.env` and fill in secrets (JWT key, master KEK, LLM provider keys, admin bootstrap, etc.):

```powershell
Copy-Item .env.example .env
```

## Documentation

See **`openJobsPredator-PRD_v1.0.md`** for the full spec (architecture, data model, API surface, RBAC, RPA workflows, LLM gateway, security, and rollout plan).
