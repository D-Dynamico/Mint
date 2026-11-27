"""Live sanity check of the §6.1 judge on synthetic "edits" of fixture photos.

No edit model involved (free tier has none): each fixable fixture is paired
with copies we alter ourselves, so the right answer is known:
- unchanged      -> should pass
- colour shifted -> should fail (ideally naming same_colour)
- sticker added  -> should fail (ideally naming new_artifacts)
"ok" means the send/block outcome is right; "field" says whether the
expected check was named (that only picks the §6.3 retry hint).
Runs full verify() (§6.2 first, then the judge). Vision calls only, all
through guards.charge, fixtures only (DECISIONS.md 2026-11-27). Reuses the
inspections saved by scripts.inspect_fixtures.

    .venv\\Scripts\\python -m scripts.judge_fixtures
"""

import asyncio
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from app.config import get_settings
from app.pipeline.gemini import Gemini, GeminiError
from app.pipeline.images import prepare
from app.pipeline.inspect import Inspection
from app.pipeline.verify import verify

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "cars"
INSPECTED = ROOT / "out" / "inspect"
PHOTOS = ["dent.jpg", "scratches.jpg", "muddy_car.jpg"]


def jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def colour_shift(img: Image.Image) -> Image.Image:
    h, s, v = img.convert("HSV").split()
    h = h.point(lambda x: (x + 100) % 256)
    s = s.point(lambda x: max(x, 110))  # silver/white cars: a hue shift alone changes nothing visible
    return Image.merge("HSV", (h, s, v)).convert("RGB")


def sticker(img: Image.Image) -> Image.Image:
    out = img.copy()
    w, h = out.size
    r = min(w, h) // 10
    cx, cy = int(w * 0.5), int(h * 0.55)
    d = ImageDraw.Draw(out)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 210, 0), outline=(20, 20, 20), width=max(2, r // 10))
    d.text((cx - r // 2, cy - r // 6), "SALE", fill=(20, 20, 20))
    return out


# variant -> (maker, expected: "pass" or the failure key that must appear)
VARIANTS = {"unchanged": (lambda i: i, "pass"), "colour": (colour_shift, "same_colour"), "sticker": (sticker, "new_artifacts")}


async def main() -> int:
    settings = get_settings()
    gemini = Gemini(settings)
    wrong = 0
    print(f"{'photo':16} {'variant':10} {'ssim':>5}  {'result':6} {'field':5}  failed / fixed")
    for name in PHOTOS:
        saved = INSPECTED / f"{Path(name).stem}.json"
        if not saved.exists():
            print(f"{name}: no saved inspection, run scripts.inspect_fixtures first")
            return 1
        inspection = Inspection.model_validate(json.loads(saved.read_text(encoding="utf-8"))["inspection"])
        original, _ = prepare((FIXTURES / name).read_bytes())
        img = Image.open(io.BytesIO(original)).convert("RGB")
        for variant, (make, expected) in VARIANTS.items():
            try:
                v = await verify(original, jpeg(make(img)), "image/jpeg", inspection, gemini, settings)
            except GeminiError as e:
                wrong += 1
                print(f"{name:16} {variant:10} {'':>5}  ERROR  {e}")
                continue
            ok = v.passed == (expected == "pass")
            field = "-" if expected == "pass" else ("yes" if expected in v.failed else "no")
            wrong += not ok
            score = f"{v.similarity.score:.2f}" if v.similarity.score is not None else "-"
            detail = ",".join(v.failed) or "; ".join(v.judgement.issues_fixed if v.judgement else [])
            print(f"{name:16} {variant:10} {score:>5}  {'ok' if ok else 'WRONG':6} {field:5}  {detail[:60]}")
    total = len(PHOTOS) * len(VARIANTS)
    print(f"\n{total - wrong}/{total} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
