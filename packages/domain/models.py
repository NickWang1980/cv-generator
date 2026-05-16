"""Pydantic v2 domain models — DTO / transport shapes.

These mirror the canonical SQLite DDL in PRD §5.3 but live independently from
the SQLAlchemy ORM definitions in :mod:`packages.db.models`. Date fields are
ISO-8601 strings (not ``datetime``) to match the SQLite ``TEXT`` storage
strategy used throughout the project.
"""

from __future__ import annotations

import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

# ---------------------------------------------------------------------------
# Shared config
# ---------------------------------------------------------------------------

_ORM_CONFIG = ConfigDict(
    from_attributes=True,
    populate_by_name=True,
    str_strip_whitespace=True,
    extra="ignore",
)


class _ORMModel(BaseModel):
    """Base for all profile/section DTOs — ORM-friendly conversion."""

    model_config = _ORM_CONFIG

    @field_validator("raw_source_json", mode="before", check_fields=False)
    @classmethod
    def _decode_raw_source_json(cls, v: Any) -> Any:
        """SQLite stores ``raw_source_json`` as a JSON-validated TEXT column,
        so SQLAlchemy hands us a string. Decode to dict before validation.
        Pass through dicts/None unchanged so API clients posting a dict still
        work."""
        if isinstance(v, str):
            if not v.strip():
                return None
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return None
        return v


# ---------------------------------------------------------------------------
# Profile section models (mirror PRD §5.3 child tables)
# ---------------------------------------------------------------------------


class ExperienceModel(_ORMModel):
    """Profile work-experience entry. See PRD §5.3 ``experiences``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    company: str
    title: str
    employment_type: Optional[str] = None
    location: Optional[str] = None
    location_type: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    is_current: bool = False
    description: Optional[str] = None
    skills_json: Optional[list[str]] = None
    display_order: int = 0


class EducationModel(_ORMModel):
    """Profile education entry. See PRD §5.3 ``educations``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    school: str
    degree: Optional[str] = None
    field_of_study: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    grade: Optional[str] = None
    activities: Optional[str] = None
    description: Optional[str] = None
    display_order: int = 0


class SkillModel(_ORMModel):
    """Profile skill. See PRD §5.3 ``skills``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    name: str
    level: Optional[Literal["beginner", "intermediate", "advanced", "expert"]] = None
    years_experience: Optional[float] = None
    endorsements: int = 0
    is_top_skill: bool = False
    display_order: int = 0


class LanguageModel(_ORMModel):
    """Profile language proficiency. See PRD §5.3 ``languages``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    name: str
    proficiency: Optional[
        Literal[
            "elementary",
            "limited_working",
            "professional_working",
            "full_professional",
            "native_or_bilingual",
        ]
    ] = None


class ProjectModel(_ORMModel):
    """Profile project. See PRD §5.3 ``projects``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    name: str
    url: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    description: Optional[str] = None
    associated_with: Optional[str] = None
    skills_json: Optional[list[str]] = None


class CertificateModel(_ORMModel):
    """Profile certificate / credential. See PRD §5.3 ``certificates``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    name: str
    issuing_organization: str
    issue_date: Optional[str] = None
    expiration_date: Optional[str] = None
    credential_id: Optional[str] = None
    credential_url: Optional[str] = None
    badge_image_attachment_id: Optional[str] = None
    source: Optional[Literal["manual", "credly", "pdf", "image_ocr", "linkedin"]] = None
    credly_badge_id: Optional[str] = None
    skills_json: Optional[list[str]] = None
    verification_status: Literal["unverified", "verified", "expired"] = "unverified"


class PublicationModel(_ORMModel):
    """Profile publication. See PRD §5.3 ``publications``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    title: str
    publisher: Optional[str] = None
    publication_date: Optional[str] = None
    url: Optional[str] = None
    description: Optional[str] = None
    authors_json: Optional[list[str]] = None


class AwardModel(_ORMModel):
    """Profile award. See PRD §5.3 ``awards``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    title: str
    issuer: Optional[str] = None
    issue_date: Optional[str] = None
    description: Optional[str] = None


class VolunteerModel(_ORMModel):
    """Profile volunteer entry. See PRD §5.3 ``volunteer``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    organization: str
    role: Optional[str] = None
    cause: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    description: Optional[str] = None


class RecommendationModel(_ORMModel):
    """Profile recommendation. See PRD §5.3 ``recommendations``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    recommender_name: str
    recommender_title: Optional[str] = None
    relationship: Optional[str] = None
    recommendation_text: Optional[str] = None
    received_date: Optional[str] = None


class SocialLinkModel(_ORMModel):
    """Profile social link. See PRD §5.3 ``social_links``."""

    id: Optional[str] = None
    profile_id: Optional[str] = None
    platform: str
    url: str


class AttachmentModel(_ORMModel):
    """File attachment. See PRD §5.3 ``attachments``."""

    id: Optional[str] = None
    tenant_id: Optional[str] = None
    owner_user_id: Optional[str] = None
    kind: Literal[
        "avatar",
        "banner",
        "badge",
        "cv_source",
        "generated_cv",
        "screenshot",
        "other",
    ]
    filename: str
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None
    storage_path: str
    sha256: str
    created_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Composite profile DTO
# ---------------------------------------------------------------------------


class ProfileModel(_ORMModel):
    """Top-level profile DTO composing every child section.

    Mirrors PRD §5.3 ``profiles`` plus an attached list for each related
    table. Suitable both for outbound API responses and for inbound JSON
    payloads (e.g. LinkedIn / PDF import results) before persistence.
    """

    id: Optional[str] = None
    tenant_id: Optional[str] = None
    owner_user_id: Optional[str] = None
    label: Optional[str] = None
    is_default: bool = False

    # LinkedIn-grade headline block ----------------------------------------
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    headline: Optional[str] = None
    pronouns: Optional[str] = None
    current_position: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    summary: Optional[str] = None
    profile_photo_attachment_id: Optional[str] = None
    banner_attachment_id: Optional[str] = None
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None
    website_url: Optional[str] = None
    open_to_work: bool = False
    locale: Optional[str] = None
    raw_source_json: Optional[dict[str, Any]] = None

    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    deleted_at: Optional[str] = None

    # Related collections --------------------------------------------------
    experiences: list[ExperienceModel] = Field(default_factory=list)
    educations: list[EducationModel] = Field(default_factory=list)
    skills: list[SkillModel] = Field(default_factory=list)
    languages: list[LanguageModel] = Field(default_factory=list)
    projects: list[ProjectModel] = Field(default_factory=list)
    certificates: list[CertificateModel] = Field(default_factory=list)
    publications: list[PublicationModel] = Field(default_factory=list)
    awards: list[AwardModel] = Field(default_factory=list)
    volunteer: list[VolunteerModel] = Field(default_factory=list)
    recommendations: list[RecommendationModel] = Field(default_factory=list)
    social_links: list[SocialLinkModel] = Field(default_factory=list)
    attachments: list[AttachmentModel] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Request / response shapes used by the API
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    """POST /auth/login body."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str
    password: str
    tenant_slug: Optional[str] = None
    mfa_code: Optional[str] = None


class LoginResponse(BaseModel):
    """POST /auth/login response."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_id: str
    tenant_id: str
    must_change_password: bool = False


class RefreshRequest(BaseModel):
    """POST /auth/refresh body."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str


# --- Profile CRUD ----------------------------------------------------------


class _ProfileMutableFields(BaseModel):
    """Profile fields that can be updated by the user via the API."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    label: Optional[str] = None
    is_default: Optional[bool] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    headline: Optional[str] = None
    pronouns: Optional[str] = None
    current_position: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    summary: Optional[str] = None
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None
    website_url: Optional[str] = None
    open_to_work: Optional[bool] = None
    locale: Optional[str] = None
    raw_source_json: Optional[dict[str, Any]] = None


class CreateProfileRequest(_ProfileMutableFields):
    """POST /profiles body."""

    label: str  # required when creating
    experiences: list[ExperienceModel] = Field(default_factory=list)
    educations: list[EducationModel] = Field(default_factory=list)
    skills: list[SkillModel] = Field(default_factory=list)
    languages: list[LanguageModel] = Field(default_factory=list)
    projects: list[ProjectModel] = Field(default_factory=list)
    certificates: list[CertificateModel] = Field(default_factory=list)
    publications: list[PublicationModel] = Field(default_factory=list)
    awards: list[AwardModel] = Field(default_factory=list)
    volunteer: list[VolunteerModel] = Field(default_factory=list)
    recommendations: list[RecommendationModel] = Field(default_factory=list)
    social_links: list[SocialLinkModel] = Field(default_factory=list)


class UpdateProfileRequest(_ProfileMutableFields):
    """PATCH /profiles/{id} body. All fields optional; pass only what changes."""

    experiences: Optional[list[ExperienceModel]] = None
    educations: Optional[list[EducationModel]] = None
    skills: Optional[list[SkillModel]] = None
    languages: Optional[list[LanguageModel]] = None
    projects: Optional[list[ProjectModel]] = None
    certificates: Optional[list[CertificateModel]] = None
    publications: Optional[list[PublicationModel]] = None
    awards: Optional[list[AwardModel]] = None
    volunteer: Optional[list[VolunteerModel]] = None
    recommendations: Optional[list[RecommendationModel]] = None
    social_links: Optional[list[SocialLinkModel]] = None


# --- Search ---------------------------------------------------------------


class SearchQueryRequest(BaseModel):
    """POST /search body. See PRD §F3 matrix search."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_id: str
    keywords: Optional[str] = None
    location: Optional[str] = None
    experience: Optional[
        Literal["intern", "entry", "associate", "mid", "senior", "lead", "director", "executive"]
    ] = None
    employment_type: Optional[
        Literal["full_time", "part_time", "contract", "temporary", "internship", "volunteer"]
    ] = None
    sites: list[str] = Field(default_factory=list)
    posted_within_days: Optional[int] = None
    remote_only: bool = False


# --- CV generation --------------------------------------------------------


class CVGenerationRequest(BaseModel):
    """POST /cv/generate body. See PRD §F4."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_id: str
    search_result_id: Optional[str] = None
    jd_text: Optional[str] = None
    llm_config_id: Optional[str] = None
    template: Literal["default", "modern", "classic"] = "default"
    output_formats: list[Literal["html", "pdf", "docx"]] = Field(default_factory=lambda: ["pdf"])
    prompt_version: str = "v1"


# --- Auto-apply / application tracking ------------------------------------


class ApplyRequest(BaseModel):
    """POST /apply body — triggers auto-apply RPA. See PRD §F6."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_id: str
    search_result_id: str
    generated_cv_id: Optional[str] = None
    cover_letter: Optional[str] = None
    dry_run: bool = False


class ApplicationRequest(BaseModel):
    """POST /applications body — manual application entry. See PRD §F7."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_id: str
    search_result_id: Optional[str] = None
    generated_cv_id: Optional[str] = None
    company: str
    job_title: str
    job_url: Optional[str] = None
    application_url: Optional[str] = None
    status: Literal[
        "draft", "submitted", "viewed", "responded", "interview", "offer", "rejected", "withdrawn"
    ] = "draft"
    applied_at: Optional[str] = None
    source: Literal["auto_apply", "manual"] = "manual"
    notes: Optional[str] = None
    follow_up_at: Optional[str] = None


class ApplicationStatusUpdate(BaseModel):
    """PATCH /applications/{id} body — status change + optional metadata."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: Literal[
        "draft", "submitted", "viewed", "responded", "interview", "offer", "rejected", "withdrawn"
    ]
    notes: Optional[str] = None
    follow_up_at: Optional[str] = None
    applied_at: Optional[str] = None


# --- Settings (LLM + Site config) -----------------------------------------


class LLMConfigRequest(BaseModel):
    """POST/PATCH /settings/llm body. See PRD §5.3 ``llm_configs``."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    provider: Literal["doubao", "qwen", "openai", "anthropic", "gemini", "custom"]
    display_name: str
    api_base_url: Optional[str] = None
    api_key: str
    model_name: str
    temperature: float = 0.3
    max_tokens: int = 4096
    is_default: bool = False
    extra: Optional[dict[str, Any]] = None


class SiteConfigRequest(BaseModel):
    """POST/PATCH /settings/sites body. See PRD §5.3 ``site_configs``."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    site_code: str
    display_name: str
    base_url: str
    search_url_template: Optional[str] = None
    is_enabled: bool = True
    scraper_module: str
    config: Optional[dict[str, Any]] = None
    rate_limit_per_min: int = 30
