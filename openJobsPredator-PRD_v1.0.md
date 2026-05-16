# openJobsPredator — Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Product Name | **openJobsPredator** (working title) |
| Version | 1.0.0 |
| Date | 2026-05-14 |
| Status | Draft → for engineering kick-off |
| Owner | Product / Engineering |
| Project Root | `D:\workspace\open_jobs_predator` |
| Document Type | Product Requirements Document (PRD) |

---

## 1. Executive Summary

openJobsPredator is a **multi-tenant SaaS web application** that helps job seekers:

1. **Build & manage rich professional profiles** (LinkedIn-grade fields + certificates from Credly), imported from PDF / DOCX / images (OCR) / direct scraping of `linkedin.com`.
2. **Find matching jobs at scale** across a configurable **matrix of job sites** (LinkedIn Jobs, Glassdoor, foundit.sg, careers.ibm.com, …) using **Playwright-based RPA** with per-site authenticated sessions.
3. **Generate a job-tailored CV with one click** using a configurable **LLM** (Doubao / Qwen / OpenAI / Anthropic / Gemini).
4. **Auto-fill the application form** on the target company's career site using **DOM + visual (OCR/LLM) understanding**.
5. **Track every application end-to-end** via a CRUD application-management module.

The platform ships with an **administrative tenant** seeded with credentials `admin / admin123` for managing roles, permissions, and tenants (RBAC).

---

## 2. Goals & Non-Goals

### 2.1 Goals
- Cut a serious job-seeker's per-application cost from ~30 min to **< 1 min** of human time.
- Centralise profile, search, CV, and application-tracking workflows in one tool.
- Be **pluggable**: any job site, any LLM, any auth mechanism — all configurable from the UI.
- Be **safe**: store credentials/cookies encrypted at rest; never leak data across tenants.

### 2.2 Non-Goals (v1)
- Recruiter-side / employer-facing features.
- Mobile-native apps (responsive web only).
- Payment, billing, subscription gating (single self-hosted SKU in v1).
- Multi-language UI (English first; i18n-ready but only `en-US` shipped).

---

## 3. Personas

| Persona | Need | Key Flows |
|---|---|---|
| **Job seeker (primary)** | One-stop place to apply to many jobs with tailored CVs | Profile → Search → Generate CV → Apply → Track |
| **Tenant admin** | Manage their own users/roles inside their tenant | RBAC mgmt within tenant scope |
| **Platform admin** (`admin/admin123`) | Manage tenants, global roles, system settings | Full RBAC, tenant CRUD, audit |

---

## 4. High-Level Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        Web GUI (React + Vite)                    │
│   Profile · Matrix Search · CV Studio · Applications · Settings  │
└───────────────────────────────┬──────────────────────────────────┘
                                │ REST + WebSocket (job progress)
┌───────────────────────────────▼──────────────────────────────────┐
│            API Service  (FastAPI · Python 3.11+)                 │
│  ┌───────────────┐ ┌──────────────┐ ┌────────────────────────┐  │
│  │ Auth & RBAC   │ │ Profiles API │ │ Jobs / CV / Apply APIs │  │
│  └───────────────┘ └──────────────┘ └────────────────────────┘  │
└───┬─────────────┬─────────────┬─────────────────┬───────────────┘
    │             │             │                 │
    ▼             ▼             ▼                 ▼
┌────────┐  ┌──────────┐  ┌─────────────┐  ┌────────────────┐
│ SQLite │  │ Task Q   │  │  RPA Worker │  │ LLM Gateway    │
│  (WAL) │  │ (Celery/ │  │ (Playwright │  │ (Doubao/Qwen/  │
│        │  │  RQ)     │  │ + Tesseract)│  │  OpenAI/Claude/│
│        │  │          │  │             │  │  Gemini)       │
└────────┘  └──────────┘  └─────────────┘  └────────────────┘
```

### 4.1 Tech Stack

| Layer | Choice | Rationale |
|---|---|---|
| Backend | **Python 3.11 + FastAPI** | Async, OpenAPI-native, plays well with Playwright/Tesseract |
| Frontend | **React 18 + Vite + TypeScript + Tailwind + shadcn/ui** | Fast DX, modern, accessible |
| State | TanStack Query + Zustand | Server cache + lightweight UI state |
| ORM | **SQLAlchemy 2.x** (async) + Alembic migrations | Mature, type-safe |
| DB | **SQLite (WAL mode)** with `aiosqlite` | Per requirements; portable, zero-ops |
| Task queue | **Celery** with Redis broker (fallback: RQ) | Long-running scrapes/CV gen |
| RPA / Scraping | **Playwright (Python)** with persistent contexts | Headless + headed, cookie persistence |
| OCR | **Tesseract** via `pytesseract` (local) | Per requirement; offline-capable |
| Doc parsing | `pdfplumber`, `pypdf`, `python-docx`, `mammoth` | Robust CV ingestion |
| LLM | Pluggable provider abstraction (see §10) | Doubao/Qwen/OpenAI/Anthropic/Gemini |
| Auth | JWT (access+refresh) + Argon2id password hashes | Modern, NIST-aligned |
| Crypto-at-rest | AES-256-GCM via `cryptography`, key in env / OS keystore | Cookies, passwords for 3rd-party sites |
| Packaging | Docker Compose (api, worker, redis, web) | Single-command stand-up |

---

## 5. Data Architecture (SQLite)

### 5.1 Design Principles
- **UUIDv7** primary keys (sortable + globally unique) stored as `TEXT`.
- **Soft-delete** via `deleted_at` for user-facing entities; hard-delete via background sweeper after 30 days.
- **Every tenant-scoped table carries `tenant_id`** + a **partial index on `(tenant_id, deleted_at IS NULL)`** for fast tenant queries; all reads enforced by repository-layer query interceptor.
- **JSON columns** (`TEXT CHECK(json_valid(...))`) for flexible blobs (skills array, raw scraped DOM, etc.).
- **Full-text search** via SQLite **FTS5** virtual tables for profile and JD search.
- **WAL mode** + `PRAGMA synchronous=NORMAL` + `PRAGMA foreign_keys=ON`.
- All money/time fields stored in UTC ISO-8601; all enum values stored as lowercase strings with a CHECK constraint.

### 5.2 ER Overview

```
tenants 1─┬─* users *─* roles *─* permissions
         │
         └─* profiles 1─* educations
                       1─* experiences
                       1─* skills
                       1─* languages
                       1─* projects
                       1─* certificates
                       1─* publications
                       1─* awards
                       1─* volunteer
                       1─* recommendations
                       1─* social_links
                       1─* attachments
                       1─* import_jobs

tenants 1─* site_configs 1─* site_credentials (encrypted cookies/tokens)
tenants 1─* llm_configs
tenants 1─* search_runs 1─* search_results 1─0..1 generated_cvs
                                            1─0..1 applications

applications 1─* application_events  (timeline)
applications 1─* application_artifacts (saved CVs, screenshots, form-fill logs)
```

### 5.3 Tables (DDL excerpts; full DDL in `/db/migrations/`)

```sql
-- Tenancy & Auth -------------------------------------------------------
CREATE TABLE tenants (
  id              TEXT PRIMARY KEY,                  -- uuid v7
  name            TEXT NOT NULL UNIQUE,
  slug            TEXT NOT NULL UNIQUE,
  status          TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active','suspended','archived')),
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  deleted_at      TEXT
);

CREATE TABLE users (
  id              TEXT PRIMARY KEY,
  tenant_id       TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  email           TEXT NOT NULL,
  username        TEXT NOT NULL,
  password_hash   TEXT NOT NULL,                     -- Argon2id
  display_name    TEXT,
  is_platform_admin INTEGER NOT NULL DEFAULT 0,      -- 1 only for super admins
  last_login_at   TEXT,
  mfa_enabled     INTEGER NOT NULL DEFAULT 0,
  mfa_secret_enc  BLOB,
  preferences_json TEXT CHECK (preferences_json IS NULL OR json_valid(preferences_json)),
                  -- { "theme":"system|light|dark", "default_profile_id":"...", "locale":"en-US" }
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  deleted_at      TEXT,
  UNIQUE (tenant_id, email),
  UNIQUE (tenant_id, username)
);

CREATE TABLE roles (
  id              TEXT PRIMARY KEY,
  tenant_id       TEXT REFERENCES tenants(id) ON DELETE CASCADE,  -- NULL = system role
  name            TEXT NOT NULL,
  description     TEXT,
  is_system       INTEGER NOT NULL DEFAULT 0,
  UNIQUE (tenant_id, name)
);

CREATE TABLE permissions (
  id              TEXT PRIMARY KEY,
  code            TEXT NOT NULL UNIQUE,              -- e.g. 'profile.read'
  description     TEXT
);

CREATE TABLE role_permissions (
  role_id         TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission_id   TEXT NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
  PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE user_roles (
  user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role_id         TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  PRIMARY KEY (user_id, role_id)
);

CREATE TABLE audit_log (
  id              TEXT PRIMARY KEY,
  tenant_id       TEXT,
  actor_user_id   TEXT,
  action          TEXT NOT NULL,                     -- e.g. 'profile.create'
  target_type     TEXT,
  target_id       TEXT,
  metadata_json   TEXT CHECK (metadata_json IS NULL OR json_valid(metadata_json)),
  ip_address      TEXT,
  user_agent      TEXT,
  created_at      TEXT NOT NULL
);

-- Profiles -------------------------------------------------------------
CREATE TABLE profiles (
  id              TEXT PRIMARY KEY,
  tenant_id       TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  owner_user_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  label           TEXT NOT NULL,                     -- e.g. "SWE profile"
  is_default      INTEGER NOT NULL DEFAULT 0,
  -- LinkedIn-grade headline block --
  first_name      TEXT, last_name TEXT, headline TEXT,
  pronouns        TEXT, current_position TEXT, location TEXT, country TEXT,
  email           TEXT, phone TEXT,
  summary         TEXT,                              -- LinkedIn "About"
  profile_photo_attachment_id TEXT,
  banner_attachment_id TEXT,
  linkedin_url    TEXT, github_url TEXT, website_url TEXT,
  open_to_work    INTEGER NOT NULL DEFAULT 0,
  raw_source_json TEXT CHECK (raw_source_json IS NULL OR json_valid(raw_source_json)),
  created_at      TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
);

CREATE TABLE experiences (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  company TEXT NOT NULL, title TEXT NOT NULL,
  employment_type TEXT, location TEXT, location_type TEXT,
  start_date TEXT, end_date TEXT, is_current INTEGER DEFAULT 0,
  description TEXT, skills_json TEXT,                -- ["python","aws"]
  display_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE educations (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  school TEXT NOT NULL, degree TEXT, field_of_study TEXT,
  start_date TEXT, end_date TEXT, grade TEXT,
  activities TEXT, description TEXT,
  display_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE skills (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  level TEXT CHECK (level IN ('beginner','intermediate','advanced','expert')),
  years_experience REAL,
  endorsements INTEGER DEFAULT 0,
  is_top_skill INTEGER NOT NULL DEFAULT 0,
  display_order INTEGER NOT NULL DEFAULT 0,
  UNIQUE (profile_id, name)
);

CREATE TABLE languages (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  proficiency TEXT CHECK (proficiency IN
    ('elementary','limited_working','professional_working','full_professional','native_or_bilingual'))
);

CREATE TABLE projects (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  name TEXT NOT NULL, url TEXT, start_date TEXT, end_date TEXT,
  description TEXT, associated_with TEXT, skills_json TEXT
);

CREATE TABLE certificates (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  name TEXT NOT NULL, issuing_organization TEXT NOT NULL,
  issue_date TEXT, expiration_date TEXT,
  credential_id TEXT, credential_url TEXT,
  badge_image_attachment_id TEXT,
  source TEXT CHECK (source IN ('manual','credly','pdf','image_ocr','linkedin')),
  credly_badge_id TEXT,
  skills_json TEXT,
  verification_status TEXT DEFAULT 'unverified'
    CHECK (verification_status IN ('unverified','verified','expired'))
);

CREATE TABLE publications (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  title TEXT NOT NULL, publisher TEXT, publication_date TEXT,
  url TEXT, description TEXT, authors_json TEXT
);

CREATE TABLE awards (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  title TEXT NOT NULL, issuer TEXT, issue_date TEXT, description TEXT
);

CREATE TABLE volunteer (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  organization TEXT NOT NULL, role TEXT, cause TEXT,
  start_date TEXT, end_date TEXT, description TEXT
);

CREATE TABLE recommendations (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  recommender_name TEXT NOT NULL, recommender_title TEXT,
  relationship TEXT, recommendation_text TEXT, received_date TEXT
);

CREATE TABLE social_links (
  id TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  platform TEXT NOT NULL, url TEXT NOT NULL
);

CREATE TABLE attachments (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  owner_user_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN
    ('avatar','banner','badge','cv_source','generated_cv','screenshot','other')),
  filename TEXT NOT NULL, mime_type TEXT, size_bytes INTEGER,
  storage_path TEXT NOT NULL,                         -- relative path on disk
  sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE import_jobs (                            -- profile imports
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
  target_profile_id TEXT,                             -- NULL until created
  source TEXT NOT NULL CHECK (source IN
    ('pdf','docx','image_ocr','linkedin_url','credly')),
  input_ref TEXT NOT NULL,                            -- attachment_id or URL
  status TEXT NOT NULL CHECK (status IN
    ('queued','running','succeeded','failed','partial')),
  progress INTEGER NOT NULL DEFAULT 0,                -- 0–100
  error_message TEXT,
  result_json TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- Site Configuration & Credentials -------------------------------------
CREATE TABLE site_configs (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  site_code TEXT NOT NULL,                            -- 'linkedin','glassdoor','foundit_sg','ibm_careers'
  display_name TEXT NOT NULL,
  base_url TEXT NOT NULL, search_url_template TEXT,
  is_enabled INTEGER NOT NULL DEFAULT 1,
  scraper_module TEXT NOT NULL,                       -- python dotted path
  config_json TEXT CHECK (config_json IS NULL OR json_valid(config_json)),
  rate_limit_per_min INTEGER DEFAULT 30,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE (tenant_id, site_code)
);

CREATE TABLE site_credentials (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  owner_user_id TEXT NOT NULL,
  site_config_id TEXT NOT NULL REFERENCES site_configs(id) ON DELETE CASCADE,
  username_enc BLOB, password_enc BLOB,               -- AES-256-GCM
  cookies_enc BLOB,                                   -- Playwright storage_state.json, encrypted
  last_login_at TEXT, last_validated_at TEXT,
  status TEXT NOT NULL CHECK (status IN
    ('connected','expired','failed','disconnected'))
);

-- LLM Configuration ----------------------------------------------------
CREATE TABLE llm_configs (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  provider TEXT NOT NULL CHECK (provider IN
    ('doubao','qwen','openai','anthropic','gemini','custom')),
  display_name TEXT NOT NULL,
  api_base_url TEXT,
  api_key_enc BLOB NOT NULL,
  model_name TEXT NOT NULL,
  temperature REAL DEFAULT 0.3, max_tokens INTEGER DEFAULT 4096,
  is_default INTEGER NOT NULL DEFAULT 0,
  extra_json TEXT CHECK (extra_json IS NULL OR json_valid(extra_json)),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- Matrix Job Search ----------------------------------------------------
CREATE TABLE search_runs (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
  profile_id TEXT NOT NULL REFERENCES profiles(id),
  query_json TEXT NOT NULL CHECK (json_valid(query_json)),
  -- {"keywords":"sre","location":"SG","experience":"senior","sites":["linkedin","ibm_careers"]}
  status TEXT NOT NULL CHECK (status IN
    ('queued','running','succeeded','partial','failed','cancelled')),
  total_found INTEGER DEFAULT 0,
  started_at TEXT, finished_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE search_results (
  id TEXT PRIMARY KEY,
  search_run_id TEXT NOT NULL REFERENCES search_runs(id) ON DELETE CASCADE,
  site_config_id TEXT NOT NULL REFERENCES site_configs(id),
  external_id TEXT,                                   -- site's job ID
  job_url TEXT NOT NULL, job_title TEXT NOT NULL,
  company TEXT, location TEXT, employment_type TEXT,
  posted_at TEXT, salary_text TEXT,
  brief_jd TEXT,                                      -- short desc shown in table
  full_jd TEXT,                                       -- raw scraped JD
  key_skills_json TEXT,                               -- LLM-extracted
  match_score REAL,                                   -- 0–100
  match_explain_json TEXT,                            -- per-dimension scoring
  is_hidden INTEGER NOT NULL DEFAULT 0,
  is_starred INTEGER NOT NULL DEFAULT 0,
  raw_html_attachment_id TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (search_run_id, site_config_id, external_id)
);

-- CV Generation --------------------------------------------------------
CREATE TABLE generated_cvs (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
  profile_id TEXT NOT NULL, search_result_id TEXT,    -- nullable for ad-hoc
  llm_config_id TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  cv_json TEXT NOT NULL CHECK (json_valid(cv_json)),
  cv_html TEXT,                                       -- rendered for preview
  cv_pdf_attachment_id TEXT,
  cv_docx_attachment_id TEXT,
  tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL,
  duration_ms INTEGER, created_at TEXT NOT NULL
);

-- Applications ---------------------------------------------------------
CREATE TABLE applications (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
  profile_id TEXT NOT NULL, search_result_id TEXT,    -- nullable for manual entries
  generated_cv_id TEXT,
  company TEXT NOT NULL, job_title TEXT NOT NULL,
  job_url TEXT, application_url TEXT,
  status TEXT NOT NULL CHECK (status IN
    ('draft','submitted','viewed','responded','interview','offer','rejected','withdrawn')),
  applied_at TEXT, source TEXT,                       -- 'auto_apply' | 'manual'
  notes TEXT, follow_up_at TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
);

CREATE TABLE application_events (
  id TEXT PRIMARY KEY,
  application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,                           -- 'status_changed','email_received',...
  payload_json TEXT, created_at TEXT NOT NULL
);

CREATE TABLE application_artifacts (
  id TEXT PRIMARY KEY,
  application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  attachment_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN
    ('generated_cv','screenshot','form_fill_log','rpa_video','confirmation_page'))
);

-- Full-Text Search Indexes --------------------------------------------
CREATE VIRTUAL TABLE profiles_fts USING fts5(
  profile_id UNINDEXED, headline, summary,
  skills, experiences, certificates,
  tokenize = 'porter unicode61'
);

CREATE VIRTUAL TABLE jobs_fts USING fts5(
  search_result_id UNINDEXED, job_title, company, full_jd,
  tokenize = 'porter unicode61'
);

-- Indexes --------------------------------------------------------------
CREATE INDEX idx_users_tenant         ON users(tenant_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_profiles_owner       ON profiles(tenant_id, owner_user_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_search_results_run   ON search_results(search_run_id, match_score DESC);
CREATE INDEX idx_applications_status  ON applications(tenant_id, owner_user_id, status) WHERE deleted_at IS NULL;
CREATE INDEX idx_audit_tenant_time    ON audit_log(tenant_id, created_at DESC);
```

### 5.4 Seed Data

On first boot:
- **Permissions**: `tenant.manage`, `user.manage`, `role.manage`, `profile.*`, `search.*`, `cv.*`, `application.*`, `settings.*`, `audit.read`.
- **System roles**: `platform_admin`, `tenant_admin`, `member`, `viewer`.
- **Default tenant**: `system`.
- **Default user**: `admin / admin123` (force change on first login).
- **Default `site_configs`**: LinkedIn Jobs, Glassdoor, foundit.sg, careers.ibm.com (templates with URLs and module references).
- **Default `llm_configs`**: one stub per provider (api keys blank, user must fill).

---

## 6. Functional Requirements

### F1. Multi-Tenancy & RBAC

- Tenant isolation enforced at the repository layer (every query receives the active `tenant_id` from JWT claims).
- **Platform admin** (`admin/admin123`, force-rotate on first login): manages tenants, system roles, system-level site config templates, system LLM defaults.
- **Tenant admin**: manages users, roles, role-permission assignments, site credentials, LLM configs, site configs within their tenant.
- **Member**: full access to own profiles/search/CV/applications.
- **Viewer**: read-only.
- Audit log records every mutating action.

### F2. Profile Management

**F2.1 CRUD**
- Create, read, update, delete (soft) profiles. A user can hold multiple profiles (e.g. "SWE", "PM").
- Mark one as default per user.
- Fields cover the LinkedIn factor list (see §5.3) **plus certificates**.

**F2.2 Import Sources**

| Source | Method | Library |
|---|---|---|
| PDF CV | Parse layout, extract sections | `pdfplumber` + heuristics + LLM section classifier |
| DOCX | Convert via `python-docx` / `mammoth` | + same LLM section classifier |
| Image (PNG/JPG/HEIC) | OCR | **Tesseract** (`pytesseract`) → LLM |
| **LinkedIn URL** | Headless browser; login required first | **Playwright** with persisted `storage_state.json` (encrypted) — scrape `linkedin.com/in/<slug>` DOM, parse to canonical profile JSON |
| Credly | Headless browser into `credly.com`, fetch user's badge wall | Playwright + Credly public JSON endpoints where available |

**F2.3 LinkedIn scraping flow**
1. User clicks **Connect LinkedIn** → opens an **embedded/Playwright headed browser** to `linkedin.com/login`.
2. User completes login (incl. 2FA/CAPTCHA) manually.
3. App captures `storage_state.json`, AES-GCM-encrypts, stores in `site_credentials`.
4. User pastes any `linkedin.com/in/<slug>` URL → backend RPA worker visits page using stored cookies, scrapes structured DOM via well-defined selectors (with LLM fallback for unknown sections).
5. Parsed JSON is shown in a **review-and-merge UI** before persisting to `profiles` and its child tables.
6. Compliance: app surfaces a clear notice that scraping must respect LinkedIn ToS; rate limit per site config; randomized think time.

**F2.4 Credly flow**
- Same authenticated-cookie pattern.
- Pulls badges into `certificates` rows with `source='credly'` and `credly_badge_id`.
- Badge image saved to `attachments` (kind=`badge`).
- Also supports PDF/image cert import → same parsing pipeline as F2.2.

**F2.5 Profile validation**
- Date sanity checks, dedup of skills, email/phone format, URL reachability ping.

### F3. Matrix Job Search

**F3.1 Pre-requisite gate**
- The Search page is **disabled until a profile is selected/active**. A modal appears: "Pick or create a profile to continue."

**F3.2 Site matrix (manageable in Settings)**
- Default sites seeded:

  | site_code | base_url | scraper_module |
  |---|---|---|
  | `linkedin` | `https://www.linkedin.com/jobs/` | `scrapers.linkedin_jobs` |
  | `glassdoor` | `https://www.glassdoor.com/Job/` | `scrapers.glassdoor` |
  | `foundit_sg` | `https://www.foundit.sg/` | `scrapers.foundit_sg` |
  | `ibm_careers` | `https://careers.ibm.com/` | `scrapers.ibm_careers` |

- Admin/tenant-admin can add/edit/disable sites. New sites only need: site code, URLs, scraper module, optional config JSON.

**F3.3 Search input**
- Keywords, location, experience level, employment type, salary range, posted-within, remote-only toggle, **site selection** (defaults to all enabled).

**F3.4 Search execution**
- Backend creates a `search_runs` row, fans out to a **Celery worker per selected site**.
- Each worker:
  1. Loads encrypted cookies for that site (or surfaces a "needs login" event if missing).
  2. Drives Playwright through the site's search UI (or API endpoints where available).
  3. Paginates until `max_results` reached or exhausted.
  4. For each listing: extracts `job_title`, `company`, `location`, `brief_jd`, `full_jd`, URL.
  5. Asks the LLM to extract `key_skills_json` and compute a **match_score** (0–100) against the selected profile.
  6. Writes `search_results` rows; emits WebSocket progress events.

**F3.5 Match scoring**
- Vectorized + LLM-judged hybrid. Default weights (configurable):
  - **Skills overlap** 40%
  - **Title/role similarity** 25%
  - **Experience seniority match** 15%
  - **Location/remote preference** 10%
  - **Education / certificate signal** 10%
- `match_explain_json` stores per-dimension subscores for transparency.

**F3.6 Results UI**
- Table with default columns: **Job Title · Company · Brief JD · Key Skills · Match %**.
- Default sort: `match_score DESC`. Sortable per column.
- Filters: site, company, location, score range, posted-within, starred-only.
- Bulk actions: hide, star, generate CV, apply.
- Each row has two primary action buttons: **Generate CV** and **One-Click Apply** (see F4 / F5).

### F4. One-Click CV Generation

**F4.1 Trigger**
- Per-row **Generate CV** button on a search result, or standalone "Generate from JD" with manual JD input.

**F4.2 Pipeline**
1. Compose context: profile JSON + `full_jd` + tenant's default `llm_configs` row.
2. **Prompt template (versioned)** instructs the LLM to:
   - Re-order/emphasise experiences and skills most relevant to the JD.
   - Use ATS-friendly language; mirror key JD terminology.
   - Produce a **structured JSON** (sections, bullets) **plus** an HTML rendering.
   - Honour true content only — never fabricate experience or certificates.
3. Persist to `generated_cvs` with token counts, cost, prompt version.

**F4.3 Review popup**
- Modal/drawer with the rendered HTML CV.
- Toolbar:
  - **Edit inline** (contenteditable on each section)
  - **Regenerate with notes** (free-text "make it more concise", etc.)
  - **Print** (`window.print()` with print-only CSS)
  - **Save As** dropdown: **PDF** (server-rendered via headless Chromium), **DOCX** (server-rendered via `python-docx` template), **HTML**, **Markdown**
  - **Save to Profile** (attaches as `application_artifacts` if Apply path follows)

**F4.4 LLM provider config (Settings → LLM card)**

Tenant admin manages multiple `llm_configs` and selects one as default. **Default model names seeded (May 2026):**

| Provider | Suggested defaults | Notes |
|---|---|---|
| **Doubao** (ByteDance, Volcano Engine) | `doubao-seed-2.0-pro`, `doubao-seed-2.0-lite`, `doubao-seed-2.0-mini`, `doubao-seed-2.0-code` | API base: `https://ark.cn-beijing.volces.com/api/v3` |
| **Qwen** (Alibaba Cloud / DashScope) | `qwen3.6-max-preview`, `qwen3.6-plus`, `qwen3.5-plus`, `qwen3-max` | API base: `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| **OpenAI** | `gpt-5.5`, `gpt-5.5-pro`, `gpt-5.5-chat-latest`, `gpt-5.4`, `gpt-5.4-mini` | API base: `https://api.openai.com/v1` |
| **Anthropic** | `claude-opus-4-7`, `claude-opus-4-6`, `claude-sonnet-4-6`, `claude-haiku-4-5` | API base: `https://api.anthropic.com/v1` |
| **Gemini** (Google AI) | `gemini-3.1-pro-preview`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite-preview`, `gemini-2.5-pro`, `gemini-2.5-flash` | API base: `https://generativelanguage.googleapis.com/v1beta` |

> Model lists are seeded but editable; users can paste any provider-supported model name. Model names should be re-verified against each provider's docs at deployment time as the LLM landscape changes weekly.

**F4.5 Provider abstraction**

```python
class LLMProvider(Protocol):
    name: str
    async def chat(self, messages: list[Message], **kw) -> LLMResponse: ...
    async def stream(self, messages: list[Message], **kw) -> AsyncIterator[LLMChunk]: ...
```
With concrete adapters: `DoubaoProvider`, `QwenProvider`, `OpenAIProvider`, `AnthropicProvider`, `GeminiProvider`, plus an `OpenAICompatibleProvider` for self-hosted endpoints.

### F5. One-Click Apply (Auto-Fill)

**F5.1 Trigger**
- Per-row **Apply** button on a search result, after (or co-triggering) a generated CV.

**F5.2 Pipeline**
1. RPA worker opens application URL in **Playwright headed/headless** with stored cookies for that site (logging in if needed).
2. **DOM understanding** pass: enumerate visible form controls (`input`, `textarea`, `select`, `[role=combobox]`, file uploads), labels, ARIA, and required flags. Build a candidate field map.
3. **Visual understanding fallback**: if DOM is opaque (custom canvas widgets, iframes, shadow DOM):
   - Take a full-page screenshot, run **Tesseract OCR** to extract label positions.
   - Send the labelled crop set + form context to the LLM with the profile JSON, ask for a `{field_locator → value}` mapping.
4. **Fill plan validation**: dry-run plan shown to user (or auto-confirmed based on setting) — they can edit before execution.
5. **Field filling**: Playwright fills inputs, uploads the saved CV (PDF preferred, DOCX fallback), handles multi-step wizards.
6. **CAPTCHA / 2FA**: if encountered, app **pauses and notifies the user via WebSocket**; user can complete it in the live headed browser window (or via a mobile push in a future version).
7. **Submission**: only after explicit user confirm (configurable to auto-submit per tenant).
8. **Evidence capture**: screenshots of every step + final confirmation page → `application_artifacts`.
9. **Persist**: insert `applications` row with `status='submitted'`, source=`auto_apply`.

**F5.3 Site adapter framework**
- Sites with known patterns (e.g. Workday, Greenhouse, Lever, IBM Kenexa, SuccessFactors) get specific adapters in `adapters/` for higher reliability.
- Generic adapter (DOM + visual + LLM) is the fallback.

### F6. Job Applications Management

CRUD over `applications`:
- **Create**: auto from F5, or manual entry (paste job link, fill metadata).
- **Read**: list + detail views; list has filters (status, company, date range, source, profile), Kanban view by status.
- **Update**: status transitions with timeline (auto-event into `application_events`), notes, follow-up reminder.
- **Delete**: soft-delete (`deleted_at`).
- **Detail view** shows artifacts (CV, screenshots, RPA log), JD snapshot, contact history.
- Reminders for follow-up dates (in-app + optional email).
- Export to CSV/JSON.

### F7. Settings

Single page with cards:
1. **Profile defaults** (default profile per user).
2. **Site matrix** (CRUD `site_configs`).
3. **Site credentials** (per site: connect/disconnect; status badge; last validated).
4. **LLM providers** (CRUD `llm_configs`; pick default; per-config test button).
5. **CV templates** (choose default template; manage custom ones).
6. **Auto-apply preferences** (confirm-before-submit toggle, CAPTCHA wait timeout, headed-mode toggle for debugging).
7. **Members & Roles** (RBAC mgmt) — tenant admin only.
8. **Tenants** — platform admin only.
9. **Audit log** viewer.

---

## 7. Non-Functional Requirements

| Aspect | Requirement |
|---|---|
| Performance | Profile CRUD < 200ms p95; search dispatch < 500ms; CV gen end-to-end < 30s with frontier model |
| Concurrency | ≥ 50 concurrent search runs across tenants |
| Reliability | RPA retries with exponential back-off; idempotent writes |
| Security | OWASP ASVS L2; secrets encrypted (AES-256-GCM); JWT with 15-min access + 7-day refresh; rate limiting; CSRF on cookie-auth endpoints |
| Privacy | All scraped data lives in tenant scope; export & delete per user; no cross-tenant analytics on PII |
| Observability | Structured JSON logs (`structlog`), Prometheus metrics, OpenTelemetry traces |
| Accessibility | WCAG 2.1 AA |
| Browser support | Latest 2 versions of Chrome/Edge/Firefox/Safari |
| i18n | All UI strings in `i18n/en-US.json`; ICU MessageFormat-ready |
| Backup | SQLite hot backup via `VACUUM INTO` daily; attachments folder included |

---

## 8. API Surface (REST, JSON)

All endpoints prefixed `/api/v1`. Auth via `Authorization: Bearer <jwt>`. WebSocket at `/ws` for job/run progress.

```
POST   /auth/login            { username, password }            → tokens
POST   /auth/refresh          { refresh_token }
POST   /auth/logout

GET    /me                    → current user + tenant + perms

# Tenants & Users (admin)
GET    /tenants
POST   /tenants
PATCH  /tenants/:id
GET    /users   POST /users   PATCH /users/:id   DELETE /users/:id
GET    /roles   POST /roles   PATCH /roles/:id
POST   /roles/:id/permissions
POST   /users/:id/roles

# Profiles
GET    /profiles
POST   /profiles
GET    /profiles/:id
PATCH  /profiles/:id
DELETE /profiles/:id
POST   /profiles/:id/duplicate

# Profile imports
POST   /profiles/import/file        (multipart: pdf/docx/image)
POST   /profiles/import/linkedin    { url }
POST   /profiles/import/credly
GET    /import-jobs/:id             (poll status)

# Sites
GET    /sites                 PATCH /sites/:id
POST   /sites/:id/connect     (returns Playwright session token)
POST   /sites/:id/disconnect

# LLM
GET    /llm-configs   POST /llm-configs   PATCH /llm-configs/:id
POST   /llm-configs/:id/test

# Matrix Job Search
POST   /search/runs           { profile_id, query }
GET    /search/runs/:id       (results + status)
GET    /search/runs/:id/results?sort=match_score&filter=...

# CV
POST   /cv/generate           { profile_id, search_result_id?, jd_text?, llm_config_id? }
GET    /cv/:id                (json + html)
GET    /cv/:id/pdf            (binary)
GET    /cv/:id/docx
POST   /cv/:id/regenerate

# Apply
POST   /apply                 { search_result_id, generated_cv_id, confirm: bool }
GET    /apply/:job_id         (live status; WebSocket preferred)

# Applications
GET    /applications  POST /applications
GET    /applications/:id
PATCH  /applications/:id
DELETE /applications/:id
GET    /applications/:id/artifacts

# Audit
GET    /audit-log
```

---

## 9. UI / UX Requirements

### 9.1 Pages
1. **Login** — username/password, "remember me", forgot-password.
2. **Dashboard** — KPIs: active profile, recent searches, application funnel, upcoming follow-ups.
3. **Profiles** — list + editor with tabbed sections (Basics, Experience, Education, Skills, Languages, Projects, Certificates, Publications, Awards, Volunteer, Recommendations, Social, Attachments). Import buttons in header.
4. **Search** — profile picker at top, query bar, site multi-select chips, result table with the F3.6 columns, virtualized rows, row drawer for full JD.
5. **CV Studio** — preview pane + edit pane + LLM controls.
6. **Applications** — list/Kanban toggle, detail page with timeline + artifacts.
7. **Settings** — cards as in §F7.
8. **Admin** — Tenants, Users, Roles, Audit (platform/tenant admin scope).

### 9.2 Design System — Glassdoor-Inspired (Light + Dark)

The visual language references **glassdoor.com** (Koto 2023 rebrand) — green as the primary action color, white/black/gray as the structural palette, generous whitespace, and a clean geometric sans-serif. Both **light** and **dark** modes are first-class; the toggle is in the top-bar and persists per-user in `users.preferences_json`.

#### 9.2.1 Typography

| Slot | Stack | Rationale |
|---|---|---|
| **Display & body** | `Inter, "Inter Variable", "Glassdoor Sans", "SF Pro Text", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` | Inter is the supporting font Glassdoor itself uses on web. We list `Glassdoor Sans` first as a courtesy in case a tenant has licensed it; everyone else falls through to Inter cleanly. |
| **Monospace** (code, IDs, raw JSON) | `"JetBrains Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace` | Clear digit shapes for IDs/timestamps. |
| **Numeric tabular** | Same as display but with `font-variant-numeric: tabular-nums` | For tables (salary, dates, match %). |

> ⚠️ **Glassdoor Sans is a proprietary custom typeface** (Giulia Boggio × Type01, based on Fabio XM). It is **not redistributable**, so we never ship it. Inter is the canonical primary; Geist may be used as an alternative geometric grotesque if a tenant prefers it.

**Self-hosted via `@fontsource/inter` and `@fontsource/jetbrains-mono`** — no Google Fonts CDN, for privacy.

**Type scale** (1.250 modular ratio, base 16px):

| Token | px / rem | Weight | Use |
|---|---|---|---|
| `text-xs` | 12 / 0.75 | 500 | Captions, metadata, table footers |
| `text-sm` | 14 / 0.875 | 500 | Secondary body, form helper |
| `text-base` | 16 / 1.0 | 400 | Default body |
| `text-md` | 18 / 1.125 | 500 | Card titles, table headers |
| `text-lg` | 20 / 1.25 | 600 | Section subheadings |
| `text-xl` | 24 / 1.5 | 600 | Page subtitles |
| `text-2xl` | 30 / 1.875 | 700 | Page titles |
| `text-3xl` | 36 / 2.25 | 700 | Hero / dashboard KPIs |
| `text-4xl` | 48 / 3.0 | 800 | Marketing-style accents |

- Line-height: 1.5 for body, 1.25 for headings.
- Letter-spacing: `-0.01em` for `text-2xl`+; `0` for body; `0.02em` uppercase eyebrows.
- Headings use a **subtle uppercase eyebrow** (e.g. `MATRIX SEARCH`) — a nod to the Glassdoor wordmark's uppercase treatment.

#### 9.2.2 Color tokens

All colors are exposed as CSS variables on `:root` (light) and `[data-theme="dark"]` (dark). Tailwind reads them via `theme.extend.colors`.

**Brand greens (shared across themes, slightly tuned per mode for contrast)**

| Token | Light | Dark | Notes |
|---|---|---|---|
| `--gd-green-primary` | `#00A86B` | `#1FCC85` | Glassdoor True Green; brightened on dark for AA contrast |
| `--gd-green-hover` | `#008F5B` | `#2FE093` | Hover/pressed state |
| `--gd-green-pressed` | `#00754A` | `#16B574` | Active state |
| `--gd-green-soft` | `#E7F8F0` | `#0F2A1F` | Tinted surface (badges, success cards) |
| `--gd-green-soft-fg` | `#00754A` | `#7AE6B5` | Text on soft surface |
| `--gd-green-field` | `#0CAA41` | `#22D165` | Field Green (secondary brand green) |

**Neutrals — Light Mode**

```css
:root {
  /* Surfaces */
  --bg:               #FFFFFF;        /* app background */
  --bg-subtle:        #F7F8FA;        /* page bg behind cards */
  --surface:          #FFFFFF;        /* card */
  --surface-raised:   #FFFFFF;        /* modals; +shadow */
  --surface-sunken:   #F2F4F7;        /* table stripes, input bg */
  --border:           #E5E7EB;        /* default 1px borders */
  --border-strong:    #D1D5DB;        /* dividers, focused borders */
  --overlay:          rgba(14,17,22,.48);  /* modal scrim */

  /* Text */
  --text-primary:     #0E1116;        /* near-black, Glassdoor's #1A1F26-ish */
  --text-secondary:   #4B5563;        /* gray-600 */
  --text-muted:       #6B7280;        /* gray-500 */
  --text-inverse:     #FFFFFF;
  --text-link:        #0066CC;
  --text-on-accent:   #FFFFFF;        /* text on green button */

  /* Brand & semantic */
  --accent:           #00A86B;
  --accent-hover:     #008F5B;
  --accent-pressed:   #00754A;
  --accent-soft:      #E7F8F0;
  --accent-soft-fg:   #00754A;

  --success:          #00A86B;
  --success-soft:     #E7F8F0;
  --warning:          #B45309;        /* amber-700 for AA on white */
  --warning-soft:     #FEF3C7;
  --danger:           #B91C1C;        /* red-700 for AA */
  --danger-soft:      #FEE2E2;
  --info:             #1D4ED8;
  --info-soft:        #DBEAFE;

  /* Data viz match-score bands */
  --score-excellent:  #00A86B;        /* 85–100 */
  --score-good:       #65BF8A;        /* 70–84 */
  --score-fair:       #F59E0B;        /* 50–69 */
  --score-poor:       #B91C1C;        /* < 50 */

  /* Effects */
  --shadow-xs:        0 1px 1px rgba(14,17,22,.04);
  --shadow-sm:        0 1px 2px rgba(14,17,22,.06), 0 1px 3px rgba(14,17,22,.04);
  --shadow-md:        0 4px 8px rgba(14,17,22,.06), 0 2px 4px rgba(14,17,22,.04);
  --shadow-lg:        0 12px 24px rgba(14,17,22,.08), 0 4px 8px rgba(14,17,22,.04);
  --shadow-ring:      0 0 0 3px rgba(0,168,107,.25);   /* focus ring */

  /* Radii */
  --radius-xs: 4px;  --radius-sm: 6px;  --radius-md: 10px;
  --radius-lg: 14px; --radius-xl: 20px; --radius-pill: 9999px;
}
```

**Neutrals — Dark Mode**

```css
[data-theme="dark"] {
  /* Surfaces — warm-neutral near-blacks, not pure #000 */
  --bg:               #0B0F12;
  --bg-subtle:        #0E1318;
  --surface:          #11161B;
  --surface-raised:   #181F26;        /* modals, popovers */
  --surface-sunken:   #0B1014;        /* inputs, table stripes */
  --border:           #232A33;
  --border-strong:    #2F3742;
  --overlay:          rgba(0,0,0,.68);

  /* Text */
  --text-primary:     #F5F7F9;
  --text-secondary:   #C7CDD5;
  --text-muted:       #8B939D;
  --text-inverse:     #0E1116;
  --text-link:        #7AB8FF;
  --text-on-accent:   #08130D;        /* dark text on bright green */

  /* Brand & semantic — brightened for AA on dark */
  --accent:           #1FCC85;
  --accent-hover:     #2FE093;
  --accent-pressed:   #16B574;
  --accent-soft:      #0F2A1F;        /* deep green tint */
  --accent-soft-fg:   #7AE6B5;

  --success:          #1FCC85;
  --success-soft:     #0F2A1F;
  --warning:          #FBBF24;
  --warning-soft:     #2A1F08;
  --danger:           #F87171;
  --danger-soft:      #2A1212;
  --info:             #60A5FA;
  --info-soft:        #0F1E33;

  --score-excellent:  #1FCC85;
  --score-good:       #65D9A0;
  --score-fair:       #FBBF24;
  --score-poor:       #F87171;

  --shadow-xs:        0 1px 1px rgba(0,0,0,.5);
  --shadow-sm:        0 1px 2px rgba(0,0,0,.5),  0 1px 3px rgba(0,0,0,.4);
  --shadow-md:        0 4px 8px rgba(0,0,0,.55), 0 2px 4px rgba(0,0,0,.4);
  --shadow-lg:        0 12px 24px rgba(0,0,0,.6), 0 4px 8px rgba(0,0,0,.45);
  --shadow-ring:      0 0 0 3px rgba(31,204,133,.35);
}
```

#### 9.2.3 Accessibility checks

All token pairs targeted to meet **WCAG 2.1 AA**:
- Body text on background — light: ≥ 12:1; dark: ≥ 13:1.
- Secondary text on background — both modes ≥ 7:1.
- Accent button (white text on `--accent`) — light 4.7:1; dark uses near-black text on bright green for 9:1.
- Focus ring uses `--shadow-ring` (3px, 25%–35% alpha green) — visible on both themes, never relies on color alone.
- Status uses **icon + color + label**, never color alone (color-blind safe).

#### 9.2.4 Spacing & layout

4-pt base grid: `space-{0,0.5,1,1.5,2,3,4,5,6,8,10,12,16,20,24}` → `0, 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96` px.

- Container max-width: 1280 px; gutter 24 px.
- Card padding: 24 px desktop, 16 px mobile.
- Table row height: 56 px (compact 44 px option).
- Section vertical rhythm: 48 px between major blocks.

#### 9.2.5 Motion

| Token | Value | Use |
|---|---|---|
| `--ease-standard` | `cubic-bezier(0.2, 0, 0, 1)` | Most UI transitions |
| `--ease-emphasized` | `cubic-bezier(0.3, 0, 0.2, 1.2)` | Modal/drawer in |
| `--dur-fast` | `120ms` | Hover, focus |
| `--dur-base` | `200ms` | Buttons, tabs |
| `--dur-slow` | `360ms` | Modals, drawers, page transitions |

Respect `prefers-reduced-motion: reduce` — disable non-essential transitions.

#### 9.2.6 Components — visual rules

| Component | Light | Dark |
|---|---|---|
| **Primary button** | `bg-[--accent] text-white`, hover `--accent-hover`, focus ring | `bg-[--accent] text-[--text-on-accent]`, near-black label for legibility |
| **Secondary button** | `bg-white border-[--border-strong] text-[--text-primary]` | `bg-[--surface-raised] border-[--border-strong] text-[--text-primary]` |
| **Ghost button** | text-only, hover `bg-[--bg-subtle]` | text-only, hover `bg-[--surface-raised]` |
| **Input** | `bg-white border-[--border]`, focus border `--accent` + ring | `bg-[--surface-sunken] border-[--border]`, focus border `--accent` + ring |
| **Card** | `bg-[--surface] border-[--border] shadow-sm radius-lg` | same tokens, shadow auto-swaps |
| **Table** | header `bg-[--bg-subtle]`, row hover `bg-[--bg-subtle]`, stripes optional | header `bg-[--surface-raised]`, hover `bg-[--surface-raised]` |
| **Match-% pill** | bg = `--score-*` at 15% alpha, text = same color at full | bg = `--score-*` at 25% alpha, text = lighter shade |
| **Top bar / sidebar** | `bg-white border-r-[--border]` | `bg-[--surface] border-r-[--border]` |
| **Tooltip** | `bg-[--text-primary] text-white` | `bg-[--surface-raised] text-[--text-primary] border-[--border]` |

Logo / wordmark on dark: never invert the green — keep brand green; only the text portion flips to light.

#### 9.2.7 Theme switching

- **Default**: `light` (matches Glassdoor.com's default).
- **Per-user override**: `system`, `light`, `dark` stored in `users.preferences_json.theme`.
- **System mode** respects `prefers-color-scheme` via `<html data-theme>` updated on media-query change.
- **No-flash boot**: a tiny inline script in `index.html` sets `data-theme` before React hydrates, reading from `localStorage` and `prefers-color-scheme`.
- **Charts**: Recharts/visx pick palettes from CSS vars (no hardcoded hex in charts).

#### 9.2.8 Tailwind integration (excerpt)

```ts
// tailwind.config.ts
export default {
  darkMode: ['class', '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)', surface: 'var(--surface)',
        'surface-raised': 'var(--surface-raised)',
        'surface-sunken': 'var(--surface-sunken)',
        border: 'var(--border)', 'border-strong': 'var(--border-strong)',
        fg: { DEFAULT: 'var(--text-primary)',
              muted: 'var(--text-muted)',
              secondary: 'var(--text-secondary)',
              inverse: 'var(--text-inverse)' },
        accent: { DEFAULT: 'var(--accent)',
                  hover: 'var(--accent-hover)',
                  pressed: 'var(--accent-pressed)',
                  soft: 'var(--accent-soft)',
                  'soft-fg': 'var(--accent-soft-fg)',
                  fg: 'var(--text-on-accent)' },
        success: 'var(--success)', warning: 'var(--warning)',
        danger:  'var(--danger)',  info:    'var(--info)',
      },
      fontFamily: {
        sans: ['Inter Variable', 'Inter', 'Glassdoor Sans', 'SF Pro Text',
               '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto',
               'Helvetica', 'Arial', 'sans-serif'],
        mono: ['JetBrains Mono', 'SF Mono', 'Menlo', 'Consolas', 'monospace'],
      },
      borderRadius: {
        xs: 'var(--radius-xs)', sm: 'var(--radius-sm)', md: 'var(--radius-md)',
        lg: 'var(--radius-lg)', xl: 'var(--radius-xl)', pill: 'var(--radius-pill)',
      },
      boxShadow: {
        xs: 'var(--shadow-xs)', sm: 'var(--shadow-sm)',
        md: 'var(--shadow-md)', lg: 'var(--shadow-lg)',
        ring: 'var(--shadow-ring)',
      },
      transitionTimingFunction: {
        standard: 'cubic-bezier(0.2, 0, 0, 1)',
        emphasized: 'cubic-bezier(0.3, 0, 0.2, 1.2)',
      },
    },
  },
};
```

#### 9.2.9 Print stylesheet for generated CVs

Generated CVs use a separate `print.css` that ignores theme tokens:
- Always white background, black text, no shadows.
- Brand green reserved for the candidate's name and section dividers.
- Page size `A4`; margins 18 mm.
- Fonts embedded into PDF (Inter Regular/Medium/SemiBold/Bold subset).

### 9.3 Critical micro-interactions
- Search progress: per-site progress chips with running counters.
- CV regeneration: streaming token output in preview.
- One-click Apply: live RPA video stream (optional), step-by-step checklist, paused state on CAPTCHA.

---

## 10. LLM Prompt & Provider Layer

### 10.1 Provider config example (LLM card → modal)

```json
{
  "provider": "anthropic",
  "display_name": "Claude Opus 4.7",
  "api_base_url": "https://api.anthropic.com/v1",
  "model_name": "claude-opus-4-7",
  "temperature": 0.2,
  "max_tokens": 8192,
  "extra": { "anthropic_version": "2023-06-01" }
}
```

### 10.2 Prompt versions
Stored in `prompts/` as `cv_generate_v1.md`, `match_score_v1.md`, `form_understand_v1.md`. Each generated artifact records its `prompt_version`.

### 10.3 Safety
- Strict system prompt forbids fabricating facts.
- Output schema validated with Pydantic; failures trigger one retry with stricter instructions.

---

## 11. RPA / Scraping Layer

- **Playwright Python** with persistent contexts per `site_credentials` row.
- All cookie state encrypted at rest (AES-256-GCM); decrypted into RAM only for the duration of the run.
- **Anti-bot etiquette**: respect `robots.txt` where applicable, randomize delays 800–2500 ms, rotate user-agents within reason, honour site `rate_limit_per_min`.
- **OCR**: Tesseract local install; preprocessing pipeline (deskew → binarize → upscale) via OpenCV; languages: `eng` + `chi_sim` by default.
- **DOM heuristics**: prefer ARIA / `name` / `for=` / `placeholder` → label → nearest text node — in that order.

---

## 12. Security

- **Password storage**: Argon2id (m=64 MiB, t=3, p=1).
- **Secrets at rest**: AES-256-GCM with a 32-byte tenant-scoped Data Encryption Key, master KEK loaded from env or OS keystore.
- **JWT**: HS256 with rotating signing key; access 15 min, refresh 7 days; revocation list in DB.
- **CSP**: strict, no inline scripts; nonce-based.
- **Input validation**: Pydantic v2 models; HTML sanitization with `bleach` on user-rendered fields.
- **3rd-party credentials**: explicit "Connect" UX so users understand cookies are stored; one-click disconnect wipes the row.
- **Tenant isolation**: enforced in middleware and ORM layer; cross-tenant ID guesses return 404.
- **Audit**: every privileged action.
- **Admin first-login**: forced password rotation off `admin/admin123`.

---

## 13. Project Structure

```
open_jobs_predator/
├── README.md
├── PRD.md                       (this file)
├── docker-compose.yml
├── .env.example
├── pyproject.toml
├── alembic.ini
│
├── apps/
│   ├── api/                     FastAPI app
│   │   ├── main.py
│   │   ├── routers/             auth, users, profiles, sites, llm, search, cv, apply, applications, settings, admin
│   │   ├── deps.py              (auth, tenant scoping)
│   │   ├── middleware/
│   │   └── ws/                  websocket handlers
│   │
│   ├── worker/                  Celery workers
│   │   ├── celery_app.py
│   │   ├── tasks/               profile_import.py, search.py, cv_generate.py, apply.py
│   │   └── playwright_pool.py
│   │
│   └── web/                     React + Vite
│       ├── index.html
│       ├── src/
│       │   ├── pages/           login, dashboard, profiles, search, cv, applications, settings, admin
│       │   ├── components/      ui/, profile/, search-table/, cv-studio/, apply-runner/
│       │   ├── hooks/
│       │   ├── api/             generated client from OpenAPI
│       │   ├── stores/          zustand
│       │   ├── i18n/
│       │   └── styles/
│       └── tailwind.config.ts
│
├── packages/
│   ├── domain/                  pure-Python domain models (Pydantic)
│   ├── db/
│   │   ├── models.py            SQLAlchemy 2.x
│   │   ├── repositories/
│   │   └── migrations/          Alembic versions
│   ├── llm/
│   │   ├── base.py              Provider Protocol
│   │   ├── providers/           doubao.py, qwen.py, openai.py, anthropic.py, gemini.py
│   │   └── prompts/             cv_generate_v1.md, match_score_v1.md, form_understand_v1.md
│   ├── scrapers/
│   │   ├── base.py
│   │   ├── linkedin_profile.py
│   │   ├── linkedin_jobs.py
│   │   ├── glassdoor.py
│   │   ├── foundit_sg.py
│   │   ├── ibm_careers.py
│   │   └── credly.py
│   ├── adapters/                application-form adapters
│   │   ├── workday.py
│   │   ├── greenhouse.py
│   │   ├── lever.py
│   │   ├── ibm_kenexa.py
│   │   └── generic_dom_visual.py
│   ├── ocr/
│   │   ├── tesseract.py
│   │   └── preprocess.py
│   ├── parsers/                 profile import parsers
│   │   ├── pdf_parser.py
│   │   ├── docx_parser.py
│   │   └── image_parser.py
│   ├── rendering/               CV rendering
│   │   ├── templates/           default.html, modern.html, classic.html
│   │   ├── html_to_pdf.py       (Playwright headless print)
│   │   └── docx_renderer.py
│   ├── security/
│   │   ├── crypto.py            AES-GCM, KEK/DEK
│   │   ├── jwt.py
│   │   └── audit.py
│   └── common/                  logging, config, errors
│
├── data/
│   ├── sqlite/                  app.db, app.db-wal, app.db-shm
│   └── attachments/             {tenant_id}/{yyyy}/{mm}/...
│
├── scripts/
│   ├── bootstrap_admin.py       seeds admin/admin123
│   ├── seed_sites.py
│   ├── seed_llm_configs.py
│   └── dev_reset.py
│
└── tests/
    ├── unit/
    ├── integration/
    └── e2e/                     Playwright tests
```

---

## 14. Milestones

| Milestone | Scope | Duration |
|---|---|---|
| **M0 Foundation** | Repo scaffolding, CI, Docker, auth, RBAC, admin seed, SQLite schema + Alembic | 1.5 wk |
| **M1 Profiles** | CRUD + PDF/DOCX/Image import + LinkedIn URL import + Credly | 2.5 wk |
| **M2 Sites & RPA** | Site config CRUD, credential storage, Playwright pool, scrapers for 4 default sites | 2 wk |
| **M3 Matrix Search** | Search runs, results UI, filtering/sort, match scoring | 1.5 wk |
| **M4 CV Studio** | LLM gateway with 5 providers, generation, review popup, print/save-as PDF/DOCX | 1.5 wk |
| **M5 One-Click Apply** | DOM/visual form understanding, fill plan, 3 site adapters (Workday/Greenhouse/IBM) + generic fallback | 2 wk |
| **M6 Applications** | Tracking CRUD + Kanban + timeline + reminders + export | 1 wk |
| **M7 Hardening** | Audit, observability, perf, accessibility, docs | 1 wk |
| **M8 Launch** | End-to-end QA, security review, deployment runbook | 1 wk |

Total: **~14 weeks** of one focused full-stack engineer (compressible with parallel resources).

---

## 15. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| LinkedIn/Glassdoor anti-bot detection | High | High | Respect rate limits, prefer authenticated cookie sessions, randomize timings, fall back to manual confirm; surface ToS to user |
| LLM model name churn | Medium | Low | Provider abstraction + admin-editable model name field; do not hard-code |
| Site DOM changes break scrapers | High | Medium | Adapter pattern + LLM/DOM fallback; integration test suite that runs nightly |
| OCR accuracy on noisy badge images | Medium | Medium | Preprocessing pipeline + manual review step before persist |
| Credential leak | Low | Critical | Encrypted at rest with tenant-scoped DEK; never log secrets; secrets-in-memory wiping |
| SQLite write contention | Medium | Medium | WAL mode, single writer thread per process, queue-style writes for hot tables; plan Postgres migration if scale demands |

---

## 16. Acceptance Criteria (v1 done = all green)

- [ ] Admin can log in with `admin/admin123`, is forced to rotate password, can create a tenant and a member user.
- [ ] Member can import a profile from PDF, DOCX, image, LinkedIn URL, and Credly.
- [ ] Member sees the search page only after selecting a profile.
- [ ] A search across all 4 default sites returns results sorted by match % with the columns `Job Title · Brief JD · Key Skills · Match %`.
- [ ] "Generate CV" on a result opens a review popup with print + save-as PDF/DOCX.
- [ ] "One-Click Apply" successfully fills and submits a Greenhouse-based test job (e.g. demo Greenhouse career page) with a generated CV.
- [ ] All applications appear in the Applications module with full timeline + artifacts.
- [ ] LLM card in Settings supports Doubao, Qwen, OpenAI, Anthropic, Gemini with the seeded model names; test button returns a valid completion.
- [ ] Cross-tenant queries return 404; audit log records every privileged action.
- [ ] All endpoints documented at `/docs` (OpenAPI).

---

## 17. Open Questions

1. Should auto-apply be allowed to submit without human confirmation by default? (PRD assumes **confirm-first**.)
2. Are we comfortable storing LinkedIn cookies long-term, given ToS implications, or should we re-prompt for login every N days?
3. Should v1 ship with built-in email follow-up automation, or only reminders?
4. Do we want a public marketplace of community-contributed site adapters and CV templates in v2?

---

## 18. Glossary

- **RPA** — Robotic Process Automation; here, Playwright-driven browser automation.
- **Matrix search** — Parallel search across a configurable set of job sites with consolidated results.
- **Match %** — Hybrid (vector + LLM) score 0–100 estimating fit between profile and a JD.
- **Tenant** — A logical customer/organization boundary; all data partitioned by `tenant_id`.

---


---

## 19. Visual Reference (Glassdoor-Inspired Theme)

This section preserves the design intent that was reviewed visually during PRD discussion so Claude Code can recreate the look without re-running a renderer.

### 19.1 Matrix Search page — what the hero screen should look like

A single-column app shell with:

- **Top bar (height 56 px)** — left: a 24 px rounded-square "CV" mark filled with `--accent`, followed by the wordmark `OPENJOBSPREDATOR` in uppercase, weight 700, letter-spacing 0.06em. Right side: a theme pill (`SUN` icon + word `LIGHT`, or `MOON` icon + `DARK`) tinted with `--accent-soft` + `--accent-soft-fg`, then a profile label (`Profile: SRE Senior`), then a 26 px circular avatar tinted in `--accent-soft`.
- **Eyebrow** in `--text-muted`, uppercase, 11 px, letter-spacing 0.1em: `MATRIX SEARCH`.
- **Page title** in `--text-primary`, 22 px, weight 700, letter-spacing -0.01em: `Senior SRE — Singapore`.
- **Subtitle** in `--text-secondary`, 12 px: `Showing 42 of 128 matches across LinkedIn, Glassdoor, foundit.sg, careers.ibm.com`.
- **Re-run search** primary button: filled `--accent`, text `--text-on-accent`, icon `refresh`, radius 8 px.
- **KPI row** — 4 equal cards, each: `--surface` bg, 1 px `--border`, radius 10 px, padding 10×12. Label (10 px, uppercase, `--text-muted`) + value (20 px, weight 700, tabular-nums). One card uses `--accent` for the value to draw attention.
- **Filter chip row** — pill buttons; the active chip uses `--accent-soft` + `--accent-soft-fg`; inactive chips use `--surface` + `--border`. A right-aligned `Match %` chip indicates current sort.
- **Results table card** — `--surface` bg, 1 px `--border`, radius 12 px, shadow `--shadow-sm`.
  - **Header row**: `--bg-subtle` bg, 10 px uppercase column labels in `--text-muted`.
  - **Data rows**: 13 px body text; job title in weight 600 `--text-primary`; secondary meta in 11 px `--text-muted` (company · location · source-site).
  - **Skill chips** (small pills) in `--surface-sunken` (light) / `--surface-raised` (dark) with `--text-secondary` text.
  - **Match-% pill**: weight 700, 12 px, tabular nums, padding 5×11, fully rounded. Color band by score:
    - 92% → `--score-excellent` (green) — light bg `rgba(0,168,107,0.16)` + text `#00754A`; dark bg `rgba(31,204,133,0.22)` + text `#7AE6B5`.
    - 78% → `--score-good` — light bg `rgba(101,191,138,0.22)` + text `#1E6B3D`; dark bg `rgba(101,217,160,0.20)` + text `#B5F2D0`.
    - 64% → `--score-fair` (amber) — light bg `rgba(245,158,11,0.18)` + text `#92400E`; dark bg `rgba(251,191,36,0.20)` + text `#FCD34D`.
  - **Per-row `Generate CV` button** in the rightmost column, primary style.

### 19.2 Light vs dark — the only visible differences

1. Backgrounds swap from `#FFFFFF`/`#F7F8FA` to `#11161B`/`#0E1318`.
2. Brand green brightens from `#00A86B` → `#1FCC85`.
3. On primary buttons, text flips from white to near-black `#08130D` for legibility on bright green.
4. Shadows intensify (light: ~6% black; dark: ~50% black) so cards still feel raised on dark.
5. Skill chips use `--surface-raised` (one shade lighter than card) on dark mode, vs `--surface-sunken` on light.

Everything else — fonts, spacing, radii, motion — is identical across themes; only the token *values* swap. No special-case components.

---

## 20. Implementation Bootstrap — Ready-to-Paste Code

This section gives Claude Code a concrete starting point. Files are listed by path under the project root `D:\workspace\open_jobs_predator\`. Sections marked **(full)** are complete and paste-ready; sections marked **(skeleton)** show the pattern — Claude Code should expand them.

### 20.1 Quick start commands

```powershell
# Windows PowerShell — from D:\workspace\open_jobs_predator
docker compose up -d redis
python -m venv .venv && .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
playwright install chromium
alembic upgrade head
python scripts/bootstrap_admin.py
python scripts/seed_sites.py
python scripts/seed_llm_configs.py

# In another terminal
uvicorn apps.api.main:app --reload --port 8000

# In another terminal
cd apps/web && npm install && npm run dev

# All-in-one once stable
docker compose up --build
```

### 20.2 `pyproject.toml` (full)

```toml
[project]
name = "openJobsPredator"
version = "1.0.0"
description = "Multi-tenant SaaS for AI-tailored CVs and one-click job applications"
requires-python = ">=3.11"
license = { text = "Proprietary" }

dependencies = [
  # Web framework
  "fastapi>=0.115",
  "uvicorn[standard]>=0.30",
  "python-multipart>=0.0.9",
  "websockets>=12.0",
  # Data
  "sqlalchemy[asyncio]>=2.0",
  "aiosqlite>=0.20",
  "alembic>=1.13",
  "pydantic>=2.8",
  "pydantic-settings>=2.4",
  # Auth & crypto
  "argon2-cffi>=23.1",
  "cryptography>=43.0",
  "python-jose[cryptography]>=3.3",
  "passlib>=1.7",
  # Background work
  "celery>=5.4",
  "redis>=5.0",
  # RPA / scraping / OCR
  "playwright>=1.46",
  "pytesseract>=0.3.13",
  "opencv-python-headless>=4.10",
  "pillow>=10.4",
  "beautifulsoup4>=4.12",
  "lxml>=5.3",
  # Document parsing
  "pdfplumber>=0.11",
  "pypdf>=4.3",
  "python-docx>=1.1",
  "mammoth>=1.8",
  # LLM clients
  "openai>=1.40",
  "anthropic>=0.34",
  "google-generativeai>=0.7",
  "httpx>=0.27",
  # Rendering
  "jinja2>=3.1",
  "weasyprint>=62.3",          # alt PDF path
  # Logging / observability
  "structlog>=24.4",
  "opentelemetry-api>=1.27",
  "opentelemetry-sdk>=1.27",
  "opentelemetry-instrumentation-fastapi>=0.48b0",
  "prometheus-client>=0.20",
  # Utilities
  "python-ulid>=2.7",
  "tenacity>=9.0",
  "orjson>=3.10",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.3",
  "pytest-asyncio>=0.24",
  "pytest-cov>=5.0",
  "httpx>=0.27",
  "ruff>=0.6",
  "mypy>=1.11",
  "types-pyyaml",
  "faker>=28.0",
]

[tool.ruff]
line-length = 100
target-version = "py311"
[tool.ruff.lint]
select = ["E","F","W","I","UP","B","SIM","RUF"]

[tool.mypy]
python_version = "3.11"
strict = true

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

### 20.3 `apps/web/package.json` (full)

```json
{
  "name": "openJobsPredator-web",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "lint": "eslint . --max-warnings 0",
    "format": "prettier --write ."
  },
  "dependencies": {
    "@fontsource/inter": "^5.1.0",
    "@fontsource/jetbrains-mono": "^5.1.0",
    "@radix-ui/react-avatar": "^1.1.0",
    "@radix-ui/react-dialog": "^1.1.1",
    "@radix-ui/react-dropdown-menu": "^2.1.1",
    "@radix-ui/react-popover": "^1.1.1",
    "@radix-ui/react-select": "^2.1.1",
    "@radix-ui/react-switch": "^1.1.0",
    "@radix-ui/react-tabs": "^1.1.0",
    "@radix-ui/react-toast": "^1.2.1",
    "@radix-ui/react-tooltip": "^1.1.2",
    "@tanstack/react-query": "^5.55.4",
    "@tanstack/react-table": "^8.20.5",
    "axios": "^1.7.7",
    "class-variance-authority": "^0.7.0",
    "clsx": "^2.1.1",
    "lucide-react": "^0.439.0",
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "react-hook-form": "^7.53.0",
    "react-router-dom": "^6.26.1",
    "recharts": "^2.12.7",
    "tailwind-merge": "^2.5.2",
    "zod": "^3.23.8",
    "zustand": "^4.5.5"
  },
  "devDependencies": {
    "@types/node": "^22.5.4",
    "@types/react": "^18.3.5",
    "@types/react-dom": "^18.3.0",
    "@vitejs/plugin-react-swc": "^3.7.0",
    "autoprefixer": "^10.4.20",
    "eslint": "^9.10.0",
    "postcss": "^8.4.45",
    "prettier": "^3.3.3",
    "tailwindcss": "^3.4.10",
    "typescript": "^5.5.4",
    "vite": "^5.4.4"
  }
}
```

### 20.4 `docker-compose.yml` (full)

```yaml
services:
  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
    volumes: [redis-data:/data]
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      retries: 3

  api:
    build:
      context: .
      dockerfile: apps/api/Dockerfile
    env_file: .env
    environment:
      - DATABASE_URL=sqlite+aiosqlite:///./data/sqlite/app.db
      - REDIS_URL=redis://redis:6379/0
    volumes:
      - ./data:/app/data
      - ./apps:/app/apps
      - ./packages:/app/packages
    ports: ["8000:8000"]
    depends_on:
      redis: { condition: service_healthy }
    command: uvicorn apps.api.main:app --host 0.0.0.0 --port 8000 --reload

  worker:
    build:
      context: .
      dockerfile: apps/worker/Dockerfile
    env_file: .env
    environment:
      - DATABASE_URL=sqlite+aiosqlite:///./data/sqlite/app.db
      - REDIS_URL=redis://redis:6379/0
      - PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
    volumes:
      - ./data:/app/data
      - ./apps:/app/apps
      - ./packages:/app/packages
    depends_on:
      redis: { condition: service_healthy }
    # Note: worker image must include `playwright install --with-deps chromium`
    command: celery -A apps.worker.celery_app worker -l info -Q default,scrape,cv,apply

  web:
    build:
      context: ./apps/web
      dockerfile: Dockerfile
    environment:
      - VITE_API_BASE_URL=http://localhost:8000
    ports: ["5173:5173"]
    volumes:
      - ./apps/web:/app
      - /app/node_modules
    command: npm run dev -- --host 0.0.0.0

volumes:
  redis-data:
```

### 20.5 `.env.example` (full)

```bash
# === Core ===
APP_ENV=development
APP_NAME=openJobsPredator
APP_BASE_URL=http://localhost:8000
WEB_BASE_URL=http://localhost:5173

# === Database ===
DATABASE_URL=sqlite+aiosqlite:///./data/sqlite/app.db

# === Redis / Celery ===
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1

# === Auth ===
JWT_SECRET_KEY=change-me-to-a-long-random-string
JWT_ACCESS_TTL_SECONDS=900           # 15 min
JWT_REFRESH_TTL_SECONDS=604800       # 7 days

# === Encryption at rest ===
# 32-byte base64 master key for AES-GCM (encrypts per-tenant DEKs)
MASTER_KEK_BASE64=

# === Storage ===
ATTACHMENT_DIR=./data/attachments
SQLITE_DIR=./data/sqlite

# === Admin bootstrap ===
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=admin123
BOOTSTRAP_ADMIN_EMAIL=admin@example.local
BOOTSTRAP_FORCE_PASSWORD_RESET=true

# === LLM provider keys (filled by tenant admins via UI; these are dev fallbacks) ===
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GEMINI_API_KEY=
DOUBAO_API_KEY=
QWEN_API_KEY=

# === RPA ===
PLAYWRIGHT_HEADLESS=true
RPA_USER_AGENT="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
RPA_THINK_MS_MIN=800
RPA_THINK_MS_MAX=2500

# === OCR ===
TESSERACT_CMD=tesseract                # ensure on PATH; on Windows, point to tesseract.exe
TESSERACT_LANGS=eng+chi_sim

# === Logging ===
LOG_LEVEL=INFO
LOG_FORMAT=json
```

### 20.6 `apps/web/index.html` (full) — no-flash theme boot

```html
<!doctype html>
<html lang="en" data-theme="light">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>openJobsPredator</title>
    <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
    <script>
      // No-flash theme boot — must run before React paints.
      (function () {
        try {
          var stored = localStorage.getItem('cvg.theme'); // 'light' | 'dark' | 'system'
          var mode = stored || 'system';
          var theme =
            mode === 'system'
              ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
              : mode;
          document.documentElement.setAttribute('data-theme', theme);
        } catch (e) {
          document.documentElement.setAttribute('data-theme', 'light');
        }
      })();
    </script>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

### 20.7 `apps/web/tailwind.config.ts` (full)

```ts
import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: ['class', '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        'bg-subtle': 'var(--bg-subtle)',
        surface: 'var(--surface)',
        'surface-raised': 'var(--surface-raised)',
        'surface-sunken': 'var(--surface-sunken)',
        border: 'var(--border)',
        'border-strong': 'var(--border-strong)',
        fg: {
          DEFAULT: 'var(--text-primary)',
          muted: 'var(--text-muted)',
          secondary: 'var(--text-secondary)',
          inverse: 'var(--text-inverse)',
        },
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          pressed: 'var(--accent-pressed)',
          soft: 'var(--accent-soft)',
          'soft-fg': 'var(--accent-soft-fg)',
          fg: 'var(--text-on-accent)',
        },
        success: 'var(--success)',
        warning: 'var(--warning)',
        danger: 'var(--danger)',
        info: 'var(--info)',
        score: {
          excellent: 'var(--score-excellent)',
          good: 'var(--score-good)',
          fair: 'var(--score-fair)',
          poor: 'var(--score-poor)',
        },
      },
      fontFamily: {
        sans: [
          'Inter Variable',
          'Inter',
          'Glassdoor Sans',
          'SF Pro Text',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'Helvetica',
          'Arial',
          'sans-serif',
        ],
        mono: ['JetBrains Mono', 'SF Mono', 'Menlo', 'Consolas', 'monospace'],
      },
      borderRadius: {
        xs: 'var(--radius-xs)',
        sm: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
        pill: 'var(--radius-pill)',
      },
      boxShadow: {
        xs: 'var(--shadow-xs)',
        sm: 'var(--shadow-sm)',
        md: 'var(--shadow-md)',
        lg: 'var(--shadow-lg)',
        ring: 'var(--shadow-ring)',
      },
      transitionTimingFunction: {
        standard: 'cubic-bezier(0.2, 0, 0, 1)',
        emphasized: 'cubic-bezier(0.3, 0, 0.2, 1.2)',
      },
      transitionDuration: {
        fast: '120ms',
        base: '200ms',
        slow: '360ms',
      },
    },
  },
  plugins: [],
} satisfies Config;
```

### 20.8 `apps/web/src/styles/globals.css` (full)

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

/* Self-hosted fonts */
@import '@fontsource/inter/400.css';
@import '@fontsource/inter/500.css';
@import '@fontsource/inter/600.css';
@import '@fontsource/inter/700.css';
@import '@fontsource/inter/800.css';
@import '@fontsource/jetbrains-mono/400.css';
@import '@fontsource/jetbrains-mono/500.css';

/* === Light theme tokens === */
:root {
  --bg: #ffffff;
  --bg-subtle: #f7f8fa;
  --surface: #ffffff;
  --surface-raised: #ffffff;
  --surface-sunken: #f2f4f7;
  --border: #e5e7eb;
  --border-strong: #d1d5db;
  --overlay: rgba(14, 17, 22, 0.48);

  --text-primary: #0e1116;
  --text-secondary: #4b5563;
  --text-muted: #6b7280;
  --text-inverse: #ffffff;
  --text-link: #0066cc;
  --text-on-accent: #ffffff;

  --accent: #00a86b;
  --accent-hover: #008f5b;
  --accent-pressed: #00754a;
  --accent-soft: #e7f8f0;
  --accent-soft-fg: #00754a;

  --success: #00a86b;
  --success-soft: #e7f8f0;
  --warning: #b45309;
  --warning-soft: #fef3c7;
  --danger: #b91c1c;
  --danger-soft: #fee2e2;
  --info: #1d4ed8;
  --info-soft: #dbeafe;

  --score-excellent: #00a86b;
  --score-good: #65bf8a;
  --score-fair: #f59e0b;
  --score-poor: #b91c1c;

  --shadow-xs: 0 1px 1px rgba(14, 17, 22, 0.04);
  --shadow-sm: 0 1px 2px rgba(14, 17, 22, 0.06), 0 1px 3px rgba(14, 17, 22, 0.04);
  --shadow-md: 0 4px 8px rgba(14, 17, 22, 0.06), 0 2px 4px rgba(14, 17, 22, 0.04);
  --shadow-lg: 0 12px 24px rgba(14, 17, 22, 0.08), 0 4px 8px rgba(14, 17, 22, 0.04);
  --shadow-ring: 0 0 0 3px rgba(0, 168, 107, 0.25);

  --radius-xs: 4px;
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  --radius-xl: 20px;
  --radius-pill: 9999px;
}

/* === Dark theme tokens === */
[data-theme='dark'] {
  --bg: #0b0f12;
  --bg-subtle: #0e1318;
  --surface: #11161b;
  --surface-raised: #181f26;
  --surface-sunken: #0b1014;
  --border: #232a33;
  --border-strong: #2f3742;
  --overlay: rgba(0, 0, 0, 0.68);

  --text-primary: #f5f7f9;
  --text-secondary: #c7cdd5;
  --text-muted: #8b939d;
  --text-inverse: #0e1116;
  --text-link: #7ab8ff;
  --text-on-accent: #08130d;

  --accent: #1fcc85;
  --accent-hover: #2fe093;
  --accent-pressed: #16b574;
  --accent-soft: #0f2a1f;
  --accent-soft-fg: #7ae6b5;

  --success: #1fcc85;
  --success-soft: #0f2a1f;
  --warning: #fbbf24;
  --warning-soft: #2a1f08;
  --danger: #f87171;
  --danger-soft: #2a1212;
  --info: #60a5fa;
  --info-soft: #0f1e33;

  --score-excellent: #1fcc85;
  --score-good: #65d9a0;
  --score-fair: #fbbf24;
  --score-poor: #f87171;

  --shadow-xs: 0 1px 1px rgba(0, 0, 0, 0.5);
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.5), 0 1px 3px rgba(0, 0, 0, 0.4);
  --shadow-md: 0 4px 8px rgba(0, 0, 0, 0.55), 0 2px 4px rgba(0, 0, 0, 0.4);
  --shadow-lg: 0 12px 24px rgba(0, 0, 0, 0.6), 0 4px 8px rgba(0, 0, 0, 0.45);
  --shadow-ring: 0 0 0 3px rgba(31, 204, 133, 0.35);
}

/* === Base === */
html,
body,
#root {
  height: 100%;
}
body {
  margin: 0;
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-family: 'Inter Variable', 'Inter', 'Glassdoor Sans', 'SF Pro Text', -apple-system,
    BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
  font-size: 16px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}
*,
*::before,
*::after {
  border-color: var(--border);
}

/* === Focus ring === */
:where(button, a, input, select, textarea, [tabindex]):focus-visible {
  outline: none;
  box-shadow: var(--shadow-ring);
  border-radius: var(--radius-sm);
}

/* === Numeric tables === */
.tabular {
  font-variant-numeric: tabular-nums;
}

/* === Eyebrow === */
.eyebrow {
  font-size: 11px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--text-muted);
  font-weight: 500;
}

/* === Reduced motion === */
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    transition: none !important;
    animation: none !important;
  }
}
```

### 20.9 `apps/web/src/lib/theme.ts` (full) — runtime theme switcher

```ts
export type ThemeMode = 'light' | 'dark' | 'system';
const STORAGE_KEY = 'cvg.theme';

export function getStoredMode(): ThemeMode {
  return (localStorage.getItem(STORAGE_KEY) as ThemeMode) || 'system';
}

export function resolveTheme(mode: ThemeMode): 'light' | 'dark' {
  if (mode === 'system') {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  return mode;
}

export function applyTheme(mode: ThemeMode): void {
  document.documentElement.setAttribute('data-theme', resolveTheme(mode));
  localStorage.setItem(STORAGE_KEY, mode);
}

export function watchSystemTheme(onChange: (t: 'light' | 'dark') => void): () => void {
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const handler = (e: MediaQueryListEvent) => onChange(e.matches ? 'dark' : 'light');
  mq.addEventListener('change', handler);
  return () => mq.removeEventListener('change', handler);
}

/** React hook — use in app root */
import { useEffect, useState } from 'react';
export function useTheme() {
  const [mode, setMode] = useState<ThemeMode>(() => getStoredMode());
  useEffect(() => {
    applyTheme(mode);
    if (mode !== 'system') return;
    return watchSystemTheme(() => applyTheme('system'));
  }, [mode]);
  return { mode, setMode } as const;
}
```

### 20.10 `packages/common/config.py` (full) — settings via pydantic-settings

```python
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "openJobsPredator"
    app_base_url: str = "http://localhost:8000"
    web_base_url: str = "http://localhost:5173"

    database_url: str = "sqlite+aiosqlite:///./data/sqlite/app.db"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    jwt_secret_key: str = "change-me"
    jwt_access_ttl_seconds: int = 900
    jwt_refresh_ttl_seconds: int = 604_800

    master_kek_base64: str = ""

    attachment_dir: str = "./data/attachments"
    sqlite_dir: str = "./data/sqlite"

    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = "admin123"
    bootstrap_admin_email: str = "admin@example.local"
    bootstrap_force_password_reset: bool = True

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    doubao_api_key: str = ""
    qwen_api_key: str = ""

    playwright_headless: bool = True
    rpa_user_agent: str = "Mozilla/5.0"
    rpa_think_ms_min: int = 800
    rpa_think_ms_max: int = 2500

    tesseract_cmd: str = "tesseract"
    tesseract_langs: str = "eng+chi_sim"

    log_level: str = "INFO"
    log_format: str = "json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

### 20.11 `packages/db/session.py` (full) — async SQLAlchemy + pragmas

```python
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import event
from packages.common.config import get_settings


def _set_sqlite_pragmas(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


settings = get_settings()
engine = create_async_engine(settings.database_url, echo=False, future=True)
event.listen(engine.sync_engine, "connect", _set_sqlite_pragmas)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
```

### 20.12 `packages/security/crypto.py` (full) — AES-GCM with KEK/DEK

```python
import os
import base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from packages.common.config import get_settings


def _load_kek() -> bytes:
    raw = get_settings().master_kek_base64
    if not raw:
        raise RuntimeError("MASTER_KEK_BASE64 not set")
    kek = base64.b64decode(raw)
    if len(kek) != 32:
        raise RuntimeError("MASTER_KEK_BASE64 must decode to 32 bytes")
    return kek


def generate_dek() -> bytes:
    """Per-tenant data encryption key."""
    return AESGCM.generate_key(bit_length=256)


def seal(plaintext: bytes, key: bytes, aad: bytes | None = None) -> bytes:
    """Returns nonce(12) || ciphertext || tag(16)."""
    aes = AESGCM(key)
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, plaintext, aad)
    return nonce + ct


def open_(blob: bytes, key: bytes, aad: bytes | None = None) -> bytes:
    aes = AESGCM(key)
    nonce, ct = blob[:12], blob[12:]
    return aes.decrypt(nonce, ct, aad)


def seal_with_kek(plaintext: bytes) -> bytes:
    return seal(plaintext, _load_kek())


def open_with_kek(blob: bytes) -> bytes:
    return open_(blob, _load_kek())
```

### 20.13 `packages/security/passwords.py` (full)

```python
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_ph = PasswordHasher(memory_cost=64 * 1024, time_cost=3, parallelism=1)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def needs_rehash(password_hash: str) -> bool:
    return _ph.check_needs_rehash(password_hash)
```

### 20.14 `packages/llm/base.py` (full) — provider Protocol + dataclasses

```python
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol, Literal


Role = Literal["system", "user", "assistant", "tool"]


@dataclass
class Message:
    role: Role
    content: str
    name: str | None = None


@dataclass
class LLMResponse:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMChunk:
    delta: str
    done: bool = False


class LLMProvider(Protocol):
    name: str

    async def chat(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> LLMResponse: ...

    async def stream(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> AsyncIterator[LLMChunk]: ...


# Default model catalogue (May 2026). UI exposes these as suggestions but allows free input.
PROVIDER_MODEL_DEFAULTS: dict[str, list[str]] = {
    "doubao": [
        "doubao-seed-2.0-pro",
        "doubao-seed-2.0-lite",
        "doubao-seed-2.0-mini",
        "doubao-seed-2.0-code",
    ],
    "qwen": [
        "qwen3.6-max-preview",
        "qwen3.6-plus",
        "qwen3.5-plus",
        "qwen3-max",
    ],
    "openai": [
        "gpt-5.5",
        "gpt-5.5-pro",
        "gpt-5.5-chat-latest",
        "gpt-5.4",
        "gpt-5.4-mini",
    ],
    "anthropic": [
        "claude-opus-4-7",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "claude-haiku-4-5",
    ],
    "gemini": [
        "gemini-3.1-pro-preview",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite-preview",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
    ],
}

PROVIDER_DEFAULT_BASE_URLS: dict[str, str] = {
    "doubao": "https://ark.cn-beijing.volces.com/api/v3",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}
```

### 20.15 `packages/llm/providers/openai_provider.py` (skeleton — paste-ready reference)

```python
from openai import AsyncOpenAI
from packages.llm.base import LLMProvider, Message, LLMResponse, LLMChunk
from typing import AsyncIterator, Any


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str | None = None):
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def chat(
        self, messages, *, model, temperature=0.3, max_tokens=4096, **kw
    ) -> LLMResponse:
        resp = await self._client.chat.completions.create(
            model=model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        c = resp.choices[0].message.content or ""
        u = resp.usage
        return LLMResponse(
            text=c,
            tokens_in=u.prompt_tokens if u else 0,
            tokens_out=u.completion_tokens if u else 0,
            raw=resp.model_dump(),
        )

    async def stream(
        self, messages, *, model, temperature=0.3, max_tokens=4096, **kw
    ) -> AsyncIterator[LLMChunk]:
        s = await self._client.chat.completions.create(
            model=model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in s:
            delta = chunk.choices[0].delta.content or ""
            yield LLMChunk(delta=delta, done=False)
        yield LLMChunk(delta="", done=True)
```

> **Claude Code task**: replicate this pattern for `anthropic_provider.py` (using `anthropic.AsyncAnthropic`), `gemini_provider.py` (using `google.generativeai`), `doubao_provider.py` and `qwen_provider.py` (both OpenAI-compatible — reuse the OpenAI SDK but with their base URLs).

### 20.16 `packages/scrapers/base.py` (full) — scraper Protocol & shared playwright pool

```python
from __future__ import annotations
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Protocol
from playwright.async_api import async_playwright, BrowserContext


@dataclass
class JobListing:
    external_id: str | None
    url: str
    title: str
    company: str
    location: str | None
    posted_at: str | None
    salary_text: str | None
    brief_jd: str
    full_jd: str
    employment_type: str | None = None
    raw_html: str | None = None


@dataclass
class SearchInput:
    keywords: str
    location: str | None = None
    experience: str | None = None
    posted_within_days: int | None = None
    remote_only: bool = False
    max_results: int = 30


class JobScraper(Protocol):
    site_code: str

    async def search(
        self, ctx: BrowserContext, input_: SearchInput
    ) -> AsyncIterator[JobListing]: ...


@asynccontextmanager
async def open_browser_context(storage_state: dict | None = None, headless: bool = True):
    """Yields a Playwright BrowserContext loaded with stored cookies."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=headless)
        try:
            ctx = await browser.new_context(
                storage_state=storage_state or None,
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/127.0.0.0 Safari/537.36",
                viewport={"width": 1366, "height": 900},
            )
            yield ctx
            await ctx.close()
        finally:
            await browser.close()
```

### 20.17 `packages/scrapers/linkedin_jobs.py` (skeleton)

```python
from packages.scrapers.base import JobScraper, JobListing, SearchInput
from playwright.async_api import BrowserContext
import urllib.parse
import asyncio
import random


class LinkedInJobsScraper:
    site_code = "linkedin"
    SEARCH = "https://www.linkedin.com/jobs/search/?keywords={k}&location={l}"

    async def search(self, ctx: BrowserContext, input_: SearchInput):
        url = self.SEARCH.format(
            k=urllib.parse.quote(input_.keywords),
            l=urllib.parse.quote(input_.location or ""),
        )
        page = await ctx.new_page()
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(1.0, 2.5))

        # Selector strategy: prefer stable testid > role+name > class
        cards = page.locator("ul.jobs-search__results-list li, div.job-card-container")
        n = min(await cards.count(), input_.max_results)
        for i in range(n):
            card = cards.nth(i)
            title = await card.locator("h3, [data-test-job-title]").inner_text()
            company = await card.locator("h4, [data-test-job-company]").inner_text()
            href = await card.locator("a").first.get_attribute("href")
            brief = (await card.inner_text())[:280]
            # Open detail page in same context for full JD
            detail_url = href if href and href.startswith("http") else f"https://www.linkedin.com{href}"
            detail = await ctx.new_page()
            await detail.goto(detail_url, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(0.8, 2.5))
            full_jd = await detail.locator("div.show-more-less-html__markup, div.description__text").inner_text()
            await detail.close()
            yield JobListing(
                external_id=None,
                url=detail_url,
                title=title.strip(),
                company=company.strip(),
                location=None,
                posted_at=None,
                salary_text=None,
                brief_jd=brief.strip(),
                full_jd=full_jd.strip(),
            )
        await page.close()
```

> Replicate the pattern for `glassdoor.py`, `foundit_sg.py`, `ibm_careers.py`. Each scraper is responsible for: pagination, JD extraction, polite delays, and graceful degradation when selectors change.

### 20.18 `packages/adapters/base.py` (full) — application-form adapter Protocol

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol
from playwright.async_api import Page


@dataclass
class FieldFillPlan:
    locator: str        # Playwright selector
    value: str
    field_type: str     # 'text' | 'email' | 'select' | 'file' | 'checkbox' | 'radio' | 'textarea'
    label: str | None = None
    confidence: float = 1.0  # 0–1, used to surface "needs review" in UI


@dataclass
class AdapterResult:
    success: bool
    submitted: bool
    confirmation_url: str | None = None
    screenshots: list[str] = None  # filepaths
    error: str | None = None


class FormAdapter(Protocol):
    name: str

    async def matches(self, page: Page) -> bool:
        """Quick heuristic: return True if this adapter recognizes the page."""
        ...

    async def plan(self, page: Page, profile_json: dict, cv_path: str) -> list[FieldFillPlan]:
        """Inspect DOM / call LLM and return a fill plan."""
        ...

    async def execute(
        self, page: Page, plan: list[FieldFillPlan], *, confirm_before_submit: bool = True
    ) -> AdapterResult: ...
```

### 20.19 `packages/adapters/generic_dom_visual.py` (skeleton — the fallback)

```python
from packages.adapters.base import FormAdapter, FieldFillPlan, AdapterResult
from playwright.async_api import Page


class GenericDomVisualAdapter:
    """Catch-all adapter. Walks visible form controls, asks LLM to map them to profile fields,
    and falls back to OCR-on-screenshot for opaque widgets (canvas, custom shadow DOM)."""
    name = "generic"

    async def matches(self, page: Page) -> bool:
        return True  # always last in resolver chain

    async def plan(self, page: Page, profile_json: dict, cv_path: str) -> list[FieldFillPlan]:
        # 1. enumerate <input>, <textarea>, <select> with their labels (for=, aria-labelledby, nearest text)
        # 2. if labels are missing/opaque, screenshot + Tesseract for label positions
        # 3. call LLM with {field_descriptors, profile_json} → {locator: value} mapping
        # See packages/ocr/preprocess.py and packages/llm/prompts/form_understand_v1.md
        raise NotImplementedError

    async def execute(self, page, plan, *, confirm_before_submit=True) -> AdapterResult:
        # iterate plan, fill, screenshot each step, handle file uploads, handle CAPTCHA pauses,
        # surface a review modal via WebSocket if confirm_before_submit is True.
        raise NotImplementedError
```

### 20.20 `scripts/bootstrap_admin.py` (full)

```python
"""Idempotent: creates the 'system' tenant, default permissions, system roles,
and the admin/admin123 user (forced to rotate on first login)."""
import asyncio
import os
import base64
import json
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import select, text
from packages.db.session import SessionLocal, engine
from packages.security.passwords import hash_password
from packages.common.config import get_settings


PERMISSIONS = [
    ("tenant.manage", "Manage tenants"),
    ("user.manage", "Manage users"),
    ("role.manage", "Manage roles"),
    ("profile.read", "Read profiles"),
    ("profile.write", "Create/update profiles"),
    ("profile.delete", "Delete profiles"),
    ("profile.import", "Import profile from external source"),
    ("search.run", "Run job searches"),
    ("search.read", "Read job search results"),
    ("cv.generate", "Generate CVs"),
    ("cv.read", "Read CVs"),
    ("application.write", "Create/update applications"),
    ("application.apply", "Trigger one-click apply"),
    ("application.read", "Read applications"),
    ("settings.read", "Read settings"),
    ("settings.write", "Update settings"),
    ("audit.read", "Read audit log"),
]

ROLES = {
    "platform_admin": [p[0] for p in PERMISSIONS],
    "tenant_admin": [p[0] for p in PERMISSIONS if not p[0].startswith("tenant.")],
    "member": [
        "profile.read", "profile.write", "profile.delete", "profile.import",
        "search.run", "search.read", "cv.generate", "cv.read",
        "application.write", "application.apply", "application.read",
        "settings.read",
    ],
    "viewer": [
        "profile.read", "search.read", "cv.read", "application.read", "settings.read",
    ],
}


def now() -> str:
    return datetime.now(UTC).isoformat()


def uid() -> str:
    return str(ULID())


async def main():
    s = get_settings()
    if not s.master_kek_base64:
        # Auto-generate for dev; print so the user can put it in .env
        kek = base64.b64encode(os.urandom(32)).decode()
        print(f"[bootstrap] Generated MASTER_KEK_BASE64={kek} — save to .env!")

    async with engine.begin() as conn:
        # Create tables via Alembic instead; this script only seeds.
        pass

    async with SessionLocal() as db:
        # Tenants
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        row = r.first()
        if row:
            tenant_id = row[0]
        else:
            tenant_id = uid()
            await db.execute(text(
                "INSERT INTO tenants(id,name,slug,status,created_at,updated_at) "
                "VALUES(:id,'System','system','active',:t,:t)"
            ), {"id": tenant_id, "t": now()})

        # Permissions
        for code, desc in PERMISSIONS:
            await db.execute(text(
                "INSERT OR IGNORE INTO permissions(id,code,description) VALUES(:id,:c,:d)"
            ), {"id": uid(), "c": code, "d": desc})

        # System roles (tenant_id NULL = system)
        for role_name, perm_codes in ROLES.items():
            r = await db.execute(text(
                "SELECT id FROM roles WHERE tenant_id IS NULL AND name=:n"
            ), {"n": role_name})
            row = r.first()
            if row:
                role_id = row[0]
            else:
                role_id = uid()
                await db.execute(text(
                    "INSERT INTO roles(id,tenant_id,name,is_system,description) "
                    "VALUES(:id,NULL,:n,1,:d)"
                ), {"id": role_id, "n": role_name, "d": f"System role: {role_name}"})
            for pc in perm_codes:
                await db.execute(text(
                    "INSERT OR IGNORE INTO role_permissions(role_id,permission_id) "
                    "SELECT :r, id FROM permissions WHERE code=:c"
                ), {"r": role_id, "c": pc})

        # Admin user
        r = await db.execute(text(
            "SELECT id FROM users WHERE tenant_id=:t AND username=:u"
        ), {"t": tenant_id, "u": s.bootstrap_admin_username})
        if not r.first():
            user_id = uid()
            await db.execute(text("""
                INSERT INTO users(id, tenant_id, email, username, password_hash,
                                  display_name, is_platform_admin,
                                  preferences_json, created_at, updated_at)
                VALUES (:id, :t, :e, :u, :p, 'Administrator', 1,
                        :pref, :now, :now)
            """), {
                "id": user_id, "t": tenant_id,
                "e": s.bootstrap_admin_email, "u": s.bootstrap_admin_username,
                "p": hash_password(s.bootstrap_admin_password),
                "pref": json.dumps({
                    "theme": "system",
                    "must_change_password": s.bootstrap_force_password_reset,
                    "locale": "en-US",
                }),
                "now": now(),
            })
            # Grant platform_admin role
            await db.execute(text("""
                INSERT INTO user_roles(user_id, role_id)
                SELECT :u, id FROM roles WHERE tenant_id IS NULL AND name='platform_admin'
            """), {"u": user_id})
            print(f"[bootstrap] Admin user created: {s.bootstrap_admin_username} / "
                  f"{s.bootstrap_admin_password} (rotate on first login)")
        else:
            print("[bootstrap] Admin user already exists; skipping.")

        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
```

### 20.21 `scripts/seed_sites.py` (full)

```python
"""Seed default site_configs for the system tenant. Tenants can clone or override later."""
import asyncio
import json
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import text
from packages.db.session import SessionLocal


DEFAULTS = [
    {
        "site_code": "linkedin",
        "display_name": "LinkedIn Jobs",
        "base_url": "https://www.linkedin.com/jobs/",
        "search_url_template": "https://www.linkedin.com/jobs/search/?keywords={keywords}&location={location}",
        "scraper_module": "packages.scrapers.linkedin_jobs:LinkedInJobsScraper",
        "config_json": {"requires_login": True, "rate_limit_per_min": 20},
    },
    {
        "site_code": "glassdoor",
        "display_name": "Glassdoor",
        "base_url": "https://www.glassdoor.com/Job/",
        "search_url_template": "https://www.glassdoor.com/Job/jobs.htm?sc.keyword={keywords}&locKeyword={location}",
        "scraper_module": "packages.scrapers.glassdoor:GlassdoorScraper",
        "config_json": {"requires_login": True, "rate_limit_per_min": 20},
    },
    {
        "site_code": "foundit_sg",
        "display_name": "foundit.sg",
        "base_url": "https://www.foundit.sg/",
        "search_url_template": "https://www.foundit.sg/search/{keywords}-jobs-in-{location}",
        "scraper_module": "packages.scrapers.foundit_sg:FounditSGScraper",
        "config_json": {"requires_login": False, "rate_limit_per_min": 30},
    },
    {
        "site_code": "ibm_careers",
        "display_name": "IBM Careers",
        "base_url": "https://careers.ibm.com/",
        "search_url_template": "https://careers.ibm.com/search-jobs?keywords={keywords}&location={location}",
        "scraper_module": "packages.scrapers.ibm_careers:IBMCareersScraper",
        "config_json": {"requires_login": False, "rate_limit_per_min": 30},
    },
]


async def main():
    async with SessionLocal() as db:
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        tenant_id = r.scalar_one()
        now = datetime.now(UTC).isoformat()
        for s in DEFAULTS:
            await db.execute(text("""
                INSERT OR IGNORE INTO site_configs
                  (id, tenant_id, site_code, display_name, base_url,
                   search_url_template, is_enabled, scraper_module,
                   config_json, rate_limit_per_min, created_at, updated_at)
                VALUES
                  (:id, :t, :sc, :dn, :b, :st, 1, :sm, :cfg, :rl, :n, :n)
            """), {
                "id": str(ULID()), "t": tenant_id,
                "sc": s["site_code"], "dn": s["display_name"], "b": s["base_url"],
                "st": s["search_url_template"], "sm": s["scraper_module"],
                "cfg": json.dumps(s["config_json"]),
                "rl": s["config_json"]["rate_limit_per_min"],
                "n": now,
            })
        await db.commit()
        print(f"[seed] Inserted {len(DEFAULTS)} default site_configs.")


if __name__ == "__main__":
    asyncio.run(main())
```

### 20.22 `scripts/seed_llm_configs.py` (full)

```python
"""Seed default LLM provider rows with API keys blank — tenant admins must fill them in UI."""
import asyncio
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import text
from packages.db.session import SessionLocal
from packages.llm.base import PROVIDER_MODEL_DEFAULTS, PROVIDER_DEFAULT_BASE_URLS


async def main():
    async with SessionLocal() as db:
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        tenant_id = r.scalar_one()
        now = datetime.now(UTC).isoformat()
        first = True
        for provider, models in PROVIDER_MODEL_DEFAULTS.items():
            await db.execute(text("""
                INSERT OR IGNORE INTO llm_configs
                  (id, tenant_id, provider, display_name, api_base_url,
                   api_key_enc, model_name, temperature, max_tokens,
                   is_default, extra_json, created_at, updated_at)
                VALUES
                  (:id, :t, :p, :dn, :b, :k, :m, 0.3, 4096, :d, NULL, :n, :n)
            """), {
                "id": str(ULID()), "t": tenant_id, "p": provider,
                "dn": f"{provider.title()} — {models[0]}",
                "b": PROVIDER_DEFAULT_BASE_URLS[provider],
                "k": b"",                 # blank; UI must update
                "m": models[0],
                "d": 1 if first else 0,
                "n": now,
            })
            first = False
        await db.commit()
        print("[seed] LLM configs seeded (API keys blank — fill via Settings UI).")


if __name__ == "__main__":
    asyncio.run(main())
```

### 20.23 `packages/rendering/templates/default.html` (full) — CV template (Jinja2)

```html
{# Generated CV — A4. Loaded by html_to_pdf via Playwright print path. #}
<!doctype html>
<html lang="{{ profile.locale or 'en' }}">
<head>
<meta charset="utf-8" />
<title>{{ profile.first_name }} {{ profile.last_name }} — CV</title>
<link rel="stylesheet" href="print.css" />
</head>
<body class="cv">
  <header class="cv-header">
    <h1 class="cv-name">{{ profile.first_name }} {{ profile.last_name }}</h1>
    <p class="cv-headline">{{ profile.headline }}</p>
    <p class="cv-contact">
      {% if profile.location %}{{ profile.location }} · {% endif %}
      {% if profile.email %}{{ profile.email }} · {% endif %}
      {% if profile.phone %}{{ profile.phone }} · {% endif %}
      {% if profile.linkedin_url %}<a href="{{ profile.linkedin_url }}">LinkedIn</a>{% endif %}
      {% if profile.github_url %} · <a href="{{ profile.github_url }}">GitHub</a>{% endif %}
    </p>
  </header>

  {% if profile.summary %}
  <section class="cv-section">
    <h2>Summary</h2>
    <p>{{ profile.summary }}</p>
  </section>
  {% endif %}

  {% if experiences %}
  <section class="cv-section">
    <h2>Experience</h2>
    {% for x in experiences %}
    <article class="cv-item">
      <header>
        <strong>{{ x.title }}</strong> · {{ x.company }}
        <span class="cv-dates">{{ x.start_date }} — {{ x.end_date or 'Present' }}</span>
        {% if x.location %}<span class="cv-loc">{{ x.location }}</span>{% endif %}
      </header>
      <p>{{ x.description }}</p>
      {% if x.skills_json %}<p class="cv-tags">{{ x.skills_json|join(' · ') }}</p>{% endif %}
    </article>
    {% endfor %}
  </section>
  {% endif %}

  {% if educations %}
  <section class="cv-section">
    <h2>Education</h2>
    {% for e in educations %}
    <article class="cv-item">
      <header>
        <strong>{{ e.degree }}{% if e.field_of_study %}, {{ e.field_of_study }}{% endif %}</strong>
        · {{ e.school }}
        <span class="cv-dates">{{ e.start_date }} — {{ e.end_date or '' }}</span>
      </header>
      {% if e.description %}<p>{{ e.description }}</p>{% endif %}
    </article>
    {% endfor %}
  </section>
  {% endif %}

  {% if skills %}
  <section class="cv-section">
    <h2>Skills</h2>
    <p class="cv-skills">{{ skills|map(attribute='name')|join(' · ') }}</p>
  </section>
  {% endif %}

  {% if certificates %}
  <section class="cv-section">
    <h2>Certifications</h2>
    <ul class="cv-list">
      {% for c in certificates %}
      <li>
        <strong>{{ c.name }}</strong> — {{ c.issuing_organization }}
        {% if c.issue_date %}<span class="cv-dates">({{ c.issue_date }})</span>{% endif %}
        {% if c.credential_url %} · <a href="{{ c.credential_url }}">verify</a>{% endif %}
      </li>
      {% endfor %}
    </ul>
  </section>
  {% endif %}

  {% if languages %}
  <section class="cv-section">
    <h2>Languages</h2>
    <p>{% for l in languages %}{{ l.name }} ({{ l.proficiency }}){% if not loop.last %} · {% endif %}{% endfor %}</p>
  </section>
  {% endif %}
</body>
</html>
```

### 20.24 `packages/rendering/templates/print.css` (full)

```css
@page {
  size: A4;
  margin: 18mm;
}

* { box-sizing: border-box; }

body.cv {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  color: #0E1116;
  background: #FFFFFF;
  font-size: 10.5pt;
  line-height: 1.45;
  margin: 0;
}

.cv-header { border-bottom: 1.5pt solid #00A86B; padding-bottom: 8pt; margin-bottom: 14pt; }
.cv-name { color: #00754A; font-size: 24pt; margin: 0 0 4pt; letter-spacing: -0.01em; }
.cv-headline { font-size: 12pt; color: #4B5563; margin: 0 0 6pt; }
.cv-contact { font-size: 9.5pt; color: #4B5563; margin: 0; }
.cv-contact a { color: #00754A; text-decoration: none; }

.cv-section { margin-top: 14pt; }
.cv-section h2 {
  text-transform: uppercase; letter-spacing: 0.08em; font-size: 10pt;
  color: #00754A; border-bottom: 0.5pt solid #D1D5DB; padding-bottom: 3pt; margin: 0 0 8pt;
}
.cv-item { margin-bottom: 10pt; page-break-inside: avoid; }
.cv-item header { display: flex; justify-content: space-between; align-items: baseline; gap: 8pt; flex-wrap: wrap; }
.cv-item header strong { font-size: 11pt; }
.cv-dates { color: #6B7280; font-size: 9.5pt; }
.cv-loc { color: #6B7280; font-size: 9.5pt; }
.cv-item p { margin: 3pt 0; }
.cv-tags { color: #4B5563; font-size: 9.5pt; font-style: italic; }
.cv-skills { line-height: 1.7; }
.cv-list { padding-left: 18pt; margin: 0; }
.cv-list li { margin-bottom: 4pt; }

/* No shadows, no theme colors except brand green accents */
```

### 20.25 LLM prompts (versioned) — paths and intent

| File | Purpose |
|---|---|
| `packages/llm/prompts/cv_generate_v1.md` | System+user template that takes `{profile_json}` + `{jd_text}` → returns `{ cv_json, cv_html }`. Honest-content rule: must not fabricate. |
| `packages/llm/prompts/match_score_v1.md` | Returns `{ score: 0–100, dimensions: {skills, title, seniority, location, education} }` given profile and JD. |
| `packages/llm/prompts/form_understand_v1.md` | Takes a list of form-field descriptors (and optional OCR'd label crops) + profile JSON → returns `{ locator: value }` mapping. |
| `packages/llm/prompts/jd_keyskills_v1.md` | Extracts the top 6–10 skills from a JD as a JSON array. |

All prompts use **strict JSON output** validated with Pydantic; on parse failure, retry once with a stricter system message.

### 20.26 Testing strategy

```
tests/
├── unit/
│   ├── test_crypto.py            # AES round-trip, KEK validation
│   ├── test_passwords.py
│   ├── test_match_score.py       # pure-Python scoring logic
│   ├── test_parsers_pdf.py       # sample PDFs in tests/fixtures/cvs/
│   ├── test_parsers_docx.py
│   └── test_llm_provider_mock.py # fake LLM, verify retry/JSON parsing
├── integration/
│   ├── test_auth_flow.py         # login, refresh, RBAC denial
│   ├── test_profile_crud.py
│   ├── test_tenant_isolation.py  # cross-tenant 404
│   ├── test_search_run.py        # with mocked scrapers
│   ├── test_cv_generate.py       # with mocked LLM
│   └── test_audit_log.py
└── e2e/
    ├── conftest.py               # spawns Playwright + dev server
    ├── test_login_admin.py
    ├── test_create_profile.py
    └── test_search_to_cv.py
```

Coverage target: **80% line / 70% branch** on `packages/` and `apps/api/routers/`.

### 20.27 How to drive this PRD with Claude Code

When opening this project with Claude Code (`claude` in `D:\workspace\open_jobs_predator`), a productive working pattern:

1. **First session — bootstrap.** Prompt: *"Read PRD.md end-to-end, then create the folder structure from §13, scaffold all config files from §20.2–§20.9, and run `pip install -e .[dev]` and `npm install`. Stop before any business logic."*
2. **Second session — DB.** Prompt: *"Generate Alembic migration `0001_init.py` containing every table and index in PRD §5.3 plus FTS5 virtual tables. Then implement `packages/db/models.py` as SQLAlchemy 2.x models that exactly mirror the DDL. Run `alembic upgrade head` and verify with `sqlite3 data/sqlite/app.db .schema`."*
3. **Third session — auth & RBAC.** *"Implement §F1: JWT auth, password rotation flow, tenant-scoping middleware, permission decorator, audit logging. Then implement and run `scripts/bootstrap_admin.py`."*
4. **Fourth — profiles.** §F2 with import pipelines.
5. **Fifth — sites & scrapers.** §F3 with the four default scrapers; mock first, real second.
6. **Sixth — LLM gateway.** §F4 with all five providers; implement `OpenAIProvider` first, then mirror for the others (skeleton in §20.15).
7. **Seventh — apply.** §F5 starting from Greenhouse adapter (most stable DOM), then generic.
8. **Eighth — applications module + dashboard.** §F6.
9. **Ninth — settings UI + theme switch.** §F7 + §9.2 + §20.6–§20.9.
10. **Tenth — hardening:** audit log viewer, observability, accessibility, e2e tests.

**One rule of thumb**: when in doubt about a design choice, prefer the explicit spec here over inventing something. The PRD has already made the trade-offs.

---

## 21. Decisions Log

These are the decisions made (or assumed) during PRD authoring. If any conflict with later requirements, update this section and the corresponding spec section.

| # | Decision | Source / Rationale |
|---|---|---|
| D1 | Backend = **Python 3.11 + FastAPI**. | Co-locates well with Playwright/Tesseract; async-native. |
| D2 | DB = **SQLite (WAL)** per requirement. | Per user. Postgres migration path noted in §15. |
| D3 | RPA = **Playwright (Python)** per requirement. | |
| D4 | OCR = **Tesseract** (local) per requirement. | |
| D5 | Frontend = **React 18 + Vite + TypeScript + Tailwind + shadcn/ui (Radix primitives)**. | Most mature DX for this scope. |
| D6 | Task queue = **Celery + Redis**. | RQ acceptable fallback. |
| D7 | Multi-tenancy enforced **at the repository/middleware layer**, not via separate SQLite files. | One DB, `tenant_id` on every row. |
| D8 | `admin/admin123` is platform admin and is **forced to rotate password on first login**. | Stored in `users.preferences_json.must_change_password=true` after bootstrap. |
| D9 | **One-click Apply requires user confirm before submit** by default. Auto-submit is a per-tenant setting. | §17 Open Q1. |
| D10 | LinkedIn / Glassdoor login uses **headed Playwright with user-driven login**, then persisted `storage_state.json` AES-GCM-encrypted in `site_credentials.cookies_enc`. | §F2.3, §11. |
| D11 | Credly is treated the same as LinkedIn (cookie-based scraping) **and** supports direct PDF/image import. | §F2.4. |
| D12 | Default site matrix: **LinkedIn, Glassdoor, foundit.sg, careers.ibm.com**. Tenant-editable. | Per user. |
| D13 | Default result-table columns: **Job Title · Brief JD · Key Skills · Match %**, default sort by `match_score DESC`. | Per user. |
| D14 | Match scoring is **hybrid**: weighted vector overlap (60%) + LLM judgement (40%) with per-dimension explainability. | §F3.5. |
| D15 | LLM providers supported: **Doubao, Qwen, OpenAI, Anthropic, Gemini** (free-form custom OpenAI-compatible too). Model lists live in `packages/llm/base.py:PROVIDER_MODEL_DEFAULTS` and are editable in UI. | §F4.4, §20.14. |
| D16 | Generated CV is rendered **server-side via Playwright headless `print` to PDF** for fidelity; DOCX is built via `python-docx` template. | §20.23–§20.24. |
| D17 | Visual design references **glassdoor.com** (Koto 2023 rebrand) — green accent, white/black/gray neutrals. | §9.2. |
| D18 | Primary typeface is **Inter** (self-hosted via `@fontsource/inter`). `Glassdoor Sans` is *not* shipped (proprietary). | §9.2.1. |
| D19 | **Both light and dark modes** are first-class. Default is `light` (matching Glassdoor). Per-user override stored in `users.preferences_json.theme`. No-flash boot script in `index.html`. | §9.2, §20.6, §20.9. |
| D20 | Brand green: **light `#00A86B`** (Glassdoor True Green), **dark `#1FCC85`** (brightened for AA). | §9.2.2. |
| D21 | Match-% pill colour bands: green (≥85), light-green (70–84), amber (50–69), red (<50). | §9.2.2. |
| D22 | All times stored UTC ISO-8601. UUIDs are **ULIDs** (sortable). | §5.1. |
| D23 | Secrets at rest use **AES-256-GCM with per-tenant DEK wrapped by a master KEK** loaded from env. | §12, §20.12. |
| D24 | Passwords hashed with **Argon2id** (64 MiB, t=3, p=1). | §12, §20.13. |
| D25 | JWT access TTL 15 min, refresh 7 days, HS256 with rotating signing key. | §12. |
| D26 | API documented at `/docs` (OpenAPI auto-generated). | §16. |
| D27 | Long conversations / scrapes / CV gen tasks are **Celery tasks with WebSocket progress streams**. | §F3.4, §F5. |
| D28 | Audit log records every privileged action (mutations). | §5.3 `audit_log`. |
| D29 | Soft-delete via `deleted_at`; hard-purge sweeper after 30 days. | §5.1. |
| D30 | i18n-ready (`en-US.json` only in v1); design tokens are theme-only, not locale-dependent. | §7. |

---

## 22. File manifest (paths Claude Code will create)

This is the canonical list of files implied by the PRD. Claude Code should create them in this order to keep dependencies satisfied.

```
PRD.md                                                    (this file — already exists)
README.md                                                 (short — points to PRD.md)
.env.example                                              §20.5
.env                                                       (developer copies & fills)
.gitignore
docker-compose.yml                                        §20.4
pyproject.toml                                            §20.2
alembic.ini

apps/api/Dockerfile
apps/api/main.py
apps/api/deps.py
apps/api/middleware/tenant_scope.py
apps/api/middleware/audit.py
apps/api/routers/auth.py
apps/api/routers/users.py
apps/api/routers/profiles.py
apps/api/routers/sites.py
apps/api/routers/llm.py
apps/api/routers/search.py
apps/api/routers/cv.py
apps/api/routers/apply.py
apps/api/routers/applications.py
apps/api/routers/settings.py
apps/api/routers/admin.py
apps/api/ws/__init__.py
apps/api/ws/search.py
apps/api/ws/apply.py

apps/worker/Dockerfile
apps/worker/celery_app.py
apps/worker/tasks/profile_import.py
apps/worker/tasks/search.py
apps/worker/tasks/cv_generate.py
apps/worker/tasks/apply.py
apps/worker/playwright_pool.py

apps/web/Dockerfile
apps/web/index.html                                       §20.6
apps/web/package.json                                     §20.3
apps/web/tailwind.config.ts                               §20.7
apps/web/postcss.config.js
apps/web/tsconfig.json
apps/web/vite.config.ts
apps/web/src/main.tsx
apps/web/src/App.tsx
apps/web/src/styles/globals.css                           §20.8
apps/web/src/lib/theme.ts                                 §20.9
apps/web/src/lib/api.ts
apps/web/src/lib/auth.ts
apps/web/src/lib/ws.ts
apps/web/src/components/ui/*                              (Radix + shadcn-style)
apps/web/src/components/layout/TopBar.tsx
apps/web/src/components/layout/SideNav.tsx
apps/web/src/components/layout/ThemeSwitch.tsx
apps/web/src/components/profile/ProfileEditor.tsx
apps/web/src/components/search/SearchTable.tsx
apps/web/src/components/search/MatchPill.tsx
apps/web/src/components/cv/CvPreviewModal.tsx
apps/web/src/components/apply/ApplyRunner.tsx
apps/web/src/pages/Login.tsx
apps/web/src/pages/Dashboard.tsx
apps/web/src/pages/Profiles.tsx
apps/web/src/pages/Search.tsx
apps/web/src/pages/Applications.tsx
apps/web/src/pages/Settings.tsx
apps/web/src/pages/Admin.tsx
apps/web/src/stores/auth.ts
apps/web/src/stores/preferences.ts
apps/web/src/i18n/en-US.json

packages/common/__init__.py
packages/common/config.py                                 §20.10
packages/common/logging.py
packages/common/errors.py
packages/db/__init__.py
packages/db/session.py                                    §20.11
packages/db/models.py
packages/db/repositories/*
packages/db/migrations/env.py
packages/db/migrations/versions/0001_init.py              (from §5.3 DDL)
packages/domain/*
packages/security/crypto.py                               §20.12
packages/security/passwords.py                            §20.13
packages/security/jwt.py
packages/security/audit.py
packages/llm/base.py                                      §20.14
packages/llm/providers/openai_provider.py                 §20.15
packages/llm/providers/anthropic_provider.py
packages/llm/providers/gemini_provider.py
packages/llm/providers/doubao_provider.py
packages/llm/providers/qwen_provider.py
packages/llm/prompts/cv_generate_v1.md
packages/llm/prompts/match_score_v1.md
packages/llm/prompts/form_understand_v1.md
packages/llm/prompts/jd_keyskills_v1.md
packages/scrapers/base.py                                 §20.16
packages/scrapers/linkedin_profile.py
packages/scrapers/linkedin_jobs.py                        §20.17
packages/scrapers/glassdoor.py
packages/scrapers/foundit_sg.py
packages/scrapers/ibm_careers.py
packages/scrapers/credly.py
packages/adapters/base.py                                 §20.18
packages/adapters/generic_dom_visual.py                   §20.19
packages/adapters/workday.py
packages/adapters/greenhouse.py
packages/adapters/lever.py
packages/adapters/ibm_kenexa.py
packages/ocr/tesseract.py
packages/ocr/preprocess.py
packages/parsers/pdf_parser.py
packages/parsers/docx_parser.py
packages/parsers/image_parser.py
packages/rendering/html_to_pdf.py
packages/rendering/docx_renderer.py
packages/rendering/templates/default.html                 §20.23
packages/rendering/templates/print.css                    §20.24
packages/rendering/templates/modern.html
packages/rendering/templates/classic.html

scripts/bootstrap_admin.py                                §20.20
scripts/seed_sites.py                                     §20.21
scripts/seed_llm_configs.py                               §20.22
scripts/dev_reset.py

data/sqlite/                                              (created at runtime; .gitkeep)
data/attachments/                                         (created at runtime; .gitkeep)

tests/                                                    §20.26
```

---

*End of PRD v1.1.0 — fully self-contained; ready for Claude Code implementation.*
