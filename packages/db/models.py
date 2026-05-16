"""SQLAlchemy 2.x ORM models mirroring PRD §5.3 DDL.

All TEXT columns are `String`, all INTEGER columns are `Integer`, all REAL columns
are `Float`, all BLOB columns are `LargeBinary`. JSON-checked TEXT columns are
typed as `String` here; the `json_valid(...)` CHECK constraint is enforced at the
DDL/migration level (Pydantic schemas validate at the API layer).

FTS5 virtual tables (`profiles_fts`, `jobs_fts`) are intentionally NOT modelled
here — they are created as raw SQL inside the Alembic migration.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Tenancy & Auth
# ---------------------------------------------------------------------------


class Tenant(Base):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','suspended','archived')",
            name="ck_tenants_status",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
    deleted_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "preferences_json IS NULL OR json_valid(preferences_json)",
            name="ck_users_preferences_json",
        ),
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
        UniqueConstraint("tenant_id", "username", name="uq_users_tenant_username"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String, nullable=False)
    username: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_platform_admin: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_login_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    mfa_enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mfa_secret_enc: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    preferences_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
    deleted_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_system: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    permission_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("permissions.id", ondelete="CASCADE"),
        primary_key=True,
    )


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    )


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(
            "metadata_json IS NULL OR json_valid(metadata_json)",
            name="ck_audit_log_metadata_json",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    actor_user_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    action: Mapped[str] = mapped_column(String, nullable=False)
    target_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    target_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(
            "raw_source_json IS NULL OR json_valid(raw_source_json)",
            name="ck_profiles_raw_source_json",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String, nullable=False)
    is_default: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    headline: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    pronouns: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    current_position: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    profile_photo_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    banner_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    linkedin_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    github_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    website_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    open_to_work: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_source_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
    deleted_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Experience(Base):
    __tablename__ = "experiences"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    company: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    employment_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    location_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    start_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_current: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    skills_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Education(Base):
    __tablename__ = "educations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    school: Mapped[str] = mapped_column(String, nullable=False)
    degree: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    field_of_study: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    start_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    grade: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    activities: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Skill(Base):
    __tablename__ = "skills"
    __table_args__ = (
        CheckConstraint(
            "level IN ('beginner','intermediate','advanced','expert')",
            name="ck_skills_level",
        ),
        UniqueConstraint("profile_id", "name", name="uq_skills_profile_name"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    level: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    years_experience: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    endorsements: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    is_top_skill: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Language(Base):
    __tablename__ = "languages"
    __table_args__ = (
        CheckConstraint(
            "proficiency IN "
            "('elementary','limited_working','professional_working',"
            "'full_professional','native_or_bilingual')",
            name="ck_languages_proficiency",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    proficiency: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    start_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    associated_with: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    skills_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Certificate(Base):
    __tablename__ = "certificates"
    __table_args__ = (
        CheckConstraint(
            "source IN ('manual','credly','pdf','image_ocr','linkedin')",
            name="ck_certificates_source",
        ),
        CheckConstraint(
            "verification_status IN ('unverified','verified','expired')",
            name="ck_certificates_verification_status",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    issuing_organization: Mapped[str] = mapped_column(String, nullable=False)
    issue_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    expiration_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    credential_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    credential_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    badge_image_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    credly_badge_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    skills_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    verification_status: Mapped[Optional[str]] = mapped_column(
        String, nullable=True, default="unverified"
    )


class Publication(Base):
    __tablename__ = "publications"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    publisher: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    publication_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    authors_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Award(Base):
    __tablename__ = "awards"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    issuer: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    issue_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Volunteer(Base):
    __tablename__ = "volunteer"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    organization: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    cause: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    start_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    end_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    recommender_name: Mapped[str] = mapped_column(String, nullable=False)
    recommender_title: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    relationship: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    recommendation_text: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    received_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class SocialLink(Base):
    __tablename__ = "social_links"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, nullable=False)


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('avatar','banner','badge','cv_source','generated_cv',"
            "'screenshot','other')",
            name="ck_attachments_kind",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    storage_path: Mapped[str] = mapped_column(String, nullable=False)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ImportJob(Base):
    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint(
            "source IN ('pdf','docx','image_ocr','linkedin_url','credly')",
            name="ck_import_jobs_source",
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','partial')",
            name="ck_import_jobs_status",
        ),
        CheckConstraint(
            "result_json IS NULL OR json_valid(result_json)",
            name="ck_import_jobs_result_json",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    target_profile_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    input_ref: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    result_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# Site Configuration & Credentials
# ---------------------------------------------------------------------------


class SiteConfig(Base):
    __tablename__ = "site_configs"
    __table_args__ = (
        CheckConstraint(
            "config_json IS NULL OR json_valid(config_json)",
            name="ck_site_configs_config_json",
        ),
        UniqueConstraint("tenant_id", "site_code", name="uq_site_configs_tenant_site_code"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    site_code: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    base_url: Mapped[str] = mapped_column(String, nullable=False)
    search_url_template: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    scraper_module: Mapped[str] = mapped_column(String, nullable=False)
    config_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    rate_limit_per_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=30)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class SiteCredential(Base):
    __tablename__ = "site_credentials"
    __table_args__ = (
        CheckConstraint(
            "status IN ('connected','expired','failed','disconnected')",
            name="ck_site_credentials_status",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    site_config_id: Mapped[str] = mapped_column(
        String, ForeignKey("site_configs.id", ondelete="CASCADE"), nullable=False
    )
    username_enc: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    password_enc: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    cookies_enc: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    last_login_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    last_validated_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# LLM Configuration
# ---------------------------------------------------------------------------


class LLMConfig(Base):
    __tablename__ = "llm_configs"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('doubao','qwen','openai','anthropic','gemini','custom')",
            name="ck_llm_configs_provider",
        ),
        CheckConstraint(
            "extra_json IS NULL OR json_valid(extra_json)",
            name="ck_llm_configs_extra_json",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    api_base_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    api_key_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    model_name: Mapped[str] = mapped_column(String, nullable=False)
    temperature: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=0.3)
    max_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=4096)
    is_default: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# Matrix Job Search
# ---------------------------------------------------------------------------


class SearchRun(Base):
    __tablename__ = "search_runs"
    __table_args__ = (
        CheckConstraint(
            "json_valid(query_json)",
            name="ck_search_runs_query_json",
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','partial','failed','cancelled')",
            name="ck_search_runs_status",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    profile_id: Mapped[str] = mapped_column(
        String, ForeignKey("profiles.id"), nullable=False
    )
    query_json: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    total_found: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=0)
    started_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    finished_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class SearchResult(Base):
    __tablename__ = "search_results"
    __table_args__ = (
        UniqueConstraint(
            "search_run_id",
            "site_config_id",
            "external_id",
            name="uq_search_results_run_site_external",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    search_run_id: Mapped[str] = mapped_column(
        String, ForeignKey("search_runs.id", ondelete="CASCADE"), nullable=False
    )
    site_config_id: Mapped[str] = mapped_column(
        String, ForeignKey("site_configs.id"), nullable=False
    )
    external_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    job_url: Mapped[str] = mapped_column(String, nullable=False)
    job_title: Mapped[str] = mapped_column(String, nullable=False)
    company: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    employment_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    posted_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    salary_text: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    brief_jd: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    full_jd: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    key_skills_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    match_explain_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_hidden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_starred: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    raw_html_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# CV Generation
# ---------------------------------------------------------------------------


class GeneratedCV(Base):
    __tablename__ = "generated_cvs"
    __table_args__ = (
        CheckConstraint(
            "json_valid(cv_json)",
            name="ck_generated_cvs_cv_json",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    profile_id: Mapped[str] = mapped_column(String, nullable=False)
    search_result_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    llm_config_id: Mapped[str] = mapped_column(String, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String, nullable=False)
    cv_json: Mapped[str] = mapped_column(String, nullable=False)
    cv_html: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    cv_pdf_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    cv_docx_attachment_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    tokens_in: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','submitted','viewed','responded',"
            "'interview','offer','rejected','withdrawn')",
            name="ck_applications_status",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String, nullable=False)
    profile_id: Mapped[str] = mapped_column(String, nullable=False)
    search_result_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    generated_cv_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    company: Mapped[str] = mapped_column(String, nullable=False)
    job_title: Mapped[str] = mapped_column(String, nullable=False)
    job_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    application_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    applied_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    follow_up_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
    deleted_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    application_id: Mapped[str] = mapped_column(
        String, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    payload_json: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ApplicationArtifact(Base):
    __tablename__ = "application_artifacts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('generated_cv','screenshot','form_fill_log',"
            "'rpa_video','confirmation_page')",
            name="ck_application_artifacts_kind",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    application_id: Mapped[str] = mapped_column(
        String, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    attachment_id: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)


__all__ = [
    "Base",
    "Tenant",
    "User",
    "Role",
    "Permission",
    "RolePermission",
    "UserRole",
    "AuditLog",
    "Profile",
    "Experience",
    "Education",
    "Skill",
    "Language",
    "Project",
    "Certificate",
    "Publication",
    "Award",
    "Volunteer",
    "Recommendation",
    "SocialLink",
    "Attachment",
    "ImportJob",
    "SiteConfig",
    "SiteCredential",
    "LLMConfig",
    "SearchRun",
    "SearchResult",
    "GeneratedCV",
    "Application",
    "ApplicationEvent",
    "ApplicationArtifact",
]
