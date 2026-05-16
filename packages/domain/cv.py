"""LLM response DTOs for CV/match/form-fill/key-skills prompts.

These mirror the strict JSON schemas declared in
``packages/llm/prompts/*_v1.md`` so that the LLM gateway, API layer, and
rendering layer all parse / emit the same shape. The gateway is expected to
re-export these names so call sites can do either:

>>> from packages.domain.cv import CVGenerationResult
>>> from packages.llm.gateway import CVGenerationResult  # alias

Both forms point at the same Pydantic model defined here.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, conint

_STRICT = ConfigDict(
    str_strip_whitespace=True,
    extra="ignore",
    populate_by_name=True,
)


# ---------------------------------------------------------------------------
# CV generation prompt (cv_generate_v1.md)
# ---------------------------------------------------------------------------


class CVItem(BaseModel):
    """One bullet-styled item inside a CV section (Experience, Education, ...)."""

    model_config = _STRICT

    title: str
    company: str = ""
    dates: str = ""
    bullets: list[str] = Field(default_factory=list)


class CVSection(BaseModel):
    """A named section block in the generated CV."""

    model_config = _STRICT

    heading: str
    items: list[CVItem] = Field(default_factory=list)


class CVGenerationResult(BaseModel):
    """Strict response shape from the cv_generate_v1 prompt.

    Mirrors the JSON schema in ``packages/llm/prompts/cv_generate_v1.md``:
    a top-level object with exactly ``summary``, ``sections``, ``cv_html``.
    """

    model_config = _STRICT

    summary: str
    sections: list[CVSection]
    cv_html: str


# ---------------------------------------------------------------------------
# Match score prompt (match_score_v1.md)
# ---------------------------------------------------------------------------


_Score = conint(ge=0, le=100)


class MatchScoreDimensions(BaseModel):
    """Per-dimension match scores (each 0-100). See PRD §F3.5."""

    model_config = _STRICT

    skills: _Score          # type: ignore[valid-type]
    title: _Score           # type: ignore[valid-type]
    seniority: _Score       # type: ignore[valid-type]
    location: _Score        # type: ignore[valid-type]
    education: _Score       # type: ignore[valid-type]


class MatchScoreResult(BaseModel):
    """Strict response shape from the match_score_v1 prompt.

    Mirrors the JSON schema in ``packages/llm/prompts/match_score_v1.md``:
    aggregate ``score`` (weighted blend of dimensions), per-dimension
    breakdown, and a short prose ``explanation``.
    """

    model_config = _STRICT

    score: _Score                                # type: ignore[valid-type]
    dimensions: MatchScoreDimensions
    explanation: str


# ---------------------------------------------------------------------------
# Form-fill prompt (form_fill_v1) — RPA-assisted auto-apply
# ---------------------------------------------------------------------------


class FormFillField(BaseModel):
    """One field/value pair for an application form."""

    model_config = _STRICT

    selector: Optional[str] = None
    label: Optional[str] = None
    field_type: Optional[str] = None  # 'text' | 'textarea' | 'select' | 'radio' | 'checkbox' | 'file'
    value: Any = None
    confidence: Optional[float] = None


class FormFillResult(BaseModel):
    """Strict response shape from the form_fill_v1 prompt.

    Used by the auto-apply RPA flow to map JD-specific application form
    questions to candidate-profile values. ``unmapped`` enumerates fields
    the LLM declined to answer (the UI surfaces these to the user).
    """

    model_config = _STRICT

    fields: list[FormFillField] = Field(default_factory=list)
    unmapped: list[str] = Field(default_factory=list)
    cover_letter: Optional[str] = None
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Key-skills extraction prompt (key_skills_v1)
# ---------------------------------------------------------------------------


class KeySkillEntry(BaseModel):
    """A single weighted skill extracted from a JD."""

    model_config = _STRICT

    name: str
    importance: Optional[float] = None  # 0..1
    category: Optional[str] = None       # e.g. 'technical', 'soft', 'tool'


class KeySkillsResult(BaseModel):
    """Strict response shape from the key_skills_v1 prompt.

    Returned by the JD-analysis step that populates
    ``search_results.key_skills_json`` and feeds the match-score prompt.
    """

    model_config = _STRICT

    skills: list[KeySkillEntry] = Field(default_factory=list)
    seniority_hint: Optional[str] = None
    required_years: Optional[float] = None
