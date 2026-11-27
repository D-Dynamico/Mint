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
from pydantic import BaseModel
from skimage.metrics import structural_similarity

from app.config import Settings
from app.pipeline.gemini import Gemini, ModelOutputInvalid
from app.pipeline.inspect import Inspection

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


# --- §6.1 AI judge ---


class Judgement(BaseModel):
    """§6.1 schema. No `pass` field: we compute pass ourselves from the fields
    and never trust a model's own overall verdict (DECISIONS.md 2026-11-27)."""

    same_make_model: bool
    same_colour: bool
    same_wheels: bool | None  # null: wheels not in frame (close-ups)
    same_plate: bool | None  # null: no plate visible
    same_angle: bool
    same_background: bool
    issues_fixed: list[str]
    new_artifacts: list[str]


IDENTITY_FIELDS = ("same_make_model", "same_colour", "same_wheels", "same_plate", "same_angle", "same_background")

# §6.3: what the stricter retry prompt says for each failed check.
RETRY_HINTS = {
    "framing": "the framing or camera angle changed, keep the exact original framing and crop",
    "same_make_model": "the car's make or model changed, keep the exact same car",
    "same_colour": "the paint colour changed, keep the exact original shade and finish",
    "same_wheels": "the wheels changed, keep the original wheels exactly",
    "same_plate": "the number plate changed or was added, keep the original plate exactly, and if there was none do not add one",
    "same_angle": "the camera angle changed, keep the exact original angle",
    "same_background": "the background changed, keep the original background exactly",
    "new_artifacts": "new objects or artifacts appeared, add nothing that is not in the original",
    "judge_invalid": "keep everything except the listed repairs exactly as in the original",
}

JUDGE_PROMPT = """You check a car refurbishment preview. Image 1 is the ORIGINAL photo. Image 2 is the EDITED photo. Answer ONLY with JSON for the given schema.

The edit was only allowed to fix: {fix_list}.
The original car (from an earlier inspection): {colour} {body_style}, make guess {make}, number plate {plate}.

Compare image 2 against image 1. Be strict: the whole point is that it must be the SAME car in the SAME photo.
- same_make_model: same make, model, trim and body style.
- same_colour: same paint colour, exact shade and finish (gloss, matte, metallic). Cleaner or shinier paint is fine; a different shade is not.
- same_wheels: same wheel design, size and colour. Cleaner is fine. null if no wheel is visible in image 1.
- same_plate: same plate text and position. null if no plate is visible in image 1.
- same_angle: same camera angle, framing and crop.
- same_background: same background, surroundings, lighting direction and time of day.
- issues_fixed: which of the allowed repairs were actually done, in a few words each.
- new_artifacts: anything in image 2 that is not in image 1 and is not one of the allowed repairs: added or removed objects, badges, stickers or parts, warped shapes, smeared text, extra reflections, AI glitches. Empty list if none.

When unsure whether something changed, say it changed (false, or list it in new_artifacts)."""


def build_judge_prompt(inspection: Inspection) -> str:
    fixes = "; ".join(f"{i.type} on {i.location}" for i in inspection.issues) or "nothing"
    c = inspection.car_identity
    return JUDGE_PROMPT.format(
        fix_list=fixes,
        colour=c.colour,
        body_style=c.body_style,
        make=c.make_guess,
        plate="visible" if c.plate_visible else "not visible",
    )


def judge_failures(j: Judgement) -> list[str]:
    """§6.1: pass only if every identity field is true (or null) and new_artifacts is empty."""
    failed = [f for f in IDENTITY_FIELDS if getattr(j, f) is False]
    if j.new_artifacts:
        failed.append("new_artifacts")
    return failed


async def judge(original: bytes, edited: bytes, edited_mime: str, inspection: Inspection, gemini: Gemini) -> Judgement:
    """One vision call (charged by the gateway). Raises ModelOutputInvalid on bad JSON."""
    images = [(original, "image/jpeg"), (edited, edited_mime)]
    return await gemini.vision_json(images, build_judge_prompt(inspection), Judgement)


# --- §6 overall ---


@dataclass(frozen=True)
class Verification:
    passed: bool
    failed: tuple[str, ...]  # keys of RETRY_HINTS, for the §6.3 stricter prompt
    similarity: Similarity
    judgement: Judgement | None = None  # None if the judge was skipped or returned invalid JSON

    @property
    def retry_hints(self) -> list[str]:
        return [RETRY_HINTS[f] for f in self.failed]


async def verify(
    original: bytes, edited: bytes, edited_mime: str, inspection: Inspection, gemini: Gemini, settings: Settings
) -> Verification:
    """§6: pass = similarity pass AND judge pass.

    Similarity runs first: it's free, and a framing failure means the judge
    call would be wasted money. Invalid judge JSON is a fail, not an error.
    Other GeminiErrors (timeout, cap reached) propagate to the worker.
    """
    sim = similarity(original, edited, settings.similarity_min)
    if not sim.passed:
        return Verification(False, ("framing",), sim)
    try:
        j = await judge(original, edited, edited_mime, inspection, gemini)
    except ModelOutputInvalid:
        return Verification(False, ("judge_invalid",), sim)
    failed = judge_failures(j)
    return Verification(not failed, tuple(failed), sim, j)
