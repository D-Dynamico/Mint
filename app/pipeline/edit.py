"""Image edit step (§5): prompt from the inspection, one edit call.

Prompt rules from docs/PRESERVATION_RULES.md §5: a fix list (each detected
issue and where), the full "must never change" list plus the inspected colour
and body style, and the fixed closing line. The §6.3 retry adds what failed.

Aspect ratio: the edit model only outputs a fixed set of ratios. We ask for
the nearest one. If the photo is more than ASPECT_TOLERANCE away from it,
we pad it to that ratio with a neutral border and crop the border back off
the result, so the output matches the photo's framing exactly (§6.2) and
nothing of the user's photo is cut away (DECISIONS.md 2026-11-27).
"""

import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

from app.pipeline.gemini import Gemini
from app.pipeline.inspect import Inspection
from app.pipeline.verify import ASPECT_TOLERANCE

# Ratios ImageConfig.aspect_ratio accepts (google-genai 3.6.1 types.ImageConfig, API.md).
SUPPORTED_RATIOS = {
    "1:1": 1.0, "2:3": 2 / 3, "3:2": 3 / 2, "3:4": 3 / 4, "4:3": 4 / 3,
    "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9,
}  # fmt: skip
PAD_COLOUR = (128, 128, 128)

MUST_NOT_CHANGE = [
    "make, model, trim and body style",
    "paint colour and finish (gloss, matte or metallic), the exact shade",
    "wheels: design, size and colour (clean them, never replace them)",
    "badges, logos and the number plate (text and position)",
    "camera angle, framing and crop: show nothing that is outside the original frame",
    # Quality gate 2026-11-27: a door was redrawn into a new wheel arch, a red light was added.
    "body shape: every panel line, door edge, wheel arch and wheel stays exactly where it is",
    "lights, mirrors and roof items: add none, remove none, keep their colour",
    "background, surroundings, lighting direction and time of day",
    "aftermarket parts in the original (spoilers, roof racks, stickers)",
]

CLOSING = "Change nothing that is not on the fix list. Output the same photo with only these repairs."


def build_prompt(inspection: Inspection, retry_hints: list[str] | None = None, padded: bool = False) -> str:
    """§5 prompt. `retry_hints` (from Verification.retry_hints) makes it the §6.3 stricter prompt."""
    c = inspection.car_identity
    fixes = "\n".join(f"- {i.type} on the {i.location} ({i.severity})" for i in inspection.issues)
    keep = "\n".join(f"- {k}" for k in MUST_NOT_CHANGE)
    if not c.plate_visible:
        # Live run 2026-11-27: on a muddy SUV with no plate the model invented a "DEFENDER" plate.
        keep += "\n- there is no number plate visible in the photo: do not add one, and add no text anywhere"
    parts = [
        "Edit this photo of a car to show it professionally refurbished.",
        f"Fix list (repair only these, and repair every one of them completely):\n{fixes}",
        # Live 2026-11-28: damage on two doors, only the worse door was repaired.
        "Every item on the fix list must be fully repaired, including panels near the edge of the photo. "
        "Do not leave any listed scratch or dent half done.",
        f"Must never change:\n{keep}\n- this is a {c.colour} {c.body_style}: keep exactly that colour and body style",
    ]
    if padded:
        parts.append("The plain grey border around the photo is padding: leave it plain grey, do not extend the scene into it.")
    if retry_hints:
        hints = "\n".join(f"- {h}" for h in retry_hints)
        parts.append(f"A previous attempt failed these checks, so be extra strict:\n{hints}")
    parts.append(CLOSING)
    return "\n\n".join(parts)


def nearest_ratio(width: int, height: int) -> str:
    r = width / height
    return min(SUPPORTED_RATIOS, key=lambda k: abs(SUPPORTED_RATIOS[k] - r) / r)


@dataclass(frozen=True)
class Framed:
    image: bytes  # what the edit model gets (JPEG)
    ratio: str  # requested output ratio
    box: tuple[float, float, float, float] | None  # photo's area inside the padding, as fractions; None if not padded


def frame(photo: bytes) -> Framed:
    """Fit a prepared JPEG to the nearest supported ratio, padding only if needed."""
    with Image.open(io.BytesIO(photo)) as img:
        w, h = img.size
        ratio = nearest_ratio(w, h)
        target = SUPPORTED_RATIOS[ratio]
        if abs(target - w / h) / (w / h) <= ASPECT_TOLERANCE:
            return Framed(photo, ratio, None)
        if target > w / h:  # too tall for the ratio: pad left and right
            pw, ph = round(h * target), h
        else:  # too wide: pad top and bottom
            pw, ph = w, round(w / target)
        x, y = (pw - w) // 2, (ph - h) // 2
        canvas = Image.new("RGB", (pw, ph), PAD_COLOUR)
        canvas.paste(img.convert("RGB"), (x, y))
        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=90)
        return Framed(buf.getvalue(), ratio, (x / pw, y / ph, (x + w) / pw, (y + h) / ph))


def unframe(edited: bytes, framed: Framed) -> tuple[bytes, str] | None:
    """Crop the padding back off the edit. Returns JPEG, or None if unreadable."""
    if framed.box is None:
        return None
    try:
        with Image.open(io.BytesIO(edited)) as img:
            w, h = img.size
            l, t, r, b = framed.box
            out = img.convert("RGB").crop((round(l * w), round(t * h), round(r * w), round(b * h)))
            buf = io.BytesIO()
            out.save(buf, format="JPEG", quality=90)
            return buf.getvalue(), "image/jpeg"
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return None


async def edit(
    photo: bytes, inspection: Inspection, gemini: Gemini, retry_hints: list[str] | None = None
) -> tuple[bytes, str] | None:
    """One edit call (charged by the gateway). `photo` is the prepared JPEG.

    Returns (image, mime) in the photo's own framing, or None if the model
    returned no image. The caller verifies the result against `photo` (§6).
    """
    framed = frame(photo)
    prompt = build_prompt(inspection, retry_hints, padded=framed.box is not None)
    out = await gemini.edit_photo(framed.image, "image/jpeg", prompt, aspect_ratio=framed.ratio)
    if out is None or framed.box is None:
        return out
    return unframe(out[0], framed)
