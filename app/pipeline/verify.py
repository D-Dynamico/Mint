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
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import BaseModel
from skimage.metrics import structural_similarity

from app.config import Settings
from app.pipeline.gemini import Gemini, ModelOutputInvalid
from app.pipeline.inspect import Inspection

ASPECT_TOLERANCE = 0.02  # §6.2: more than 2% off means framing or crop changed
COMPARE_SIDE = 256  # §6.2: compare at 256px grayscale
EDGE_FRACTION = 0.12  # width of each border strip for the edge check
EDGE_BLUR = 2  # px at 256: compare structure, not re-drawn texture (cobblestones, leaves)

Reason = Literal["ok", "aspect_ratio", "below_min", "unchanged", "edge_changed", "unreadable"]


@dataclass(frozen=True)
class Similarity:
    passed: bool
    reason: Reason
    score: float | None = None  # SSIM, 1.0 = identical; None if not compared
    edge_score: float | None = None  # lowest SSIM of the four border strips


def _edge_min(a: np.ndarray, b: np.ndarray) -> float:
    """Lowest SSIM over the four border strips.

    Quality gate 2026-11-27: every "same car redrawn" failure put new content
    at a frame edge (a wheel the original didn't show). Measured on images
    blurred by EDGE_BLUR: the edit model re-draws fine texture at the edges
    (cobblestones, leaves) even when nothing changed, which sank a good edit
    to 0.68 unblurred (live 2026-11-28). Blurred: failures 0.74-0.82, every
    good edit >= 0.86.
    """
    h, w = a.shape
    kh, kw = max(7, int(h * EDGE_FRACTION)), max(7, int(w * EDGE_FRACTION))
    strips = [(slice(None), slice(0, kw)), (slice(None), slice(w - kw, None)), (slice(0, kh), slice(None)), (slice(h - kh, None), slice(None))]
    return min(float(structural_similarity(a[s], b[s], data_range=255)) for s in strips)


def _open(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    return img.convert("L")


def _small(img: Image.Image, blur: float = 0) -> np.ndarray:
    img = img.copy()
    img.thumbnail((COMPARE_SIDE, COMPARE_SIDE), Image.Resampling.LANCZOS)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(img)


def similarity(
    original: bytes, edited: bytes, minimum: float, maximum: float | None = None, edge_minimum: float | None = None
) -> Similarity:
    """§6.2 check. `original` is the photo the edit model was given (after prepare()).

    Thresholds come from settings (similarity_min / _max / edge_similarity_min).
    At or above `maximum` the edit repaired nothing; any border strip below
    `edge_minimum` means content changed at the frame edge (reframing or
    invented parts). Both fail.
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
    edge = _edge_min(_small(a, EDGE_BLUR), _small(b, EDGE_BLUR))
    if score < minimum:
        return Similarity(False, "below_min", score, edge)
    if maximum is not None and score >= maximum:
        return Similarity(False, "unchanged", score, edge)
    if edge_minimum is not None and edge < edge_minimum:
        return Similarity(False, "edge_changed", score, edge)
    return Similarity(True, "ok", score, edge)


# --- §6.1 AI judge ---


class Judgement(BaseModel):
    """§6.1 schema. No `pass` field: we compute pass ourselves from the fields
    and never trust a model's own overall verdict (DECISIONS.md 2026-11-27).

    `differences` comes first on purpose: listing every change before the
    yes/no fields made the judge notice things it otherwise skipped
    (calibration, DECISIONS.md 2026-11-27). It is not used in the pass rule.
    """

    differences: list[str]
    same_make_model: bool
    same_shape: bool
    same_colour: bool
    same_wheels: bool | None  # null: wheels not in frame (close-ups)
    same_plate: bool | None  # null: no plate visible
    same_angle: bool
    same_background: bool
    issues_fixed: list[str]
    repairs: list["RepairCheck"]
    new_artifacts: list[str]


class RepairCheck(BaseModel):
    """One answer per numbered fix-list item. A single repairs_done yes/no let the
    judge pass a second door that was only half repaired (live 2026-11-28)."""

    item: int
    damage_still_visible: bool


Judgement.model_rebuild()


IDENTITY_FIELDS = (
    "same_make_model", "same_shape", "same_colour", "same_wheels", "same_plate", "same_angle", "same_background",
)  # fmt: skip

# §6.3: what the stricter retry prompt says for each failed check.
RETRY_HINTS = {
    "framing": "the framing or camera angle changed, keep the exact original framing and crop",
    "unchanged": "the previous attempt changed almost nothing, actually repair every item on the fix list",
    "same_make_model": "the car's make or model changed, keep the exact same car",
    "same_shape": "the body shape changed, keep every panel line, door edge, wheel arch and wheel exactly where it is",
    "same_colour": "the paint colour changed, keep the exact original shade and finish",
    "same_wheels": "the wheels changed, keep the original wheels exactly",
    "same_plate": "the number plate changed or was added, keep the original plate exactly, and if there was none do not add one",
    "same_angle": "the camera angle or crop changed, keep the exact original framing and show nothing outside it",
    "same_background": "the background changed, keep the original background exactly",
    "repairs_done": "some listed damage was not repaired, repair every item on the fix list completely, on every panel it names",
    "new_artifacts": "new objects, lights or details appeared, add nothing that is not in the original",
    "judge_invalid": "keep everything except the listed repairs exactly as in the original",
}

JUDGE_PROMPT = """You check a car refurbishment preview. Image 1 is the ORIGINAL photo. Image 2 is the EDITED photo. Answer ONLY with JSON for the given schema.

The edit was only allowed to fix these numbered items:
{fix_list}
The original car (from an earlier inspection): {colour} {body_style}, make guess {make}, number plate {plate}.

The whole point is that image 2 must be the SAME car in the SAME photo, with only the allowed repairs. Edited images often hide small changes, so look hard.

Step 1, differences: compare the two images region by region and list EVERY visible difference, however small, including the allowed repairs. Check in this order:
  the four edges of the frame (is anything newly visible or cut off at any edge?),
  body shape (panel lines, door edges and gaps, wheel arches, bumpers, roof line),
  wheels and tyres, lights (head, tail, fog, roof lights, indicators),
  mirrors, roof items, trim, badges, any text, the plate,
  the windows (anything seen through them or stuck on them, e.g. a sign, bag or sticker inside the car),
  paint colour, background and lighting.
Step 2, fill the fields from that list. Every difference that is not one of the allowed repairs must make a field false or go in new_artifacts.
- same_make_model: same make, model, trim and body style.
- same_shape: every panel line, door edge, wheel arch, bumper and the roof line is in the same place with the same shape. A door that ends differently, or a wheel arch that moved or appeared, is false. Repairing an allowed dent restores the panel's original smooth surface: that is an allowed repair, NOT a shape change.
- same_colour: same paint colour, exact shade and finish (gloss, matte, metallic). Cleaner or shinier paint is fine; a different shade is not.
- same_wheels: same wheel (rim) design, size, colour and position. Cleaner is fine. If a flat tyre is on the fix list, the tyre being inflated is the allowed repair, and the car sitting level again at that corner is part of it; the rim must still be identical. null if no wheel is visible in image 1.
- same_plate: same plate text and position, and no plate added. null if no plate is visible in either image.
- same_angle: same camera angle, framing and crop. Anything newly visible at an edge of the frame (part of a wheel, more of the car, more background) is false.
- same_background: same background, surroundings, lighting direction and time of day.
- issues_fixed: which of the allowed repairs were actually done, in a few words each.
- repairs: one entry for EACH numbered item of the fix list, item = its number. For each, look at that exact panel in image 2 (also when it is near the edge of the frame). damage_still_visible = true if that damage can still be plainly seen there. A tiny leftover mark is fine.
- new_artifacts: anything in image 2 that is not in image 1 and is not an allowed repair: added or removed objects (also objects seen through the windows), lights, badges, stickers or parts, warped shapes, smeared text, AI glitches. Empty list if none.
  Cleaning counts as one repair: if dirt, mud or dust is on the fix list, removing dirt anywhere on the car (glass, roof, trim, wheels, tyres) and loose leaves or debris lying on the car is part of that repair, NOT an artifact. Removing or adding a PART (antenna, mirror, roof rail, badge, wiper) is always an artifact.

When unsure whether something changed, say it changed (false, or list it in new_artifacts)."""


def build_judge_prompt(inspection: Inspection) -> str:
    fixes = "\n".join(f"  {n}. {i.type} on {i.location}" for n, i in enumerate(inspection.issues, 1)) or "  (nothing)"
    c = inspection.car_identity
    return JUDGE_PROMPT.format(
        fix_list=fixes,
        colour=c.colour,
        body_style=c.body_style,
        make=c.make_guess,
        plate="visible" if c.plate_visible else "not visible",
    )


def judge_failures(j: Judgement, expected_items: int = 0) -> list[str]:
    """§6.1: pass only if every identity field is true (or null), every fix-list item
    is repaired (one answer per item, none missing) and new_artifacts is empty."""
    failed = [f for f in IDENTITY_FIELDS if getattr(j, f) is False]
    answered = {r.item for r in j.repairs}
    if any(r.damage_still_visible for r in j.repairs) or not set(range(1, expected_items + 1)) <= answered:
        failed.append("repairs_done")
    if j.new_artifacts:
        failed.append("new_artifacts")
    return failed


async def judge(original: bytes, edited: bytes, edited_mime: str, inspection: Inspection, gemini: Gemini) -> Judgement:
    """One vision call (charged by the gateway). Raises ModelOutputInvalid on bad JSON."""
    images = [(original, "image/jpeg"), (edited, edited_mime)]
    return await gemini.vision_json(images, build_judge_prompt(inspection), Judgement, model=gemini.judge_model)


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
    sim = similarity(original, edited, settings.similarity_min, settings.similarity_max, settings.edge_similarity_min)
    if not sim.passed:
        return Verification(False, ("unchanged" if sim.reason == "unchanged" else "framing",), sim)
    try:
        j = await judge(original, edited, edited_mime, inspection, gemini)
    except ModelOutputInvalid:
        return Verification(False, ("judge_invalid",), sim)
    failed = judge_failures(j, len(inspection.issues))
    return Verification(not failed, tuple(failed), sim, j)
