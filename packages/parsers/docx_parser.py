from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any

from packages.common.logging import get_logger
from packages.parsers import classify_with_llm, split_sections

if TYPE_CHECKING:
    from packages.llm.gateway import LLMGateway

logger = get_logger(__name__)


def _extract_with_python_docx(path: str) -> tuple[str, bool]:
    """Primary path — python-docx delivers clean paragraphs + table cells.

    Returns `(text, looks_complex)`. `looks_complex` is True when the doc relies
    heavily on rare styles or text boxes that python-docx tends to drop —
    callers should consult the mammoth fallback in that case.
    """
    from docx import Document

    doc = Document(path)
    parts: list[str] = []
    style_names: set[str] = set()
    para_count = 0

    for para in doc.paragraphs:
        txt = para.text.strip()
        if txt:
            parts.append(txt)
            para_count += 1
        style = getattr(para.style, "name", None)
        if style:
            style_names.add(style)

    # tables are common for layouts (skills grids, contact blocks)
    for table in doc.tables:
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_cells:
                parts.append(" | ".join(row_cells))

    text = "\n\n".join(parts).strip()
    # Heuristic: a doc heavily uses non-standard styles or has very few
    # paragraphs but a large file size → likely text-box / shape heavy.
    looks_complex = False
    try:
        file_size = os.path.getsize(path)
    except OSError:
        file_size = 0
    non_standard_styles = {
        s
        for s in style_names
        if not s.lower().startswith(("normal", "heading", "list", "title", "body"))
    }
    if (para_count <= 5 and file_size > 50_000) or len(non_standard_styles) >= 6:
        looks_complex = True

    return text, looks_complex


def _extract_with_mammoth(path: str) -> str:
    """Fallback path — convert docx → HTML via mammoth, then strip tags."""
    import mammoth

    with open(path, "rb") as fh:
        result = mammoth.convert_to_html(fh)
    html = result.value or ""
    if result.messages:
        logger.debug(
            "docx.mammoth_messages",
            messages=[str(m) for m in result.messages][:10],
        )
    # Insert line breaks for block-level tags then strip the rest.
    block_re = re.compile(
        r"</(p|h[1-6]|li|tr|div|br)>", re.IGNORECASE
    )
    html = block_re.sub("\n", html)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", html)
    # collapse runs of whitespace within lines, but preserve paragraph breaks.
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln is not None).strip()


def _extract_docx_text(path: str) -> str:
    if not os.path.exists(path):
        raise FileNotFoundError(f"docx not found: {path}")

    try:
        text, complex_flag = _extract_with_python_docx(path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "docx.python_docx_failed_fallback_to_mammoth",
            path=path,
            error=str(exc),
        )
        return _extract_with_mammoth(path)

    if not text or complex_flag:
        logger.info(
            "docx.fallback_to_mammoth",
            path=path,
            empty=not bool(text),
            complex=complex_flag,
        )
        mammoth_text = _extract_with_mammoth(path)
        # Prefer whichever is longer — mammoth often catches what docx loses.
        if len(mammoth_text) > len(text):
            return mammoth_text

    return text


async def parse_docx(
    path: str,
    *,
    gateway: "LLMGateway | None" = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Parse a DOCX resume into the canonical profile dict.

    Pipeline:
      1) python-docx → fallback mammoth-to-HTML → text;
      2) regex section split;
      3) LLM section classifier.
    """
    raw_text = _extract_docx_text(path)
    if not raw_text:
        logger.warning("docx.empty_extracted_text", path=path)

    sections = split_sections(raw_text)
    logger.info(
        "docx.parsed",
        path=path,
        chars=len(raw_text),
        sections=list(sections.keys()),
    )
    return await classify_with_llm(raw_text, sections, gateway, model=model)


__all__ = ["parse_docx"]
