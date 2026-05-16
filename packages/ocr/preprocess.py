from __future__ import annotations

import os
import tempfile

import cv2
import numpy as np
from PIL import Image

from packages.common.logging import get_logger

logger = get_logger(__name__)


def _deskew(gray: "np.ndarray") -> "np.ndarray":
    """Estimate skew angle from the dominant text contour and rotate to correct it.

    Uses cv2.minAreaRect over the bounding boxes of non-background pixels.
    Falls back to the original image if no contours found.
    """
    # Invert so text is white on black, which is what findContours / minAreaRect expect.
    inverted = cv2.bitwise_not(gray)
    # Threshold to a binary mask before contour extraction (used only for angle estimation).
    _, mask = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)

    coords = np.column_stack(np.where(mask > 0))
    if coords.size == 0:
        logger.debug("deskew.no_text_pixels")
        return gray

    angle = cv2.minAreaRect(coords)[-1]
    # cv2.minAreaRect returns angles in (-90, 0]; remap to (-45, 45].
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle

    # Skip rotation for tiny angles to avoid unnecessary interpolation.
    if abs(angle) < 0.25:
        return gray

    (h, w) = gray.shape[:2]
    center = (w // 2, h // 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        gray,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    logger.debug("deskew.rotated", angle=angle)
    return rotated


def preprocess_image(input_path: str) -> str:
    """Preprocess an image for OCR.

    Pipeline: read -> grayscale -> deskew -> OTSU binarize -> upscale-if-small ->
    save to a temp .png. Returns the temp path. The caller is responsible for
    cleaning the temp file up when finished.

    Pure sync — OpenCV / PIL are blocking. Callers in async contexts should wrap
    via asyncio.to_thread.
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"image not found: {input_path}")

    # Load via PIL first to honour orientation EXIF, then hand to OpenCV.
    with Image.open(input_path) as pil_img:
        pil_img = pil_img.convert("RGB")
        bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    deskewed = _deskew(gray)

    _, binarized = cv2.threshold(
        deskewed, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU
    )

    h, w = binarized.shape[:2]
    min_side = min(h, w)
    if min_side < 1500:
        scale = 2.0
        new_w = int(round(w * scale))
        new_h = int(round(h * scale))
        binarized = cv2.resize(
            binarized, (new_w, new_h), interpolation=cv2.INTER_CUBIC
        )
        logger.debug(
            "preprocess.upscaled", original=(w, h), upscaled=(new_w, new_h)
        )

    tmp = tempfile.NamedTemporaryFile(
        prefix="ocr_pre_", suffix=".png", delete=False
    )
    tmp_path = tmp.name
    tmp.close()

    ok = cv2.imwrite(tmp_path, binarized)
    if not ok:
        raise RuntimeError(f"failed to write preprocessed image to {tmp_path}")

    logger.info("preprocess.done", input=input_path, output=tmp_path)
    return tmp_path
