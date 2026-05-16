from __future__ import annotations

from typing import TYPE_CHECKING, Any

from packages.common.logging import get_logger
from packages.ocr.tesseract import ocr_image
from packages.parsers import classify_with_llm, split_sections

if TYPE_CHECKING:
    from packages.llm.gateway import LLMGateway

logger = get_logger(__name__)


async def parse_image(
    path: str,
    *,
    gateway: "LLMGateway | None" = None,
    model: str | None = None,
    lang: str | None = None,
) -> dict[str, Any]:
    """Parse an image-based resume into the canonical profile dict.

    Pipeline:
      1) packages.ocr.tesseract.ocr_image for raw text;
      2) regex section split;
      3) LLM section classifier.
    """
    raw_text = ocr_image(path, lang=lang)
    if not raw_text.strip():
        logger.warning("image.empty_ocr_text", path=path)

    sections = split_sections(raw_text)
    logger.info(
        "image.parsed",
        path=path,
        chars=len(raw_text),
        sections=list(sections.keys()),
    )
    return await classify_with_llm(raw_text, sections, gateway, model=model)


__all__ = ["parse_image"]
