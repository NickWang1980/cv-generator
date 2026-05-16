"""Profile CRUD + import endpoints.

See PRD §F2 (Profiles & Sourcing). Profiles are soft-deleted via the
``deleted_at`` column. Import endpoints persist the source (file or URL) into
an ``import_jobs`` row and dispatch the long-running parse work to Celery.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.config import get_settings
from packages.common.errors import (
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import (
    Attachment,
    Award,
    Certificate,
    Education,
    Experience,
    ImportJob,
    Language,
    Profile,
    Project,
    Publication,
    Recommendation,
    Skill,
    SocialLink,
    Volunteer,
)
from packages.db.repositories.profiles import ProfileRepository
from packages.db.session import get_db
from packages.domain.models import (
    CreateProfileRequest,
    ProfileModel,
    UpdateProfileRequest,
)
from packages.security.audit import record_audit


router = APIRouter(tags=["Profiles"])


# ---------------------------------------------------------------------------
# Auxiliary models
# ---------------------------------------------------------------------------


class ImportJobOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    owner_user_id: str
    target_profile_id: Optional[str] = None
    source: str
    input_ref: str
    status: str
    progress: int
    error_message: Optional[str] = None
    result: Optional[dict[str, Any]] = None
    created_at: str
    updated_at: str


class ImportJobCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    import_job_id: str
    status: str = "queued"


class LinkedInImportBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    url: str
    target_profile_id: Optional[str] = None


class CredlyImportBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    url: Optional[str] = None
    username: Optional[str] = None
    target_profile_id: Optional[str] = None


class DeletedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool = True


# ---------------------------------------------------------------------------
# Profile serialisation helpers
# ---------------------------------------------------------------------------


_CHILD_LOADERS: tuple[tuple[str, type, str], ...] = (
    ("experiences", Experience, "display_order"),
    ("educations", Education, "display_order"),
    ("skills", Skill, "display_order"),
    ("languages", Language, "name"),
    ("projects", Project, "name"),
    ("certificates", Certificate, "name"),
    ("publications", Publication, "title"),
    ("awards", Award, "title"),
    ("volunteer", Volunteer, "organization"),
    ("recommendations", Recommendation, "recommender_name"),
    ("social_links", SocialLink, "platform"),
)


async def _hydrate_profile(db: AsyncSession, profile: Profile) -> ProfileModel:
    """Load every child collection and assemble a ProfileModel."""
    pm = ProfileModel.model_validate(profile)
    for attr, model_cls, order_col in _CHILD_LOADERS:
        stmt = select(model_cls).where(model_cls.profile_id == profile.id)
        if hasattr(model_cls, order_col):
            stmt = stmt.order_by(getattr(model_cls, order_col))
        result = await db.execute(stmt)
        rows = result.scalars().all()
        setattr(pm, attr, [r for r in rows])  # Pydantic coerces via from_attributes
    return pm


def _coerce_json_list(items: Optional[list[str]]) -> Optional[str]:
    if items is None:
        return None
    return json.dumps(items, ensure_ascii=False)


async def _replace_children(
    db: AsyncSession,
    profile_id: str,
    body: UpdateProfileRequest | CreateProfileRequest,
) -> None:
    """Replace each provided child collection wholesale.

    For PATCH semantics, only collections that are non-None in ``body`` are
    rewritten; missing collections are left untouched.
    """
    if body.experiences is not None:
        await db.execute(text("DELETE FROM experiences WHERE profile_id = :p"), {"p": profile_id})
        for idx, e in enumerate(body.experiences):
            db.add(
                Experience(
                    id=new_id(),
                    profile_id=profile_id,
                    company=e.company,
                    title=e.title,
                    employment_type=e.employment_type,
                    location=e.location,
                    location_type=e.location_type,
                    start_date=e.start_date,
                    end_date=e.end_date,
                    is_current=1 if e.is_current else 0,
                    description=e.description,
                    skills_json=_coerce_json_list(e.skills_json),
                    display_order=e.display_order or idx,
                )
            )
    if body.educations is not None:
        await db.execute(text("DELETE FROM educations WHERE profile_id = :p"), {"p": profile_id})
        for idx, ed in enumerate(body.educations):
            db.add(
                Education(
                    id=new_id(),
                    profile_id=profile_id,
                    school=ed.school,
                    degree=ed.degree,
                    field_of_study=ed.field_of_study,
                    start_date=ed.start_date,
                    end_date=ed.end_date,
                    grade=ed.grade,
                    activities=ed.activities,
                    description=ed.description,
                    display_order=ed.display_order or idx,
                )
            )
    if body.skills is not None:
        await db.execute(text("DELETE FROM skills WHERE profile_id = :p"), {"p": profile_id})
        for idx, s in enumerate(body.skills):
            db.add(
                Skill(
                    id=new_id(),
                    profile_id=profile_id,
                    name=s.name,
                    level=s.level,
                    years_experience=s.years_experience,
                    endorsements=s.endorsements or 0,
                    is_top_skill=1 if s.is_top_skill else 0,
                    display_order=s.display_order or idx,
                )
            )
    if body.languages is not None:
        await db.execute(text("DELETE FROM languages WHERE profile_id = :p"), {"p": profile_id})
        for lang in body.languages:
            db.add(
                Language(
                    id=new_id(),
                    profile_id=profile_id,
                    name=lang.name,
                    proficiency=lang.proficiency,
                )
            )
    if body.projects is not None:
        await db.execute(text("DELETE FROM projects WHERE profile_id = :p"), {"p": profile_id})
        for proj in body.projects:
            db.add(
                Project(
                    id=new_id(),
                    profile_id=profile_id,
                    name=proj.name,
                    url=proj.url,
                    start_date=proj.start_date,
                    end_date=proj.end_date,
                    description=proj.description,
                    associated_with=proj.associated_with,
                    skills_json=_coerce_json_list(proj.skills_json),
                )
            )
    if body.certificates is not None:
        await db.execute(text("DELETE FROM certificates WHERE profile_id = :p"), {"p": profile_id})
        for c in body.certificates:
            db.add(
                Certificate(
                    id=new_id(),
                    profile_id=profile_id,
                    name=c.name,
                    issuing_organization=c.issuing_organization,
                    issue_date=c.issue_date,
                    expiration_date=c.expiration_date,
                    credential_id=c.credential_id,
                    credential_url=c.credential_url,
                    badge_image_attachment_id=c.badge_image_attachment_id,
                    source=c.source,
                    credly_badge_id=c.credly_badge_id,
                    skills_json=_coerce_json_list(c.skills_json),
                    verification_status=c.verification_status or "unverified",
                )
            )
    if body.publications is not None:
        await db.execute(text("DELETE FROM publications WHERE profile_id = :p"), {"p": profile_id})
        for pub in body.publications:
            db.add(
                Publication(
                    id=new_id(),
                    profile_id=profile_id,
                    title=pub.title,
                    publisher=pub.publisher,
                    publication_date=pub.publication_date,
                    url=pub.url,
                    description=pub.description,
                    authors_json=_coerce_json_list(pub.authors_json),
                )
            )
    if body.awards is not None:
        await db.execute(text("DELETE FROM awards WHERE profile_id = :p"), {"p": profile_id})
        for a in body.awards:
            db.add(
                Award(
                    id=new_id(),
                    profile_id=profile_id,
                    title=a.title,
                    issuer=a.issuer,
                    issue_date=a.issue_date,
                    description=a.description,
                )
            )
    if body.volunteer is not None:
        await db.execute(text("DELETE FROM volunteer WHERE profile_id = :p"), {"p": profile_id})
        for v in body.volunteer:
            db.add(
                Volunteer(
                    id=new_id(),
                    profile_id=profile_id,
                    organization=v.organization,
                    role=v.role,
                    cause=v.cause,
                    start_date=v.start_date,
                    end_date=v.end_date,
                    description=v.description,
                )
            )
    if body.recommendations is not None:
        await db.execute(text("DELETE FROM recommendations WHERE profile_id = :p"), {"p": profile_id})
        for r in body.recommendations:
            db.add(
                Recommendation(
                    id=new_id(),
                    profile_id=profile_id,
                    recommender_name=r.recommender_name,
                    recommender_title=r.recommender_title,
                    relationship=r.relationship,
                    recommendation_text=r.recommendation_text,
                    received_date=r.received_date,
                )
            )
    if body.social_links is not None:
        await db.execute(text("DELETE FROM social_links WHERE profile_id = :p"), {"p": profile_id})
        for sl in body.social_links:
            db.add(
                SocialLink(
                    id=new_id(),
                    profile_id=profile_id,
                    platform=sl.platform,
                    url=sl.url,
                )
            )
    await db.flush()


async def _load_profile_for_user(
    db: AsyncSession, profile_id: str, tenant_id: str, user_id: str
) -> Profile:
    profile = await db.get(Profile, profile_id)
    if profile is None or profile.deleted_at is not None:
        raise NotFoundError("Profile not found")
    if profile.tenant_id != tenant_id or profile.owner_user_id != user_id:
        raise TenantIsolationError()
    return profile


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _enqueue_task(name: str, args: list[Any], queue: str) -> None:
    """Best-effort Celery dispatch — degrade gracefully if the worker package
    is unavailable at runtime."""
    try:
        from apps.worker.celery_app import celery_app  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover - worker not yet wired up
        return
    celery_app.send_task(name, args=args, queue=queue)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


class ProfileListEnvelope(BaseModel):
    """Frontend `lib/api.ts` expects every list endpoint to use this envelope."""

    model_config = ConfigDict(extra="ignore")
    items: list[ProfileModel]
    total: int
    page: int = 1
    page_size: int = 100


@router.get("/profiles", response_model=ProfileListEnvelope)
async def list_profiles(
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ProfileListEnvelope:
    repo = ProfileRepository(db)
    profiles = await repo.list_for_user(user.tenant_id, user.id)
    items = [await _hydrate_profile(db, p) for p in profiles]
    return ProfileListEnvelope(items=items, total=len(items))


@router.post("/profiles", response_model=ProfileModel, status_code=201)
async def create_profile(
    body: CreateProfileRequest,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ProfileModel:
    now = utc_now_iso()
    raw_json = (
        json.dumps(body.raw_source_json, ensure_ascii=False)
        if body.raw_source_json is not None
        else None
    )
    profile = Profile(
        id=new_id(),
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        label=body.label,
        is_default=1 if body.is_default else 0,
        first_name=body.first_name,
        last_name=body.last_name,
        headline=body.headline,
        pronouns=body.pronouns,
        current_position=body.current_position,
        location=body.location,
        country=body.country,
        email=str(body.email) if body.email else None,
        phone=body.phone,
        summary=body.summary,
        linkedin_url=body.linkedin_url,
        github_url=body.github_url,
        website_url=body.website_url,
        open_to_work=1 if body.open_to_work else 0,
        raw_source_json=raw_json,
        created_at=now,
        updated_at=now,
    )
    db.add(profile)
    await db.flush()

    await _replace_children(db, profile.id, body)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.create",
        target_type="profile",
        target_id=profile.id,
        metadata={"label": profile.label},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return await _hydrate_profile(db, profile)


@router.get("/profiles/{profile_id}", response_model=ProfileModel)
async def get_profile(
    profile_id: str,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ProfileModel:
    profile = await _load_profile_for_user(db, profile_id, user.tenant_id, user.id)
    return await _hydrate_profile(db, profile)


@router.patch("/profiles/{profile_id}", response_model=ProfileModel)
async def update_profile(
    profile_id: str,
    body: UpdateProfileRequest,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ProfileModel:
    profile = await _load_profile_for_user(db, profile_id, user.tenant_id, user.id)

    data = body.model_dump(exclude_unset=True)
    scalar_fields = {
        "label",
        "first_name",
        "last_name",
        "headline",
        "pronouns",
        "current_position",
        "location",
        "country",
        "phone",
        "summary",
        "linkedin_url",
        "github_url",
        "website_url",
    }
    for f in scalar_fields:
        if f in data:
            setattr(profile, f, data[f])
    if "email" in data:
        profile.email = str(data["email"]) if data["email"] else None
    if "is_default" in data:
        profile.is_default = 1 if data["is_default"] else 0
    if "open_to_work" in data:
        profile.open_to_work = 1 if data["open_to_work"] else 0
    if "raw_source_json" in data and data["raw_source_json"] is not None:
        profile.raw_source_json = json.dumps(data["raw_source_json"], ensure_ascii=False)
    profile.updated_at = utc_now_iso()

    # Replace any child collections supplied in the body.
    await _replace_children(db, profile.id, body)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.update",
        target_type="profile",
        target_id=profile.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return await _hydrate_profile(db, profile)


@router.delete("/profiles/{profile_id}", response_model=DeletedOut)
async def delete_profile(
    profile_id: str,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> DeletedOut:
    profile = await _load_profile_for_user(db, profile_id, user.tenant_id, user.id)
    now = utc_now_iso()
    profile.deleted_at = now
    profile.updated_at = now
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.delete",
        target_type="profile",
        target_id=profile.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return DeletedOut()


@router.post("/profiles/{profile_id}/duplicate", response_model=ProfileModel, status_code=201)
async def duplicate_profile(
    profile_id: str,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ProfileModel:
    src = await _load_profile_for_user(db, profile_id, user.tenant_id, user.id)
    now = utc_now_iso()
    new_profile = Profile(
        id=new_id(),
        tenant_id=src.tenant_id,
        owner_user_id=src.owner_user_id,
        label=f"{src.label} (copy)",
        is_default=0,
        first_name=src.first_name,
        last_name=src.last_name,
        headline=src.headline,
        pronouns=src.pronouns,
        current_position=src.current_position,
        location=src.location,
        country=src.country,
        email=src.email,
        phone=src.phone,
        summary=src.summary,
        profile_photo_attachment_id=src.profile_photo_attachment_id,
        banner_attachment_id=src.banner_attachment_id,
        linkedin_url=src.linkedin_url,
        github_url=src.github_url,
        website_url=src.website_url,
        open_to_work=src.open_to_work,
        raw_source_json=src.raw_source_json,
        created_at=now,
        updated_at=now,
    )
    db.add(new_profile)
    await db.flush()

    # Copy children via raw INSERT-from-SELECT to keep this fast and accurate.
    for attr, model_cls, _ in _CHILD_LOADERS:
        result = await db.execute(
            select(model_cls).where(model_cls.profile_id == src.id)
        )
        for row in result.scalars().all():
            data = {
                col.name: getattr(row, col.name)
                for col in model_cls.__table__.columns
                if col.name not in ("id", "profile_id")
            }
            db.add(model_cls(id=new_id(), profile_id=new_profile.id, **data))
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.duplicate",
        target_type="profile",
        target_id=new_profile.id,
        metadata={"source_profile_id": src.id},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return await _hydrate_profile(db, new_profile)


# ---------------------------------------------------------------------------
# Import endpoints
# ---------------------------------------------------------------------------


_MIME_TO_KIND = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "docx",
    "image/png": "image_ocr",
    "image/jpeg": "image_ocr",
    "image/jpg": "image_ocr",
    "image/webp": "image_ocr",
}


def _kind_from_filename(filename: str) -> Optional[str]:
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".docx") or name.endswith(".doc"):
        return "docx"
    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        return "image_ocr"
    return None


async def _create_import_job(
    db: AsyncSession,
    *,
    tenant_id: str,
    owner_user_id: str,
    target_profile_id: Optional[str],
    source: str,
    input_ref: str,
) -> ImportJob:
    now = utc_now_iso()
    job = ImportJob(
        id=new_id(),
        tenant_id=tenant_id,
        owner_user_id=owner_user_id,
        target_profile_id=target_profile_id,
        source=source,
        input_ref=input_ref,
        status="queued",
        progress=0,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    await db.flush()
    return job


@router.post("/profiles/import/file", response_model=ImportJobCreated, status_code=202)
async def import_profile_file(
    request: Request,
    file: UploadFile = File(...),
    target_profile_id: Optional[str] = Form(default=None),
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ImportJobCreated:
    """Accept a CV file (pdf/docx/image), persist it as an attachment and
    enqueue a profile-import Celery job."""
    if not file.filename:
        raise ValidationFailedError("Filename is required")

    kind = _MIME_TO_KIND.get((file.content_type or "").lower()) or _kind_from_filename(
        file.filename
    )
    if kind is None:
        raise ValidationFailedError("Unsupported file type. Accepts pdf/docx/image.")

    settings = get_settings()
    now = datetime.now(timezone.utc)
    attachment_root = Path(settings.attachment_dir).resolve()
    dest_dir = (
        attachment_root
        / user.tenant_id
        / f"{now.year:04d}"
        / f"{now.month:02d}"
    )
    dest_dir.mkdir(parents=True, exist_ok=True)

    ulid = new_id()
    safe_filename = Path(file.filename).name
    dest_path = dest_dir / f"{ulid}-{safe_filename}"

    sha = hashlib.sha256()
    size = 0
    with dest_path.open("wb") as out:
        while True:
            chunk = await file.read(64 * 1024)
            if not chunk:
                break
            sha.update(chunk)
            size += len(chunk)
            out.write(chunk)
    await file.close()

    attachment = Attachment(
        id=new_id(),
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        kind="cv_source",
        filename=safe_filename,
        mime_type=file.content_type,
        size_bytes=size,
        storage_path=str(dest_path),
        sha256=sha.hexdigest(),
        created_at=utc_now_iso(),
    )
    db.add(attachment)
    await db.flush()

    job = await _create_import_job(
        db,
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        target_profile_id=target_profile_id,
        source=kind,
        input_ref=attachment.id,
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.import.file",
        target_type="import_job",
        target_id=job.id,
        metadata={
            "attachment_id": attachment.id,
            "kind": kind,
            "filename": safe_filename,
        },
        ip=ip,
        ua=ua,
    )
    await db.commit()

    _enqueue_task(
        "apps.worker.tasks.profile_import.run_import",
        [job.id],
        "default",
    )
    return ImportJobCreated(import_job_id=job.id)


@router.post("/profiles/import/linkedin", response_model=ImportJobCreated, status_code=202)
async def import_profile_linkedin(
    body: LinkedInImportBody,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ImportJobCreated:
    if not body.url or "linkedin." not in body.url.lower():
        raise ValidationFailedError("A LinkedIn profile URL is required")

    job = await _create_import_job(
        db,
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        target_profile_id=body.target_profile_id,
        source="linkedin_url",
        input_ref=body.url,
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.import.linkedin",
        target_type="import_job",
        target_id=job.id,
        metadata={"url": body.url},
        ip=ip,
        ua=ua,
    )
    await db.commit()

    _enqueue_task(
        "apps.worker.tasks.profile_import.run_import",
        [job.id],
        "default",
    )
    return ImportJobCreated(import_job_id=job.id)


@router.post("/profiles/import/credly", response_model=ImportJobCreated, status_code=202)
async def import_profile_credly(
    body: CredlyImportBody,
    request: Request,
    user=Depends(require_permission("profile.manage")),
    db: AsyncSession = Depends(get_db),
) -> ImportJobCreated:
    ref = body.url or body.username
    if not ref:
        raise ValidationFailedError("A Credly profile URL or username is required")

    job = await _create_import_job(
        db,
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        target_profile_id=body.target_profile_id,
        source="credly",
        input_ref=ref,
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="profile.import.credly",
        target_type="import_job",
        target_id=job.id,
        metadata={"input_ref": ref},
        ip=ip,
        ua=ua,
    )
    await db.commit()

    _enqueue_task(
        "apps.worker.tasks.profile_import.run_import",
        [job.id],
        "default",
    )
    return ImportJobCreated(import_job_id=job.id)


@router.get("/import-jobs/{job_id}", response_model=ImportJobOut)
async def get_import_job(
    job_id: str,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportJobOut:
    job = await db.get(ImportJob, job_id)
    if job is None:
        raise NotFoundError("Import job not found")
    if job.tenant_id != user.tenant_id:
        raise TenantIsolationError()
    try:
        result = json.loads(job.result_json) if job.result_json else None
    except (TypeError, ValueError):
        result = None
    return ImportJobOut(
        id=job.id,
        tenant_id=job.tenant_id,
        owner_user_id=job.owner_user_id,
        target_profile_id=job.target_profile_id,
        source=job.source,
        input_ref=job.input_ref,
        status=job.status,
        progress=job.progress,
        error_message=job.error_message,
        result=result,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )
