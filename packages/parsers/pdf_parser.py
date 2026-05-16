from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from packages.common.logging import get_logger
from packages.parsers import classify_with_llm, split_sections

if TYPE_CHECKING:
    from packages.llm.gateway import LLMGateway

logger = get_logger(__name__)


def _extract_with_pdfplumber(path: str) -> str:
    """Primary path — pdfplumber preserves columns / reading order better.

    LinkedIn's PDF export puts sidebar (Top Skills / Languages / Certifications
    / contact) and the main column (Summary / Experience) at distinct x bands
    on page 1. Naive ``page.extract_text()`` reads left-to-right across both,
    so sidebar items end up interleaved between summary lines. We detect a
    vertical column split per page and extract each column separately.
    """
    import pdfplumber

    parts: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            try:
                txt = _extract_page_column_aware(page)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "pdf.pdfplumber_page_failed",
                    path=path,
                    page=page.page_number,
                    error=str(exc),
                )
                txt = ""
            if txt:
                parts.append(txt)
    return "\n\n".join(parts).strip()


def _extract_page_column_aware(page: Any) -> str:
    """Detect a vertical column split and extract each column separately.

    Algorithm:
      1. Get all word bounding boxes.
      2. Build a histogram of x-midpoints; find the largest empty band of
         width ≥ ``min_gap_pt`` between two populated zones.
      3. If such a band exists, crop the page into left/right strips and
         extract each. Concatenate left-then-right.
      4. Otherwise fall back to a normal full-page extraction.
    """
    words = page.extract_words(x_tolerance=2, y_tolerance=3)
    if not words:
        return page.extract_text(x_tolerance=2, y_tolerance=3) or ""

    split_x = _detect_column_split(words, float(page.width))
    if split_x is None:
        return page.extract_text(x_tolerance=2, y_tolerance=3) or ""

    left_bbox = (0, 0, split_x, page.height)
    right_bbox = (split_x, 0, page.width, page.height)
    left_text = page.crop(left_bbox).extract_text(x_tolerance=2, y_tolerance=3) or ""
    right_text = page.crop(right_bbox).extract_text(x_tolerance=2, y_tolerance=3) or ""
    return (left_text.strip() + "\n\n" + right_text.strip()).strip()


def _detect_column_split(words: list[dict[str, Any]], page_width: float) -> float | None:
    """Find a vertical gap that cleanly separates two text columns.

    Returns the x-coordinate to split at, or ``None`` if the page looks
    single-column.
    """
    if not words:
        return None
    min_gap_pt = 20.0  # generous gap to avoid splitting normal whitespace
    # Build x-mid histogram in 5pt buckets.
    buckets: dict[int, int] = {}
    for w in words:
        mid = (float(w["x0"]) + float(w["x1"])) / 2.0
        b = int(mid // 5) * 5
        buckets[b] = buckets.get(b, 0) + 1
    # Sliding scan for the longest empty band between two populated regions.
    bxs = sorted(buckets)
    if len(bxs) < 4:
        return None
    best_gap = (0.0, None)  # (gap_width, midpoint)
    for i in range(1, len(bxs)):
        gap = bxs[i] - bxs[i - 1] - 5  # bucket width
        if gap > best_gap[0]:
            best_gap = (gap, (bxs[i] + bxs[i - 1]) / 2.0)
    if best_gap[0] < min_gap_pt:
        return None
    split_x = best_gap[1]
    if split_x is None:
        return None
    # Refuse a split that puts <10% of words on either side — that's not a
    # real two-column layout, just one or two oddly-placed words.
    left_count = sum(1 for w in words if (float(w["x0"]) + float(w["x1"])) / 2.0 < split_x)
    right_count = len(words) - left_count
    if min(left_count, right_count) < max(5, 0.10 * len(words)):
        return None
    # Also refuse splits ridiculously close to the page edges.
    if split_x < 0.10 * page_width or split_x > 0.90 * page_width:
        return None
    return split_x


def _extract_with_pypdf(path: str) -> str:
    """Fallback path — pypdf is more permissive with malformed PDFs."""
    from pypdf import PdfReader

    reader = PdfReader(path)
    parts: list[str] = []
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001
            logger.warning("pdf.pypdf_page_failed", path=path, error=str(exc))
            txt = ""
        if txt:
            parts.append(txt)
    return "\n\n".join(parts).strip()


def _extract_pdf_text(path: str) -> str:
    """Try pdfplumber first; fall back to pypdf if it returns empty or raises."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"pdf not found: {path}")

    try:
        text = _extract_with_pdfplumber(path)
        if text:
            return text
        logger.info("pdf.pdfplumber_empty_fallback_to_pypdf", path=path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "pdf.pdfplumber_failed_fallback_to_pypdf",
            path=path,
            error=str(exc),
        )

    return _extract_with_pypdf(path)


async def parse_pdf(
    path: str,
    *,
    gateway: "LLMGateway | None" = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Parse a PDF resume into the canonical profile dict.

    Pipeline:
      1) pdfplumber → fallback pypdf for raw text;
      2) regex-based section split;
      3) LLM section classifier to map into PRD §5.3 shape.
    """
    raw_text = _extract_pdf_text(path)
    if not raw_text:
        logger.warning("pdf.empty_extracted_text", path=path)

    sections = split_sections(raw_text)
    logger.info(
        "pdf.parsed",
        path=path,
        chars=len(raw_text),
        sections=list(sections.keys()),
    )
    return await classify_with_llm(raw_text, sections, gateway, model=model)


__all__ = ["parse_pdf"]
