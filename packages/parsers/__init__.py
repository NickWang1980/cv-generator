from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from packages.common.logging import get_logger
from packages.llm.base import Message

if TYPE_CHECKING:
    from packages.llm.gateway import LLMGateway

logger = get_logger(__name__)

# -- Canonical empty profile shape (mirrors PRD §5.3) -----------------------
EMPTY_PROFILE: dict[str, Any] = {
    "profile": {
        "label": None,
        "first_name": None,
        "last_name": None,
        "headline": None,
        "pronouns": None,
        "current_position": None,
        "location": None,
        "country": None,
        "email": None,
        "phone": None,
        "summary": None,
        "linkedin_url": None,
        "github_url": None,
        "website_url": None,
        "open_to_work": False,
    },
    "experiences": [],
    "educations": [],
    "skills": [],
    "languages": [],
    "projects": [],
    "certificates": [],
    "publications": [],
    "awards": [],
    "volunteer": [],
    "social_links": [],
}

# -- Section heading regex --------------------------------------------------
# Case-insensitive; matches a heading line on its own (allowing trailing
# colons, whitespace, surrounding punctuation).
_SECTION_HEADINGS = [
    "summary",
    "about",
    "profile",
    "objective",
    "experience",
    "work experience",
    "work history",
    "employment",
    "professional experience",
    "education",
    "academic background",
    "skills",
    "technical skills",
    "core competencies",
    "certifications",
    "certificates",
    "licenses",
    "projects",
    "selected projects",
    "languages",
    "awards",
    "honors",
    "achievements",
    "publications",
    "volunteer",
    "volunteering",
    "interests",
    "references",
]

_HEADING_PATTERN = re.compile(
    r"^\s*(?P<title>"
    + "|".join(re.escape(h) for h in _SECTION_HEADINGS)
    + r")\s*[:\-—–]?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def split_sections(raw_text: str) -> dict[str, list[str]]:
    """Split raw CV text into a `{section_title_lower: [paragraphs]}` map.

    A "paragraph" here is a non-empty line or contiguous block separated by
    blank lines. Text appearing before any recognised heading is collected
    under the synthetic key `"_preamble"`.
    """
    sections: dict[str, list[str]] = {"_preamble": []}
    matches = list(_HEADING_PATTERN.finditer(raw_text))

    if not matches:
        sections["_preamble"] = _split_paragraphs(raw_text)
        return sections

    # Preamble = text before first heading.
    first_start = matches[0].start()
    preamble = raw_text[:first_start]
    if preamble.strip():
        sections["_preamble"] = _split_paragraphs(preamble)

    for idx, m in enumerate(matches):
        title = m.group("title").strip().lower()
        body_start = m.end()
        body_end = (
            matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)
        )
        body = raw_text[body_start:body_end]
        sections.setdefault(title, []).extend(_split_paragraphs(body))

    return sections


def _split_paragraphs(block: str) -> list[str]:
    parts: list[str] = []
    for chunk in re.split(r"\n\s*\n", block):
        cleaned = chunk.strip()
        if cleaned:
            parts.append(cleaned)
    return parts


# -- Prompt loading ---------------------------------------------------------
_PROMPT_PATH = Path(__file__).resolve().parent / "section_classifier_prompt.md"


def _load_prompt() -> tuple[str, str]:
    """Return `(system_text, user_template)` parsed from the versioned prompt.

    The prompt file uses `## SYSTEM` and `## USER` headings.
    """
    text = _PROMPT_PATH.read_text(encoding="utf-8")
    # naive split
    system_marker = "## SYSTEM"
    user_marker = "## USER"
    if system_marker not in text or user_marker not in text:
        raise RuntimeError(
            f"section_classifier_prompt.md missing required headings: {_PROMPT_PATH}"
        )
    after_system = text.split(system_marker, 1)[1]
    system_text, user_block = after_system.split(user_marker, 1)
    return system_text.strip(), user_block.strip()


# -- LLM classifier helper --------------------------------------------------
async def classify_with_llm(
    raw_text: str,
    sections: dict[str, list[str]],
    gateway: "LLMGateway | None",
    *,
    model: str | None = None,
) -> dict[str, Any]:
    """Convert raw CV text into the canonical profile dict.

    Pipeline:
      1. Always run :func:`heuristic_classify` for a deterministic baseline
         (LinkedIn-PDF aware regex extraction of contact info, summary,
         languages, skills, certifications, experiences, education).
      2. If ``gateway`` is supplied, call the LLM to refine that baseline,
         overlaying its richer parse on top of the heuristic result.
      3. If the LLM call or its JSON output fails, fall back to the
         heuristic baseline (NOT a raw-text dump into summary).
    """
    from packages.parsers.heuristics import heuristic_classify

    baseline = heuristic_classify(raw_text, sections)

    if gateway is None:
        logger.info(
            "parsers.heuristic_only",
            languages=len(baseline.get("languages", [])),
            skills=len(baseline.get("skills", [])),
            certs=len(baseline.get("certificates", [])),
            experiences=len(baseline.get("experiences", [])),
            educations=len(baseline.get("educations", [])),
        )
        return baseline

    system_text, user_template = _load_prompt()
    user_text = user_template.replace("{{raw_text}}", raw_text)

    messages = [
        Message(role="system", content=system_text),
        Message(role="user", content=user_text),
    ]

    chat_kwargs: dict[str, Any] = {"temperature": 0.1, "max_tokens": 8192}
    if model is not None:
        chat_kwargs["model"] = model

    try:
        response = await gateway.chat(messages, **chat_kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.exception("parsers.llm_call_failed", error=str(exc))
        return baseline

    text = getattr(response, "text", "") or ""
    parsed = _parse_strict_json(text)
    if parsed is None:
        logger.warning(
            "parsers.llm_invalid_json",
            head=text[:200],
            section_count=len(sections),
        )
        return baseline

    return _merge_overlay(baseline, _merge_with_empty(parsed))


def _merge_overlay(baseline: dict[str, Any], richer: dict[str, Any]) -> dict[str, Any]:
    """Layer ``richer`` (LLM output) on top of the heuristic ``baseline``.

    Per-field rules:
      - Profile scalar fields: prefer the richer value if non-empty, else keep
        the baseline.
      - Child collections (experiences, educations, ...): if the richer list
        is non-empty, use it; otherwise keep the baseline's. This avoids the
        LLM accidentally wiping deterministic extractions.
    """
    out = baseline
    rich_profile = richer.get("profile") or {}
    for k, v in rich_profile.items():
        if v in (None, ""):
            continue
        out["profile"][k] = v
    for key in list(out.keys()):
        if key == "profile":
            continue
        rich_val = richer.get(key)
        if isinstance(rich_val, list) and len(rich_val) > 0:
            out[key] = rich_val
    return out


def _parse_strict_json(text: str) -> dict[str, Any] | None:
    """Try to parse the LLM output as JSON, stripping accidental code fences."""
    candidate = text.strip()
    if candidate.startswith("```"):
        # remove first fence line and trailing fence
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()

    try:
        result = json.loads(candidate)
    except json.JSONDecodeError:
        # Try to locate the outermost {...} block.
        match = re.search(r"\{.*\}", candidate, re.DOTALL)
        if not match:
            return None
        try:
            result = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    if not isinstance(result, dict):
        return None
    return result


def _clone_empty() -> dict[str, Any]:
    import copy

    return copy.deepcopy(EMPTY_PROFILE)


def _merge_with_empty(parsed: dict[str, Any]) -> dict[str, Any]:
    """Make sure every top-level key from EMPTY_PROFILE is present."""
    merged = _clone_empty()
    if "profile" in parsed and isinstance(parsed["profile"], dict):
        merged["profile"].update(
            {k: v for k, v in parsed["profile"].items() if k in merged["profile"]}
        )
    for key in merged:
        if key == "profile":
            continue
        val = parsed.get(key)
        if isinstance(val, list):
            merged[key] = val
    return merged


# -- Dispatcher -------------------------------------------------------------
async def parse_profile_file(
    path: str,
    kind: str,
    *,
    gateway: "LLMGateway | None" = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Dispatch a profile source file to its parser by `kind`.

    `kind` ∈ {'pdf', 'docx', 'image_ocr'}.
    """
    kind_lower = (kind or "").lower()
    if kind_lower == "pdf":
        from packages.parsers.pdf_parser import parse_pdf

        return await parse_pdf(path, gateway=gateway, model=model)
    if kind_lower == "docx":
        from packages.parsers.docx_parser import parse_docx

        return await parse_docx(path, gateway=gateway, model=model)
    if kind_lower in {"image_ocr", "image"}:
        from packages.parsers.image_parser import parse_image

        return await parse_image(path, gateway=gateway, model=model)
    raise ValueError(f"unsupported parser kind: {kind!r}")


__all__ = [
    "EMPTY_PROFILE",
    "classify_with_llm",
    "parse_profile_file",
    "split_sections",
]
