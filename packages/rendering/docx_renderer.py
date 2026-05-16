"""DOCX rendering for generated CVs using python-docx.

Builds the document programmatically following the brand aesthetic described
in PRD §9.2.9 (brand green on white, conservative print-friendly layout).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Pt, RGBColor

_BRAND_GREEN = RGBColor(0x00, 0xA8, 0x6B)      # primary brand accent
_BRAND_GREEN_DARK = RGBColor(0x00, 0x75, 0x4A)  # heading text
_GRAY_TEXT = RGBColor(0x4B, 0x55, 0x63)         # secondary text
_GRAY_MUTED = RGBColor(0x6B, 0x72, 0x80)        # dates / meta

_PREFERRED_FONTS = ("Inter", "Calibri", "Segoe UI", "Arial")


def _normalise_sections(
    sections: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None,
) -> dict[str, list[Any]]:
    """Bucket ``sections`` input into named lists for rendering."""
    result: dict[str, list[Any]] = {
        "experiences": [],
        "educations": [],
        "skills": [],
        "languages": [],
        "projects": [],
        "certificates": [],
    }
    if not sections:
        return result

    if isinstance(sections, Mapping):
        for key, value in sections.items():
            if value is None:
                continue
            if key in result:
                result[key] = list(value)
        return result

    heading_to_key = {
        "experience": "experiences",
        "experiences": "experiences",
        "education": "educations",
        "educations": "educations",
        "skill": "skills",
        "skills": "skills",
        "language": "languages",
        "languages": "languages",
        "project": "projects",
        "projects": "projects",
        "certification": "certificates",
        "certifications": "certificates",
        "certificate": "certificates",
        "certificates": "certificates",
    }
    for block in sections:
        heading = str(block.get("heading", "")).strip().lower()
        key = heading_to_key.get(heading)
        if not key:
            continue
        items = block.get("items") or []
        result[key].extend(items)
    return result


def _pick_font(doc: Document) -> str:
    """Choose the first preferred font that python-docx can reference.

    python-docx cannot truly verify font availability on the target machine,
    but we still set a sensible primary face and let Word fall back if it
    is not installed.
    """
    # We simply return the first preferred font. Word handles substitution.
    _ = doc  # keep signature symmetric for future hooks
    return _PREFERRED_FONTS[0]


def _set_run_font(run, font_name: str, size_pt: float | None = None,
                  bold: bool | None = None, color: RGBColor | None = None,
                  italic: bool | None = None) -> None:
    run.font.name = font_name
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _add_section_heading(doc: Document, text: str, font_name: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(text.upper())
    _set_run_font(run, font_name, size_pt=11, bold=True, color=_BRAND_GREEN_DARK)
    # Underline via a 0.5pt bottom border simulated by an empty paragraph rule
    # would require XML manipulation; we keep this clean and rely on bold caps.


def _add_simple_paragraph(doc: Document, text: str, font_name: str,
                          size_pt: float = 10.5,
                          color: RGBColor | None = None,
                          italic: bool = False) -> None:
    if not text:
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text)
    _set_run_font(run, font_name, size_pt=size_pt,
                  color=color, italic=italic)


def _format_date_range(start: Any, end: Any, current: bool = False) -> str:
    s = (start or "").strip() if isinstance(start, str) else (str(start) if start else "")
    e = (end or "").strip() if isinstance(end, str) else (str(end) if end else "")
    if not s and not e:
        return ""
    if current and not e:
        e = "Present"
    if s and e:
        return f"{s} — {e}"
    return s or e


def _render_experience(doc: Document, experiences: list[Any], font_name: str) -> None:
    if not experiences:
        return
    _add_section_heading(doc, "Experience", font_name)
    for x in experiences:
        title = (x.get("title") or "").strip() if isinstance(x, Mapping) else ""
        company = (x.get("company") or "").strip() if isinstance(x, Mapping) else ""
        location = (x.get("location") or "").strip() if isinstance(x, Mapping) else ""
        description = (x.get("description") or "").strip() if isinstance(x, Mapping) else ""
        dates = ""
        bullets: list[str] = []
        if isinstance(x, Mapping):
            if "dates" in x and x["dates"]:
                dates = str(x["dates"]).strip()
            else:
                dates = _format_date_range(
                    x.get("start_date"), x.get("end_date"),
                    current=bool(x.get("is_current")),
                )
            raw_bullets = x.get("bullets") or []
            if isinstance(raw_bullets, list):
                bullets = [str(b).strip() for b in raw_bullets if str(b).strip()]

        header = doc.add_paragraph()
        header.paragraph_format.space_before = Pt(4)
        header.paragraph_format.space_after = Pt(0)
        title_run = header.add_run(title)
        _set_run_font(title_run, font_name, size_pt=11, bold=True)
        if company:
            sep_run = header.add_run("  ·  ")
            _set_run_font(sep_run, font_name, size_pt=11, color=_GRAY_MUTED)
            company_run = header.add_run(company)
            _set_run_font(company_run, font_name, size_pt=11)
        if dates:
            dates_run = header.add_run(f"    {dates}")
            _set_run_font(dates_run, font_name, size_pt=9.5, color=_GRAY_MUTED)
        if location:
            loc_run = header.add_run(f"  ·  {location}")
            _set_run_font(loc_run, font_name, size_pt=9.5, color=_GRAY_MUTED)

        if description:
            _add_simple_paragraph(doc, description, font_name)

        for bullet in bullets:
            bp = doc.add_paragraph(style="List Bullet")
            bp.paragraph_format.space_after = Pt(1)
            br = bp.add_run(bullet)
            _set_run_font(br, font_name, size_pt=10.5)


def _render_education(doc: Document, educations: list[Any], font_name: str) -> None:
    if not educations:
        return
    _add_section_heading(doc, "Education", font_name)
    for e in educations:
        if not isinstance(e, Mapping):
            continue
        degree = (e.get("degree") or "").strip()
        field = (e.get("field_of_study") or "").strip()
        school = (e.get("school") or "").strip()
        description = (e.get("description") or "").strip()
        dates = _format_date_range(e.get("start_date"), e.get("end_date"))

        header = doc.add_paragraph()
        header.paragraph_format.space_before = Pt(4)
        header.paragraph_format.space_after = Pt(0)
        degree_text = degree + (f", {field}" if field else "")
        if degree_text:
            r = header.add_run(degree_text)
            _set_run_font(r, font_name, size_pt=11, bold=True)
        if school:
            r = header.add_run(f"  ·  {school}")
            _set_run_font(r, font_name, size_pt=11)
        if dates:
            r = header.add_run(f"    {dates}")
            _set_run_font(r, font_name, size_pt=9.5, color=_GRAY_MUTED)
        if description:
            _add_simple_paragraph(doc, description, font_name)


def _render_skills(doc: Document, skills: list[Any], font_name: str) -> None:
    if not skills:
        return
    _add_section_heading(doc, "Skills", font_name)
    names: list[str] = []
    for s in skills:
        if isinstance(s, Mapping):
            name = (s.get("name") or "").strip()
            if name:
                names.append(name)
        elif isinstance(s, str) and s.strip():
            names.append(s.strip())
    if names:
        _add_simple_paragraph(doc, " · ".join(names), font_name)


def _render_certificates(doc: Document, certificates: list[Any], font_name: str) -> None:
    if not certificates:
        return
    _add_section_heading(doc, "Certifications", font_name)
    for c in certificates:
        if not isinstance(c, Mapping):
            continue
        name = (c.get("name") or "").strip()
        issuer = (c.get("issuing_organization") or "").strip()
        issue_date = (c.get("issue_date") or "").strip() if c.get("issue_date") else ""
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(1)
        if name:
            r = p.add_run(name)
            _set_run_font(r, font_name, size_pt=10.5, bold=True)
        if issuer:
            r = p.add_run(f" — {issuer}")
            _set_run_font(r, font_name, size_pt=10.5)
        if issue_date:
            r = p.add_run(f"  ({issue_date})")
            _set_run_font(r, font_name, size_pt=9.5, color=_GRAY_MUTED)


def _render_languages(doc: Document, languages: list[Any], font_name: str) -> None:
    if not languages:
        return
    _add_section_heading(doc, "Languages", font_name)
    parts: list[str] = []
    for l in languages:
        if not isinstance(l, Mapping):
            continue
        name = (l.get("name") or "").strip()
        prof = (l.get("proficiency") or "").strip()
        if name and prof:
            parts.append(f"{name} ({prof})")
        elif name:
            parts.append(name)
    if parts:
        _add_simple_paragraph(doc, " · ".join(parts), font_name)


def render_cv_docx(
    profile_dict: Mapping[str, Any],
    sections: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None,
    output_path: str,
) -> None:
    """Render a CV to a .docx file using python-docx.

    Layout:
      * Name in 24pt bold brand green
      * Headline in 12pt gray
      * Contact line (location · email · phone · linkedin · github)
      * Summary, then Experience, Education, Skills, Certifications, Languages
        in that order (sections missing from the input are silently skipped).

    Args:
        profile_dict: Canonical profile mapping (LinkedIn-grade headline plus
            owner-level fields). See PRD §5.3 ``profiles`` table.
        sections: Either a dict keyed by section name or an iterable of
            ``{"heading", "items"}`` blocks (LLM output shape).
        output_path: Absolute path to the .docx file to create. Parent
            directories are created if missing.
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    font_name = _pick_font(doc)

    # Set the default Normal style font so unstyled runs inherit it.
    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(10.5)

    # --- Header: Name ---
    first = (profile_dict.get("first_name") or "").strip()
    last = (profile_dict.get("last_name") or "").strip()
    name_text = " ".join(part for part in (first, last) if part).strip() or "—"
    name_para = doc.add_paragraph()
    name_para.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
    name_para.paragraph_format.space_after = Pt(2)
    name_run = name_para.add_run(name_text)
    _set_run_font(name_run, font_name, size_pt=24, bold=True, color=_BRAND_GREEN)

    # --- Headline ---
    headline = (profile_dict.get("headline") or "").strip()
    if headline:
        headline_para = doc.add_paragraph()
        headline_para.paragraph_format.space_after = Pt(2)
        hr = headline_para.add_run(headline)
        _set_run_font(hr, font_name, size_pt=12, color=_GRAY_TEXT)

    # --- Contact line ---
    contact_parts: list[str] = []
    for key in ("location", "email", "phone"):
        v = profile_dict.get(key)
        if isinstance(v, str) and v.strip():
            contact_parts.append(v.strip())
    li = profile_dict.get("linkedin_url")
    if isinstance(li, str) and li.strip():
        contact_parts.append(li.strip())
    gh = profile_dict.get("github_url")
    if isinstance(gh, str) and gh.strip():
        contact_parts.append(gh.strip())
    if contact_parts:
        contact_para = doc.add_paragraph()
        contact_para.paragraph_format.space_after = Pt(8)
        cr = contact_para.add_run("  ·  ".join(contact_parts))
        _set_run_font(cr, font_name, size_pt=9.5, color=_GRAY_TEXT)

    # --- Summary ---
    summary = (profile_dict.get("summary") or "").strip()
    if summary:
        _add_section_heading(doc, "Summary", font_name)
        _add_simple_paragraph(doc, summary, font_name)

    bucketed = _normalise_sections(sections)
    _render_experience(doc, bucketed["experiences"], font_name)
    _render_education(doc, bucketed["educations"], font_name)
    _render_skills(doc, bucketed["skills"], font_name)
    _render_certificates(doc, bucketed["certificates"], font_name)
    _render_languages(doc, bucketed["languages"], font_name)

    doc.save(str(out))
