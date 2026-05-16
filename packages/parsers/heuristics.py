"""Deterministic LinkedIn-style PDF text → structured profile fields.

Runs as a baseline before any optional LLM enrichment. Designed for the
common case: a PDF exported from LinkedIn ("Save to PDF" → "Save as PDF"
under contact, or the official LinkedIn-resume export). Falls back
gracefully to partial extraction on other CV layouts.

Output shape mirrors :data:`packages.parsers.EMPTY_PROFILE`.
"""
from __future__ import annotations

import re
from typing import Any

from packages.common.logging import get_logger

logger = get_logger(__name__)


# ----------------------------------------------------------------------------
# Patterns
# ----------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
# Accepts intl prefixes, dashes, dots, spaces; 6-15 digits is the loose ITU range.
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s.\-()]{5,18}\d)")
_LINKEDIN_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9\-_/%]+",
    re.IGNORECASE,
)
_GITHUB_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/[a-zA-Z0-9\-_]+",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s)]+", re.IGNORECASE)

# Date ranges like "March 2023 - Present (3 years 2 months)" or "2018 - 2021"
_DATE_RANGE_RE = re.compile(
    r"(?P<start>(?:[A-Za-z]+\s+)?\d{4})\s*[-–—]\s*(?P<end>Present|Current|(?:[A-Za-z]+\s+)?\d{4})"
    r"(?:\s*\((?P<duration>[^)]+)\))?",
    re.IGNORECASE,
)

# "X years Y months" duration without preceding range — used to detect lines
# that are duration-only continuations.
_DURATION_ONLY_RE = re.compile(
    r"^\s*\(?\d+\s+(?:year|yr)s?(?:\s+\d+\s+(?:month|mo)s?)?\)?\s*$",
    re.IGNORECASE,
)

# LinkedIn proficiency labels → backend's enum values.
_LANG_PROFICIENCY_MAP = {
    "elementary": "elementary",
    "elementary proficiency": "elementary",
    "limited working": "limited_working",
    "limited working proficiency": "limited_working",
    "professional working": "professional_working",
    "professional working proficiency": "professional_working",
    "full professional": "full_professional",
    "full professional proficiency": "full_professional",
    "native": "native_or_bilingual",
    "native or bilingual": "native_or_bilingual",
    "bilingual": "native_or_bilingual",
}

# Section titles seen in LinkedIn exports we want to special-case.
_KNOWN_SECTION_KEYS = {
    "summary",
    "about",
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
    "top skills",
    "languages",
    "certifications",
    "certificates",
    "licenses",
    "projects",
    "publications",
    "awards",
    "honors",
    "achievements",
    "volunteer",
    "volunteering",
}


# ----------------------------------------------------------------------------
# Top-level
# ----------------------------------------------------------------------------


def heuristic_classify(
    raw_text: str, sections: dict[str, list[str]]
) -> dict[str, Any]:
    """Return a partially-populated profile dict using regex-only logic."""
    from packages.parsers import _clone_empty  # avoid cyclic at import time

    out = _clone_empty()
    profile = out["profile"]

    # 1) Contact block (name, phone, email, linkedin, location, headline)
    contact = _extract_contact_block(sections.get("_preamble", []), raw_text)
    profile.update({k: v for k, v in contact.items() if v is not None})

    # 1a) LinkedIn-PDF specific: the right-column header (Name / Headline /
    # Location) often lands inside the *previous* section (Certifications or
    # similar) because column flattening puts that block between the last
    # sidebar item and the "Summary" heading. Sweep the lines directly
    # preceding any "summary"/"about" heading and re-derive missing fields.
    if not (profile.get("first_name") and profile.get("headline")):
        rc = _right_column_header_from_raw(raw_text)
        for k, v in rc.items():
            if v and not profile.get(k):
                profile[k] = v

    # 2) Summary
    summary_text = _join_paragraphs(sections.get("summary", []))
    if not summary_text:
        # Some LinkedIn exports use "About" as the section title.
        summary_text = _join_paragraphs(sections.get("about", []))
    if summary_text:
        profile["summary"] = summary_text

    # 3) Languages
    lang_section = sections.get("languages", [])
    out["languages"] = _extract_languages(lang_section)

    # 4) Skills — LinkedIn exports inline "Top Skills" mid-preamble; also
    # check standard skills sections.
    skills: list[dict[str, Any]] = []
    skills.extend(_extract_top_skills(sections.get("_preamble", [])))
    for key in ("skills", "technical skills", "core competencies", "top skills"):
        if key in sections:
            skills.extend(_extract_plain_list_as_skills(sections[key]))
    out["skills"] = _dedupe_named(skills)

    # 5) Certifications — drop the user's own name if it leaked in from the
    # right-column header bleed.
    cert_section = (
        sections.get("certifications")
        or sections.get("certificates")
        or sections.get("licenses")
        or []
    )
    certs = _extract_certifications(cert_section)
    full_name = " ".join(
        x for x in (profile.get("first_name"), profile.get("last_name")) if x
    ).strip()
    if full_name:
        certs = [c for c in certs if c.get("name", "").strip() != full_name]
    out["certificates"] = certs

    # 6) Experiences — best-effort
    out["experiences"] = _extract_experiences(sections.get("experience", []))
    if not out["experiences"]:
        for alt in ("work experience", "work history", "employment", "professional experience"):
            if alt in sections:
                out["experiences"] = _extract_experiences(sections[alt])
                break

    # 7) Education
    out["educations"] = _extract_educations(sections.get("education", []))

    # 8) Social links (linkedin already on profile; also collect github/site)
    out["social_links"] = _extract_social_links(profile, raw_text)

    # Headline → also seed current_position if we can detect it
    if profile.get("headline") and not profile.get("current_position"):
        # LinkedIn headlines are typically "Title at Company" or piped lists;
        # we deliberately leave current_position empty unless experiences[0] resolves it.
        pass
    if out["experiences"] and not profile.get("current_position"):
        first = out["experiences"][0]
        title = first.get("title") or ""
        company = first.get("company") or ""
        if title and company:
            profile["current_position"] = f"{title} at {company}".strip()
        elif title:
            profile["current_position"] = title

    return out


# ----------------------------------------------------------------------------
# Contact block
# ----------------------------------------------------------------------------


def _extract_contact_block(
    preamble_paragraphs: list[str], raw_text: str
) -> dict[str, Any]:
    """Pull name / phone / email / linkedin / location / headline.

    LinkedIn 2-column PDF layout (after column-aware extraction):

        Left column (sidebar):       Right column (main):
        ─────────────────────        ────────────────────
        Contact                      Nicholas Wang
        87530653 (Mobile)            IBM Champion | Lead of …
        nick@example.com             Singapore
        www.linkedin.com/in/slug     Summary
        Top Skills                   <body>
        …

    The two columns appear as separate paragraphs after the column split. We
    pull email/phone/url from anywhere in the raw text (robust to layout),
    and the name/headline/location from the right-column-style paragraph
    (the one without contact metadata).
    """
    info: dict[str, Any] = {
        "first_name": None,
        "last_name": None,
        "headline": None,
        "email": None,
        "phone": None,
        "linkedin_url": None,
        "github_url": None,
        "website_url": None,
        "location": None,
        "country": None,
    }

    # 1) Robust whole-text extractors for contact metadata
    if (m := _EMAIL_RE.search(raw_text)) is not None:
        info["email"] = m.group(0)

    # LinkedIn URLs in LinkedIn-PDF exports often wrap mid-slug across two
    # lines (e.g. "linkedin.com/in/nicholas-\nwang-ying"). Reassemble by
    # stripping all whitespace before the regex search.
    flat = re.sub(r"\s+", "", raw_text)
    if (m := _LINKEDIN_RE.search(flat)) is not None:
        url = m.group(0)
        # Cut at "(LinkedIn)" caption suffix if present.
        url = re.split(r"\(linkedin\)", url, flags=re.IGNORECASE)[0]
        if not url.startswith("http"):
            url = "https://" + url
        info["linkedin_url"] = url.rstrip("-/")

    if (m := _GITHUB_RE.search(raw_text)) is not None:
        url = m.group(0)
        if not url.startswith("http"):
            url = "https://" + url
        info["github_url"] = url

    # Phone — search anywhere on its own line that isn't an email/URL
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or "@" in line or "://" in line or "linkedin.com" in line.lower():
            continue
        m = _PHONE_RE.search(line)
        if m and len(re.sub(r"\D", "", m.group(0))) >= 7:
            # Avoid matching years like "2023" — require either a paren tag
            # or a min length of 8 digits.
            digits_only = re.sub(r"\D", "", m.group(0))
            has_tag = bool(re.search(r"\((mobile|phone|tel|cell)\)", line, re.I))
            if has_tag or len(digits_only) >= 8:
                info["phone"] = m.group(0).strip()
                break

    # 2) Right-column derived fields (name, headline, location).
    #
    # The preamble (after column-aware extraction) contains several
    # paragraphs. Sidebar paragraphs contain contact metadata (email/phone/
    # URL) or start with a sidebar section heading like "Top Skills"; the
    # name/headline/location lives in the *main-column* paragraph, which
    # has none of those.
    def _is_sidebar(para: str) -> bool:
        upper = para.lower()
        if (
            _EMAIL_RE.search(para)
            or _URL_RE.search(para)
            or "linkedin.com" in upper
            or "github.com" in upper
        ):
            return True
        for ln in para.splitlines():
            stripped = ln.strip().lower().rstrip(":")
            if not stripped:
                continue
            if stripped in _KNOWN_SECTION_KEYS or stripped == "contact":
                return True
            # First non-empty line decides; don't keep scanning further.
            break
        return False

    candidates: list[str] = []
    for para in preamble_paragraphs:
        if _is_sidebar(para):
            continue
        for ln in para.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            low = ln.lower().rstrip(":")
            if low in _KNOWN_SECTION_KEYS or low == "contact":
                continue
            candidates.append(ln)

    # Find the name — the first "looks_like_name" candidate.
    name_idx: int | None = None
    for i, ln in enumerate(candidates):
        if _looks_like_name(ln):
            name_idx = i
            parts = ln.split()
            info["first_name"] = parts[0]
            if len(parts) >= 2:
                info["last_name"] = " ".join(parts[1:])
            break

    # Headline — the line(s) right after the name; collect until we hit a
    # short location-shaped line or run out of candidates.
    if name_idx is not None:
        headline_parts: list[str] = []
        loc_candidate: str | None = None
        for ln in candidates[name_idx + 1 : name_idx + 6]:
            # If we hit a section-heading-shaped sidebar leftover, stop.
            if ln.lower().rstrip(":") in _KNOWN_SECTION_KEYS:
                break
            # If it looks like a clean short location and we already have
            # some headline text, treat this as the location and stop.
            if headline_parts and _looks_like_location(ln) and not re.search(r"[|/]", ln):
                loc_candidate = ln
                break
            # If it's another name-shaped line (unlikely but happens with
            # repeated headers), stop.
            if _looks_like_name(ln) and not re.search(r"[|/]", ln):
                break
            headline_parts.append(ln)
        if headline_parts:
            # If the last piece is the location (no pipes / commas), pop it.
            if loc_candidate is None and headline_parts:
                last = headline_parts[-1]
                if _looks_like_location(last) and not re.search(r"[|/]", last):
                    loc_candidate = headline_parts.pop()
            info["headline"] = re.sub(r"\s+", " ", " ".join(headline_parts)).strip() or None
        if loc_candidate:
            info["location"] = loc_candidate
            if "," in loc_candidate:
                info["country"] = loc_candidate.rsplit(",", 1)[-1].strip() or None

    return info


def _looks_like_name(line: str) -> bool:
    """Heuristic: 2-5 words, mostly capitalized, no digits/@/URL fragments."""
    if not line or any(ch in line for ch in ("@", "/", "(", ")")):
        return False
    if any(ch.isdigit() for ch in line):
        return False
    words = line.split()
    if not (1 <= len(words) <= 5):
        return False
    cap = sum(1 for w in words if w[:1].isupper())
    return cap >= max(1, len(words) - 1)


def _extract_headline(lines: list[str]) -> str | None:
    """Headline often spans 1-3 lines after the email/phone, before the LinkedIn URL.

    We collect non-name, non-contact, non-URL lines and join them.
    """
    candidates: list[str] = []
    for ln in lines:
        if "@" in ln:
            # Drop the email but keep any trailing words on the same line.
            after = _EMAIL_RE.sub("", ln).strip()
            if after:
                candidates.append(after)
            continue
        if _LINKEDIN_RE.search(ln) or _GITHUB_RE.search(ln) or _URL_RE.search(ln):
            continue
        if _PHONE_RE.search(ln) and len(re.sub(r"\D", "", ln)) >= 7:
            continue
        if _looks_like_name(ln) and not re.search(r"[|/]", ln):
            # Pure name line — skip.
            continue
        # Looks like content.
        if ln and len(ln) <= 200:
            candidates.append(ln)
    if not candidates:
        return None
    # Take the first 1-2 — LinkedIn headlines are typically pipe-separated.
    head = " ".join(candidates[:3]).strip()
    head = re.sub(r"\s+", " ", head)
    return head[:300] or None


def _extract_location(lines: list[str]) -> str | None:
    """The contact block's location is usually the last clean short line.

    Single token or "City, Country" without digits.
    """
    for ln in reversed(lines):
        if "@" in ln or "linkedin.com" in ln.lower() or "github.com" in ln.lower():
            continue
        if any(ch.isdigit() for ch in ln):
            continue
        if 2 <= len(ln) <= 80 and not _looks_like_name(ln):
            return ln
    return None


# ----------------------------------------------------------------------------
# Languages
# ----------------------------------------------------------------------------


def _extract_languages(paragraphs: list[str]) -> list[dict[str, Any]]:
    """Each line: "Name (Proficiency)" or just "Name"."""
    out: list[dict[str, Any]] = []
    for para in paragraphs:
        for ln in para.splitlines():
            ln = ln.strip()
            if not ln:
                continue
            m = re.match(r"^(?P<name>[^()]+?)\s*\((?P<prof>[^)]+)\)\s*$", ln)
            if m:
                name = m.group("name").strip()
                prof_raw = m.group("prof").strip().lower()
                prof = _LANG_PROFICIENCY_MAP.get(prof_raw)
                if not prof:
                    # Trim "proficiency" suffix and retry.
                    prof_raw_trim = re.sub(r"\s*proficiency$", "", prof_raw)
                    prof = _LANG_PROFICIENCY_MAP.get(prof_raw_trim)
                out.append({"name": name, "proficiency": prof})
            else:
                # Plain name only.
                if 2 <= len(ln) <= 40:
                    out.append({"name": ln, "proficiency": None})
    return out


# ----------------------------------------------------------------------------
# Skills
# ----------------------------------------------------------------------------


def _extract_top_skills(preamble_paragraphs: list[str]) -> list[dict[str, Any]]:
    """LinkedIn export has a 'Top Skills' inline block (3-5 items) in the sidebar.

    Heuristic: find the line "Top Skills" and grab the next 3-6 short lines,
    merging "(ODM)"-style parenthetical continuations into the prior skill.
    """
    blob = "\n".join(preamble_paragraphs)
    m = re.search(r"^\s*Top Skills\s*$", blob, re.MULTILINE | re.IGNORECASE)
    if not m:
        return []
    tail = blob[m.end():]
    skills: list[dict[str, Any]] = []
    for ln in tail.splitlines():
        ln = ln.strip()
        if not ln:
            if skills:  # stop at first blank after we started collecting
                break
            continue
        if ln.lower() in _KNOWN_SECTION_KEYS:
            break
        if len(ln) > 80 or ln.endswith(".") or ln.endswith(","):
            break
        # Skip lines that look like wrapped abbreviations — typically a
        # parenthetical continuation of the previous skill ("(ODM)" after
        # "IBM Operational Decision Manager"). Merge into the prior name.
        if ln.startswith("(") and ln.endswith(")") and skills:
            skills[-1]["name"] = f'{skills[-1]["name"]} {ln}'.strip()
            continue
        skills.append({"name": ln, "is_top_skill": 1, "display_order": len(skills)})
        if len(skills) >= 6:
            break
    return skills


def _extract_plain_list_as_skills(paragraphs: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for para in paragraphs:
        for ln in para.splitlines():
            ln = re.sub(r"^\s*[•\-*•]\s*", "", ln).strip()
            if not ln or len(ln) > 80:
                continue
            # Skip lines that look like sentences.
            if ln.endswith(".") and len(ln.split()) > 6:
                continue
            out.append({"name": ln, "display_order": len(out)})
    return out


def _dedupe_named(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for it in items:
        name = (it.get("name") or "").strip()
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        it["name"] = name
        out.append(it)
    return out


# ----------------------------------------------------------------------------
# Certifications
# ----------------------------------------------------------------------------


def _extract_certifications(paragraphs: list[str]) -> list[dict[str, Any]]:
    """Each line is the cert name; issuer often not listed in LinkedIn PDF.

    LinkedIn wraps long cert names across multiple lines in the sidebar.
    Lines that don't look like standalone names (e.g. trailing words like
    "Advanced", "Sales Intermediate") are merged into the prior entry when
    they're noticeably shorter and don't start with a capital letter / a
    known acronym pattern.

    Stops at the first line that looks like main-column content (a piped
    headline / a clean "First Last" name / a known section heading) — this
    happens when the right column of the LinkedIn PDF bleeds into the
    section after a blank line.
    """
    out: list[dict[str, Any]] = []
    stop = False
    for para in paragraphs:
        if stop:
            break
        for ln in para.splitlines():
            ln = re.sub(r"^\s*[•\-*•]\s*", "", ln).strip()
            if not ln or len(ln) > 200:
                continue
            # Stop on right-column bleed markers: piped headline syntax or a
            # recognised section heading. (We don't stop on bare name-shaped
            # lines because many cert names are capitalized phrases.)
            if "|" in ln or ln.lower().rstrip(":") in _KNOWN_SECTION_KEYS:
                stop = True
                break
            if ln.lower() in _KNOWN_SECTION_KEYS:
                continue
            url_match = _URL_RE.search(ln)
            cred_url = url_match.group(0) if url_match else None
            name = _URL_RE.sub("", ln).strip().rstrip("|").strip() or ln
            # Continuation heuristic: a single trailing word that looks like
            # a tier marker ("Advanced", "Intermediate", "Beginner", "Pro",
            # "Foundation"). Merge into the previous cert.
            CONTINUATION_TOKENS = {
                "advanced",
                "intermediate",
                "beginner",
                "pro",
                "professional",
                "foundation",
                "expert",
                "associate",
                "specialist",
            }
            if (
                out
                and " " not in name
                and name.lower() in CONTINUATION_TOKENS
            ):
                out[-1]["name"] = f"{out[-1]['name']} {name}".strip()
                continue
            out.append(
                {
                    "name": name,
                    "issuing_organization": "",
                    "credential_url": cred_url,
                    "source": "pdf",
                }
            )
    return out


# ----------------------------------------------------------------------------
# Experiences
# ----------------------------------------------------------------------------


def _extract_experiences(paragraphs: list[str]) -> list[dict[str, Any]]:
    """LinkedIn experience block format (per role):

        <Company>
        <Title>
        <Date range>  (e.g. "March 2023 - Present (3 years 2 months)")
        <Location>
        <Description (multi-line)>

    Multiple roles at the same company appear with the company once and
    multiple title/date/description blocks under it. This parser handles the
    one-role-per-company case; same-company stacks fall through as separate
    entries (still valid, just duplicates the company name).
    """
    blob = "\n".join(p for p in paragraphs)
    lines = [ln.strip() for ln in blob.splitlines() if ln.strip()]
    if not lines:
        return []

    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    description_buf: list[str] = []

    def _flush() -> None:
        nonlocal current
        if current is None:
            return
        if description_buf:
            current["description"] = "\n".join(description_buf).strip() or None
        # Final cleanup: title or company required to keep an entry.
        if current.get("company") or current.get("title"):
            current.setdefault("title", "")
            current.setdefault("company", "")
            current["display_order"] = len(out)
            out.append(current)
        current = None

    idx = 0
    while idx < len(lines):
        line = lines[idx]

        # A line that contains a date range is a strong "new role" signal —
        # what came just before is the title, and before that the company.
        date_match = _DATE_RANGE_RE.search(line)
        if date_match and not _DURATION_ONLY_RE.match(line):
            # Treat the prior block as (company, title) for this date.
            if current is not None:
                _flush()
                description_buf = []

            # Two lines before the date line (typical LinkedIn layout):
            #   company
            #   title
            company = ""
            title = ""
            if idx - 2 >= 0:
                company = lines[idx - 2]
                title = lines[idx - 1]
            elif idx - 1 >= 0:
                title = lines[idx - 1]

            start = date_match.group("start")
            end_raw = date_match.group("end")
            duration = date_match.group("duration")
            is_current = bool(re.search(r"present|current|now", end_raw, re.I))
            end = None if is_current else end_raw

            current = {
                "company": company,
                "title": title,
                "start_date": start,
                "end_date": end,
                "is_current": 1 if is_current else 0,
                "location": None,
                "duration": duration,
            }

            # Next line: location (if it's short and not a description sentence).
            if idx + 1 < len(lines):
                nxt = lines[idx + 1]
                if _looks_like_location(nxt):
                    current["location"] = nxt
                    idx += 1
            idx += 1
            continue

        # Lines after the (date, location) block are description until the
        # next date-range line.
        if current is not None:
            # Skip "Page N of M" footers from LinkedIn exports.
            if re.match(r"^Page\s+\d+\s+of\s+\d+$", line, re.IGNORECASE):
                idx += 1
                continue
            description_buf.append(line)

        idx += 1

    _flush()
    # Strip the "duration" helper key — not part of the canonical schema; it
    # appears in `end_date` as already stripped.
    for e in out:
        e.pop("duration", None)
    return out


def _looks_like_location(line: str) -> bool:
    """Short clean line, no digits except possibly a postcode."""
    if not line or len(line) > 80:
        return False
    if any(ch.isdigit() for ch in line) and "remote" not in line.lower():
        return False
    if _DATE_RANGE_RE.search(line):
        return False
    if "@" in line or "://" in line:
        return False
    if line.endswith((".", ",", ":")):
        return False
    # Has at most 6 words.
    return len(line.split()) <= 6


# ----------------------------------------------------------------------------
# Education
# ----------------------------------------------------------------------------


def _extract_educations(paragraphs: list[str]) -> list[dict[str, Any]]:
    """Each education entry typically looks like:

        <School name>
        <Degree, Field> · (<start> - <end>)

    or:
        <School name>
        <Degree>
        <Field of Study>
        (<start> - <end>)
    """
    out: list[dict[str, Any]] = []
    for para in paragraphs:
        lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
        if not lines:
            continue
        school = lines[0]
        degree = ""
        field = ""
        start = None
        end = None

        # Concatenate the remaining lines and pull a date range if present.
        rest = " ".join(lines[1:])
        date_m = _DATE_RANGE_RE.search(rest)
        if date_m:
            start = date_m.group("start")
            end_raw = date_m.group("end")
            end = None if re.search(r"present|current|now", end_raw, re.I) else end_raw
            rest = (rest[: date_m.start()] + rest[date_m.end():]).strip(" ()·-—")

        # Split degree vs field on the first comma if present.
        if "," in rest:
            degree, field = (s.strip() for s in rest.split(",", 1))
        else:
            degree = rest.strip()

        out.append(
            {
                "school": school,
                "degree": degree or None,
                "field_of_study": field or None,
                "start_date": start,
                "end_date": end,
                "display_order": len(out),
            }
        )
    return out


# ----------------------------------------------------------------------------
# Social links
# ----------------------------------------------------------------------------


def _extract_social_links(profile: dict[str, Any], raw_text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if profile.get("linkedin_url"):
        out.append({"platform": "linkedin", "url": profile["linkedin_url"]})
    if profile.get("github_url"):
        out.append({"platform": "github", "url": profile["github_url"]})
    # Pick the first plain URL not matched above as a "website" if there is one.
    for m in _URL_RE.finditer(raw_text):
        url = m.group(0).rstrip(".,;)")
        if "linkedin.com" in url or "github.com" in url:
            continue
        if any(s.get("url") == url for s in out):
            continue
        profile.setdefault("website_url", url)
        out.append({"platform": "website", "url": url})
        break
    return out


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------


def _join_paragraphs(paragraphs: list[str]) -> str:
    return "\n\n".join(p.strip() for p in paragraphs if p.strip()).strip()


def _right_column_header_from_raw(raw_text: str) -> dict[str, Any]:
    """Find the LinkedIn-style right-column header block.

    After column-aware extraction the right column's name / headline /
    location lines sit directly before the "Summary" (or "About") section
    heading. We walk back from that heading to the nearest blank-line
    boundary and interpret the captured lines as name, headline (possibly
    multi-line), and location.
    """
    out: dict[str, Any] = {
        "first_name": None,
        "last_name": None,
        "headline": None,
        "location": None,
        "country": None,
    }
    summary_match = re.search(r"^\s*(summary|about)\s*$", raw_text, re.IGNORECASE | re.MULTILINE)
    if not summary_match:
        return out
    upto = raw_text[: summary_match.start()]
    blocks = re.split(r"\n\s*\n", upto)
    # Walk blocks from the bottom up and pick the first one that contains a
    # name-shaped line — but skip blocks that are obviously sidebar lists.
    target: list[str] | None = None
    for block in reversed(blocks):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        first = lines[0]
        # Sidebar contact block — skip.
        if _EMAIL_RE.search(block) or _URL_RE.search(block) or "linkedin.com" in block.lower():
            continue
        # Sidebar section block ("Top Skills", "Languages", ...) — skip.
        if first.lower().rstrip(":") in _KNOWN_SECTION_KEYS:
            continue
        # Does any of the first 3 lines look like a name?
        if any(_looks_like_name(ln) for ln in lines[:3]):
            target = lines
            break
    if not target:
        return out

    # First name-shaped line is the name.
    name_idx = next((i for i, ln in enumerate(target) if _looks_like_name(ln)), None)
    if name_idx is not None:
        parts = target[name_idx].split()
        out["first_name"] = parts[0]
        if len(parts) >= 2:
            out["last_name"] = " ".join(parts[1:])

        # Collect every line after the name up to a section heading.
        post: list[str] = []
        for ln in target[name_idx + 1 :]:
            if ln.lower().rstrip(":") in _KNOWN_SECTION_KEYS:
                break
            post.append(ln)

        # Location: the *last* line that looks like a clean city/country
        # without pipe/slash separators. Everything before it is headline
        # (LinkedIn wraps long headlines across multiple lines, e.g.
        # "IBM Champion | Lead of …, ODM," / "Watsonx" / "Singapore").
        loc_idx: int | None = None
        for i in range(len(post) - 1, -1, -1):
            ln = post[i]
            if _looks_like_location(ln) and not re.search(r"[|/]", ln):
                loc_idx = i
                break
        if loc_idx is not None:
            loc = post.pop(loc_idx)
            out["location"] = loc
            if "," in loc:
                out["country"] = loc.rsplit(",", 1)[-1].strip() or None

        headline = re.sub(r"\s+", " ", " ".join(post)).strip().rstrip(",")
        if headline:
            out["headline"] = headline
    return out


__all__ = ["heuristic_classify"]
