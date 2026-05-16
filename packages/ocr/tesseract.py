from __future__ import annotations

import os
from typing import Any

import pytesseract
from PIL import Image
from pytesseract import Output

from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.ocr.preprocess import preprocess_image

logger = get_logger(__name__)

# Configure the tesseract binary path once at module load.
_settings = get_settings()
if _settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = _settings.tesseract_cmd


def _run_preprocess(image_path: str) -> tuple[str, bool]:
    """Run preprocessing; return (path_to_use, is_temp).

    If preprocessing fails for any reason we still attempt OCR on the original
    image — partial-OCR is better than none for the import pipeline.
    """
    try:
        pre_path = preprocess_image(image_path)
        return pre_path, True
    except Exception as exc:  # noqa: BLE001 — broad-by-design fallback
        logger.warning(
            "ocr.preprocess_failed", path=image_path, error=str(exc)
        )
        return image_path, False


def _cleanup(path: str, is_temp: bool) -> None:
    if not is_temp:
        return
    try:
        os.remove(path)
    except OSError:
        logger.debug("ocr.temp_cleanup_failed", path=path)


def ocr_image(image_path: str, lang: str | None = None) -> str:
    """Run Tesseract OCR over an image, returning the recognised text.

    Pre-processes via packages.ocr.preprocess.preprocess_image first.
    """
    settings = get_settings()
    chosen_lang = lang or settings.tesseract_langs

    pre_path, is_temp = _run_preprocess(image_path)
    try:
        with Image.open(pre_path) as img:
            text = pytesseract.image_to_string(
                img, lang=chosen_lang, config="--psm 6"
            )
        logger.info(
            "ocr.image.done",
            path=image_path,
            lang=chosen_lang,
            chars=len(text),
        )
        return text
    finally:
        _cleanup(pre_path, is_temp)


def ocr_image_boxes(
    image_path: str, lang: str | None = None
) -> list[dict[str, Any]]:
    """Run Tesseract and return per-token bounding boxes + confidences.

    Each entry is `{text, conf, left, top, width, height}`. Used by the
    form-understanding layer to spatially correlate labels with input fields.
    """
    settings = get_settings()
    chosen_lang = lang or settings.tesseract_langs

    pre_path, is_temp = _run_preprocess(image_path)
    try:
        with Image.open(pre_path) as img:
            data = pytesseract.image_to_data(
                img,
                lang=chosen_lang,
                config="--psm 6",
                output_type=Output.DICT,
            )
    finally:
        _cleanup(pre_path, is_temp)

    n = len(data.get("text", []))
    out: list[dict[str, Any]] = []
    for i in range(n):
        raw_text = data["text"][i]
        if raw_text is None:
            continue
        token = str(raw_text).strip()
        if not token:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 0:
            continue
        out.append(
            {
                "text": token,
                "conf": conf,
                "left": int(data["left"][i]),
                "top": int(data["top"][i]),
                "width": int(data["width"][i]),
                "height": int(data["height"][i]),
            }
        )
    logger.info(
        "ocr.boxes.done",
        path=image_path,
        lang=chosen_lang,
        tokens=len(out),
    )
    return out
