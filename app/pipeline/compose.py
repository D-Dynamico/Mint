"""Before/after composition and caption (§7).

One side-by-side image (reads better in chat than two messages), labelled
"Before" / "After" with a small "AI preview" footer. Long side at most
MAX_SIDE, JPEG ~85, under WhatsApp's 5 MB image limit. Caption: what was
fixed as a short list, then the AI-preview disclaimer.

The fix list comes from the inspection (what we asked the model to fix), not
the judge's `issues_fixed`, which claimed fixes on an unchanged photo in the
live check (session.md 2026-11-27).
"""

import io

from PIL import Image, ImageDraw, ImageFont

from app import replies
from app.pipeline.inspect import Inspection

MAX_SIDE = 2048
JPEG_QUALITY = 85
MAX_BYTES = 5 * 1024 * 1024  # WhatsApp image limit
CAPTION_LIMIT = 1024
GAP = 12
BAR_COLOUR = (20, 20, 20)
TEXT_COLOUR = (255, 255, 255)


def _font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def compose(before: bytes, after: bytes) -> bytes:
    """Side-by-side JPEG. `after` is resized to `before`'s size (verify() already checked the ratio)."""
    a = Image.open(io.BytesIO(before)).convert("RGB")
    b = Image.open(io.BytesIO(after)).convert("RGB")
    if b.size != a.size:
        b = b.resize(a.size, Image.Resampling.LANCZOS)
    w, h = a.size
    label = max(24, h // 14)
    footer = max(18, h // 24)
    canvas = Image.new("RGB", (w * 2 + GAP, label + h + footer), BAR_COLOUR)
    canvas.paste(a, (0, label))
    canvas.paste(b, (w + GAP, label))

    d = ImageDraw.Draw(canvas)
    big, small = _font(int(label * 0.6)), _font(int(footer * 0.6))
    for text, x0 in (("Before", 0), ("After", w + GAP)):
        d.text((x0 + w / 2, label / 2), text, fill=TEXT_COLOUR, font=big, anchor="mm")
    d.text((canvas.width / 2, label + h + footer / 2), "AI preview", fill=TEXT_COLOUR, font=small, anchor="mm")

    canvas.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    quality = JPEG_QUALITY
    while True:
        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=quality, optimize=True)
        if buf.tell() <= MAX_BYTES or quality <= 50:
            return buf.getvalue()
        quality -= 10


def after_only(after: bytes) -> bytes:
    """The repaired image alone, with a small "AI preview" label so it can't pass as a real photo (§7)."""
    img = Image.open(io.BytesIO(after)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    w, h = img.size
    size = max(14, min(w, h) // 28)
    font = _font(size)
    d = ImageDraw.Draw(img)
    pad = size // 2
    box = d.textbbox((0, 0), "AI preview", font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    x0, y0 = w - tw - 3 * pad, h - th - 3 * pad
    d.rectangle([x0, y0, w - pad, h - pad], fill=BAR_COLOUR)
    d.text((x0 + pad, y0 + pad - box[1]), "AI preview", fill=TEXT_COLOUR, font=font)
    quality = JPEG_QUALITY
    while True:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        if buf.tell() <= MAX_BYTES or quality <= 50:
            return buf.getvalue()
        quality -= 10


def caption(inspection: Inspection) -> str:
    """Short fix list + disclaimer, under WhatsApp's 1024-char caption limit."""
    lines = [f"- {replies.clean_model_text(i.type, 40)}, {replies.clean_model_text(i.location, 60)}" for i in inspection.issues]
    head = "Preview with these fixes:"
    tail = replies.DISCLAIMER
    budget = CAPTION_LIMIT - len(head) - len(tail) - 4
    kept: list[str] = []
    for line in lines:
        if sum(len(x) + 1 for x in kept) + len(line) + 1 > budget:
            kept.append("- and more")
            break
        kept.append(line)
    return "\n".join([head, *kept, "", tail])
