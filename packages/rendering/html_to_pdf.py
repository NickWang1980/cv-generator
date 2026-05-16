"""HTML -> PDF rendering via Playwright (chromium headless print path).

Also exposes ``render_cv_html`` which composes a Jinja2 template with the
profile data and inlines ``print.css`` so the resulting HTML is self-contained
and can be fed directly to ``render_html_to_pdf``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

import jinja2

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_PRINT_CSS_PATH = _TEMPLATES_DIR / "print.css"

_DEFAULT_PDF_MARGIN: dict[str, str] = {
    "top": "18mm",
    "right": "18mm",
    "bottom": "18mm",
    "left": "18mm",
}

_jinja_env: jinja2.Environment | None = None


def _get_env() -> jinja2.Environment:
    """Lazily build and cache the Jinja2 environment."""
    global _jinja_env
    if _jinja_env is None:
        _jinja_env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(_TEMPLATES_DIR)),
            autoescape=jinja2.select_autoescape(
                enabled_extensions=("html", "htm", "xml"),
                default_for_string=True,
            ),
            trim_blocks=False,
            lstrip_blocks=False,
        )
    return _jinja_env


def _load_print_css() -> str:
    """Read print.css from disk so it can be inlined into the rendered HTML."""
    try:
        return _PRINT_CSS_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _inline_print_css(html: str, css: str) -> str:
    """Replace the external print.css <link> with an inline <style> block.

    Falls back to injecting a <style> block at the top of <head> if the link
    tag is not present in the rendered template output.
    """
    style_block = f"<style>\n{css}\n</style>"
    link_variants = (
        '<link rel="stylesheet" href="print.css" />',
        '<link rel="stylesheet" href="print.css"/>',
        '<link rel="stylesheet" href="print.css">',
    )
    for variant in link_variants:
        if variant in html:
            return html.replace(variant, style_block, 1)
    if "<head>" in html:
        return html.replace("<head>", "<head>\n" + style_block, 1)
    return style_block + html


def _normalise_sections(
    sections: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None,
) -> dict[str, list[Any]]:
    """Coerce ``sections`` input into a dict keyed by section name.

    Accepts either:
      * a dict like ``{"experiences": [...], "skills": [...]}``
      * an iterable of ``{"heading": "Experience", "items": [...]}`` blocks
    """
    result: dict[str, list[Any]] = {
        "experiences": [],
        "educations": [],
        "skills": [],
        "languages": [],
        "projects": [],
        "certificates": [],
        "publications": [],
        "awards": [],
        "volunteer": [],
        "recommendations": [],
        "social_links": [],
    }
    if not sections:
        return result

    if isinstance(sections, Mapping):
        for key, value in sections.items():
            if value is None:
                continue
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
        "publication": "publications",
        "publications": "publications",
        "award": "awards",
        "awards": "awards",
        "volunteer": "volunteer",
        "recommendation": "recommendations",
        "recommendations": "recommendations",
    }
    for block in sections:
        heading = str(block.get("heading", "")).strip().lower()
        key = heading_to_key.get(heading)
        if not key:
            continue
        items = block.get("items") or []
        result[key].extend(items)
    return result


async def render_cv_html(
    profile_dict: Mapping[str, Any],
    sections: Iterable[Mapping[str, Any]] | Mapping[str, Any] | None,
    template_name: str = "default",
) -> str:
    """Render a CV to a self-contained HTML string using a Jinja2 template.

    The named template is loaded from ``packages/rendering/templates``. The
    contents of ``print.css`` are inlined into a ``<style>`` block so the
    returned HTML is portable (no external file resolution required).

    Args:
        profile_dict: Canonical profile mapping (LinkedIn-grade headline +
            owner-level fields). See PRD §5.3 ``profiles`` table.
        sections: Either a dict keyed by section name (``experiences``,
            ``educations``, ``skills``, ...) or an iterable of
            ``{"heading", "items"}`` blocks (the shape returned by the
            LLM CV-generation prompt). Other shapes are ignored.
        template_name: Bare name of the template file (with or without
            ``.html`` suffix). Must live in the templates directory.

    Returns:
        The rendered HTML document as a string.
    """
    env = _get_env()
    if not template_name.endswith(".html"):
        template_name = f"{template_name}.html"
    template = env.get_template(template_name)

    bucketed = _normalise_sections(sections)
    rendered = template.render(
        profile=profile_dict,
        experiences=bucketed["experiences"],
        educations=bucketed["educations"],
        skills=bucketed["skills"],
        languages=bucketed["languages"],
        projects=bucketed["projects"],
        certificates=bucketed["certificates"],
        publications=bucketed["publications"],
        awards=bucketed["awards"],
        volunteer=bucketed["volunteer"],
        recommendations=bucketed["recommendations"],
        social_links=bucketed["social_links"],
    )

    css = _load_print_css()
    if css:
        rendered = _inline_print_css(rendered, css)
    return rendered


async def render_html_to_pdf(html: str, output_path: str) -> None:
    """Render an HTML string to a PDF file using Playwright headless chromium.

    Uses the chromium print path with A4 paper, 18 mm margins on all sides,
    and ``print_background=True`` so brand-green accents survive the PDF.

    Playwright is imported lazily inside the function to keep module
    import-time cost low for code paths that only need ``render_cv_html``.
    """
    from playwright.async_api import async_playwright

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(html, wait_until="networkidle")
            await page.pdf(
                path=str(out),
                format="A4",
                margin=_DEFAULT_PDF_MARGIN,
                print_background=True,
            )
        finally:
            await browser.close()
