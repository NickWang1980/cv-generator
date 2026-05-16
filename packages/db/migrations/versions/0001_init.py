"""initial schema (PRD v1.0 §5.3)

Revision ID: 0001_init
Revises:
Create Date: 2026-05-15 00:00:00

Creates every table, FTS5 virtual table, and index defined in PRD §5.3.
DDL is reproduced verbatim from the PRD via raw `op.execute(...)` so that
SQLite-specific clauses (json_valid CHECK, partial indexes with WHERE,
FTS5 virtual tables) survive intact.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0001_init"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ---------------------------------------------------------------------------
# DDL fragments (verbatim from PRD §5.3, lines 142-492)
# ---------------------------------------------------------------------------

DDL_STATEMENTS: list[str] = [
    # ---- Tenancy & Auth -----------------------------------------------------
    """
    CREATE TABLE tenants (
      id              TEXT PRIMARY KEY,
      name            TEXT NOT NULL UNIQUE,
      slug            TEXT NOT NULL UNIQUE,
      status          TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active','suspended','archived')),
      created_at      TEXT NOT NULL,
      updated_at      TEXT NOT NULL,
      deleted_at      TEXT
    )
    """,
    """
    CREATE TABLE users (
      id              TEXT PRIMARY KEY,
      tenant_id       TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      email           TEXT NOT NULL,
      username        TEXT NOT NULL,
      password_hash   TEXT NOT NULL,
      display_name    TEXT,
      is_platform_admin INTEGER NOT NULL DEFAULT 0,
      last_login_at   TEXT,
      mfa_enabled     INTEGER NOT NULL DEFAULT 0,
      mfa_secret_enc  BLOB,
      preferences_json TEXT CHECK (preferences_json IS NULL OR json_valid(preferences_json)),
      created_at      TEXT NOT NULL,
      updated_at      TEXT NOT NULL,
      deleted_at      TEXT,
      UNIQUE (tenant_id, email),
      UNIQUE (tenant_id, username)
    )
    """,
    """
    CREATE TABLE roles (
      id              TEXT PRIMARY KEY,
      tenant_id       TEXT REFERENCES tenants(id) ON DELETE CASCADE,
      name            TEXT NOT NULL,
      description     TEXT,
      is_system       INTEGER NOT NULL DEFAULT 0,
      UNIQUE (tenant_id, name)
    )
    """,
    """
    CREATE TABLE permissions (
      id              TEXT PRIMARY KEY,
      code            TEXT NOT NULL UNIQUE,
      description     TEXT
    )
    """,
    """
    CREATE TABLE role_permissions (
      role_id         TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
      permission_id   TEXT NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
      PRIMARY KEY (role_id, permission_id)
    )
    """,
    """
    CREATE TABLE user_roles (
      user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      role_id         TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
      PRIMARY KEY (user_id, role_id)
    )
    """,
    """
    CREATE TABLE audit_log (
      id              TEXT PRIMARY KEY,
      tenant_id       TEXT,
      actor_user_id   TEXT,
      action          TEXT NOT NULL,
      target_type     TEXT,
      target_id       TEXT,
      metadata_json   TEXT CHECK (metadata_json IS NULL OR json_valid(metadata_json)),
      ip_address      TEXT,
      user_agent      TEXT,
      created_at      TEXT NOT NULL
    )
    """,
    # ---- Profiles -----------------------------------------------------------
    """
    CREATE TABLE profiles (
      id              TEXT PRIMARY KEY,
      tenant_id       TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      owner_user_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      label           TEXT NOT NULL,
      is_default      INTEGER NOT NULL DEFAULT 0,
      first_name      TEXT, last_name TEXT, headline TEXT,
      pronouns        TEXT, current_position TEXT, location TEXT, country TEXT,
      email           TEXT, phone TEXT,
      summary         TEXT,
      profile_photo_attachment_id TEXT,
      banner_attachment_id TEXT,
      linkedin_url    TEXT, github_url TEXT, website_url TEXT,
      open_to_work    INTEGER NOT NULL DEFAULT 0,
      raw_source_json TEXT CHECK (raw_source_json IS NULL OR json_valid(raw_source_json)),
      created_at      TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    )
    """,
    """
    CREATE TABLE experiences (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      company TEXT NOT NULL, title TEXT NOT NULL,
      employment_type TEXT, location TEXT, location_type TEXT,
      start_date TEXT, end_date TEXT, is_current INTEGER DEFAULT 0,
      description TEXT, skills_json TEXT,
      display_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE educations (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      school TEXT NOT NULL, degree TEXT, field_of_study TEXT,
      start_date TEXT, end_date TEXT, grade TEXT,
      activities TEXT, description TEXT,
      display_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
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
    )
    """,
    """
    CREATE TABLE languages (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      name TEXT NOT NULL,
      proficiency TEXT CHECK (proficiency IN
        ('elementary','limited_working','professional_working','full_professional','native_or_bilingual'))
    )
    """,
    """
    CREATE TABLE projects (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      name TEXT NOT NULL, url TEXT, start_date TEXT, end_date TEXT,
      description TEXT, associated_with TEXT, skills_json TEXT
    )
    """,
    """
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
    )
    """,
    """
    CREATE TABLE publications (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      title TEXT NOT NULL, publisher TEXT, publication_date TEXT,
      url TEXT, description TEXT, authors_json TEXT
    )
    """,
    """
    CREATE TABLE awards (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      title TEXT NOT NULL, issuer TEXT, issue_date TEXT, description TEXT
    )
    """,
    """
    CREATE TABLE volunteer (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      organization TEXT NOT NULL, role TEXT, cause TEXT,
      start_date TEXT, end_date TEXT, description TEXT
    )
    """,
    """
    CREATE TABLE recommendations (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      recommender_name TEXT NOT NULL, recommender_title TEXT,
      relationship TEXT, recommendation_text TEXT, received_date TEXT
    )
    """,
    """
    CREATE TABLE social_links (
      id TEXT PRIMARY KEY,
      profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
      platform TEXT NOT NULL, url TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE attachments (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      owner_user_id TEXT NOT NULL,
      kind TEXT NOT NULL CHECK (kind IN
        ('avatar','banner','badge','cv_source','generated_cv','screenshot','other')),
      filename TEXT NOT NULL, mime_type TEXT, size_bytes INTEGER,
      storage_path TEXT NOT NULL,
      sha256 TEXT NOT NULL,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE import_jobs (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
      target_profile_id TEXT,
      source TEXT NOT NULL CHECK (source IN
        ('pdf','docx','image_ocr','linkedin_url','credly')),
      input_ref TEXT NOT NULL,
      status TEXT NOT NULL CHECK (status IN
        ('queued','running','succeeded','failed','partial')),
      progress INTEGER NOT NULL DEFAULT 0,
      error_message TEXT,
      result_json TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )
    """,
    # ---- Site Configuration & Credentials -----------------------------------
    """
    CREATE TABLE site_configs (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      site_code TEXT NOT NULL,
      display_name TEXT NOT NULL,
      base_url TEXT NOT NULL, search_url_template TEXT,
      is_enabled INTEGER NOT NULL DEFAULT 1,
      scraper_module TEXT NOT NULL,
      config_json TEXT CHECK (config_json IS NULL OR json_valid(config_json)),
      rate_limit_per_min INTEGER DEFAULT 30,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
      UNIQUE (tenant_id, site_code)
    )
    """,
    """
    CREATE TABLE site_credentials (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
      owner_user_id TEXT NOT NULL,
      site_config_id TEXT NOT NULL REFERENCES site_configs(id) ON DELETE CASCADE,
      username_enc BLOB, password_enc BLOB,
      cookies_enc BLOB,
      last_login_at TEXT, last_validated_at TEXT,
      status TEXT NOT NULL CHECK (status IN
        ('connected','expired','failed','disconnected'))
    )
    """,
    # ---- LLM Configuration --------------------------------------------------
    """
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
    )
    """,
    # ---- Matrix Job Search --------------------------------------------------
    """
    CREATE TABLE search_runs (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
      profile_id TEXT NOT NULL REFERENCES profiles(id),
      query_json TEXT NOT NULL CHECK (json_valid(query_json)),
      status TEXT NOT NULL CHECK (status IN
        ('queued','running','succeeded','partial','failed','cancelled')),
      total_found INTEGER DEFAULT 0,
      started_at TEXT, finished_at TEXT,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE search_results (
      id TEXT PRIMARY KEY,
      search_run_id TEXT NOT NULL REFERENCES search_runs(id) ON DELETE CASCADE,
      site_config_id TEXT NOT NULL REFERENCES site_configs(id),
      external_id TEXT,
      job_url TEXT NOT NULL, job_title TEXT NOT NULL,
      company TEXT, location TEXT, employment_type TEXT,
      posted_at TEXT, salary_text TEXT,
      brief_jd TEXT,
      full_jd TEXT,
      key_skills_json TEXT,
      match_score REAL,
      match_explain_json TEXT,
      is_hidden INTEGER NOT NULL DEFAULT 0,
      is_starred INTEGER NOT NULL DEFAULT 0,
      raw_html_attachment_id TEXT,
      created_at TEXT NOT NULL,
      UNIQUE (search_run_id, site_config_id, external_id)
    )
    """,
    # ---- CV Generation ------------------------------------------------------
    """
    CREATE TABLE generated_cvs (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
      profile_id TEXT NOT NULL, search_result_id TEXT,
      llm_config_id TEXT NOT NULL,
      prompt_version TEXT NOT NULL,
      cv_json TEXT NOT NULL CHECK (json_valid(cv_json)),
      cv_html TEXT,
      cv_pdf_attachment_id TEXT,
      cv_docx_attachment_id TEXT,
      tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL,
      duration_ms INTEGER, created_at TEXT NOT NULL
    )
    """,
    # ---- Applications -------------------------------------------------------
    """
    CREATE TABLE applications (
      id TEXT PRIMARY KEY,
      tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
      profile_id TEXT NOT NULL, search_result_id TEXT,
      generated_cv_id TEXT,
      company TEXT NOT NULL, job_title TEXT NOT NULL,
      job_url TEXT, application_url TEXT,
      status TEXT NOT NULL CHECK (status IN
        ('draft','submitted','viewed','responded','interview','offer','rejected','withdrawn')),
      applied_at TEXT, source TEXT,
      notes TEXT, follow_up_at TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    )
    """,
    """
    CREATE TABLE application_events (
      id TEXT PRIMARY KEY,
      application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
      event_type TEXT NOT NULL,
      payload_json TEXT, created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE application_artifacts (
      id TEXT PRIMARY KEY,
      application_id TEXT NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
      attachment_id TEXT NOT NULL,
      kind TEXT NOT NULL CHECK (kind IN
        ('generated_cv','screenshot','form_fill_log','rpa_video','confirmation_page'))
    )
    """,
    # ---- Full-Text Search Indexes -------------------------------------------
    """
    CREATE VIRTUAL TABLE profiles_fts USING fts5(
      profile_id UNINDEXED, headline, summary,
      skills, experiences, certificates,
      tokenize = 'porter unicode61'
    )
    """,
    """
    CREATE VIRTUAL TABLE jobs_fts USING fts5(
      search_result_id UNINDEXED, job_title, company, full_jd,
      tokenize = 'porter unicode61'
    )
    """,
    # ---- Indexes ------------------------------------------------------------
    "CREATE INDEX idx_users_tenant         ON users(tenant_id) WHERE deleted_at IS NULL",
    "CREATE INDEX idx_profiles_owner       ON profiles(tenant_id, owner_user_id) WHERE deleted_at IS NULL",
    "CREATE INDEX idx_search_results_run   ON search_results(search_run_id, match_score DESC)",
    "CREATE INDEX idx_applications_status  ON applications(tenant_id, owner_user_id, status) WHERE deleted_at IS NULL",
    "CREATE INDEX idx_audit_tenant_time    ON audit_log(tenant_id, created_at DESC)",
]


# Drop order is the reverse of create order; explicit list keeps it readable
# and avoids relying on schema introspection during downgrade.
DROP_STATEMENTS: list[str] = [
    "DROP INDEX IF EXISTS idx_audit_tenant_time",
    "DROP INDEX IF EXISTS idx_applications_status",
    "DROP INDEX IF EXISTS idx_search_results_run",
    "DROP INDEX IF EXISTS idx_profiles_owner",
    "DROP INDEX IF EXISTS idx_users_tenant",
    "DROP TABLE IF EXISTS jobs_fts",
    "DROP TABLE IF EXISTS profiles_fts",
    "DROP TABLE IF EXISTS application_artifacts",
    "DROP TABLE IF EXISTS application_events",
    "DROP TABLE IF EXISTS applications",
    "DROP TABLE IF EXISTS generated_cvs",
    "DROP TABLE IF EXISTS search_results",
    "DROP TABLE IF EXISTS search_runs",
    "DROP TABLE IF EXISTS llm_configs",
    "DROP TABLE IF EXISTS site_credentials",
    "DROP TABLE IF EXISTS site_configs",
    "DROP TABLE IF EXISTS import_jobs",
    "DROP TABLE IF EXISTS attachments",
    "DROP TABLE IF EXISTS social_links",
    "DROP TABLE IF EXISTS recommendations",
    "DROP TABLE IF EXISTS volunteer",
    "DROP TABLE IF EXISTS awards",
    "DROP TABLE IF EXISTS publications",
    "DROP TABLE IF EXISTS certificates",
    "DROP TABLE IF EXISTS projects",
    "DROP TABLE IF EXISTS languages",
    "DROP TABLE IF EXISTS skills",
    "DROP TABLE IF EXISTS educations",
    "DROP TABLE IF EXISTS experiences",
    "DROP TABLE IF EXISTS profiles",
    "DROP TABLE IF EXISTS audit_log",
    "DROP TABLE IF EXISTS user_roles",
    "DROP TABLE IF EXISTS role_permissions",
    "DROP TABLE IF EXISTS permissions",
    "DROP TABLE IF EXISTS roles",
    "DROP TABLE IF EXISTS users",
    "DROP TABLE IF EXISTS tenants",
]


def upgrade() -> None:
    for stmt in DDL_STATEMENTS:
        # Normalize indentation/whitespace so SQLite sees a clean statement.
        op.execute(stmt.strip())


def downgrade() -> None:
    for stmt in DROP_STATEMENTS:
        op.execute(stmt)
