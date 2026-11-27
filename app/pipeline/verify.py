"""Verification of an edited image (§6).

§6.2 deterministic similarity check: no AI involved, so it can't go easy
on a Gemini output the way a Gemini judge might. Fixing a dent changes a
small patch; a changed angle, crop or background changes the structure of
the whole picture, which SSIM catches.

Overall pass = §6.1 judge pass AND §6.2 similarity pass.
"""

import io
from dataclasses import dataclass
from typing import Literal

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from skimage.metrics import structural_similarity

ASPECT_TOLERANCE = 0.02  # §6.2: more than 2% off means framing or crop changed
COMPARE_SIDE = 256  # §6.2: compare at 256px grayscale

Reason = Literal["ok", "aspect_ratio", "below_min", "unreadable"]


@dataclass(frozen=True)
class Similarity:
    passed: bool
    reason: Reason
    score: float | None = None  # SSIM, 1.0 = identical; None if not compared


def _open(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    return img.convert("L")


def _small(img: Image.Image) -> np.ndarray:
    img = img.copy()
    img.thumbnail((COMPARE_SIDE, COMPARE_SIDE), Image.Resampling.LANCZOS)
    return np.asarray(img)


def similarity(original: bytes, edited: bytes, minimum: float) -> Similarity:
    """§6.2 check. `original` is the photo the edit model was given (after prepare()).

    `minimum` comes from settings.similarity_min (thresholds live in config).
    """
    try:
        a, b = _open(original), _open(edited)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return Similarity(False, "unreadable")

    ratio_a, ratio_b = a.width / a.height, b.width / b.height
    if abs(ratio_b - ratio_a) / ratio_a > ASPECT_TOLERANCE:
        return Similarity(False, "aspect_ratio")
    if b.size != a.size:  # never compare images of different sizes
        b = b.resize(a.size, Image.Resampling.LANCZOS)

    small_a, small_b = _small(a), _small(b)
    score = float(structural_similarity(small_a, small_b, data_range=255))
    if score < minimum:
        return Similarity(False, "below_min", score)
    return Similarity(True, "ok", score)
