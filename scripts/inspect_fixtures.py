"""Run real §4 inspection on fixtures/cars/* and save results to out/inspect/.

Live check (WORKFLOWS.md Stage 2: "Inspection returns valid JSON on all
fixtures"). Costs one vision call per photo, all through guards.charge.
Only reads fixtures/cars/: user photos never go through the free tier
(DECISIONS.md 2026-11-27).

    .venv\\Scripts\\python -m scripts.inspect_fixtures
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from app.config import get_settings
from app.pipeline.gemini import Gemini, GeminiError
from app.pipeline.images import UnreadableImage, prepare
from app.pipeline.inspect import decide, inspect

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "cars"
OUT = ROOT / "out" / "inspect"
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


async def main() -> int:
    photos = sorted(p for p in FIXTURES.iterdir() if p.suffix.lower() in MIME)
    if not photos:
        print(f"No photos in {FIXTURES}")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    gemini = Gemini(get_settings())
    failures = 0
    print(f"{'photo':28} {'verdict':12} {'secs':>5}  issues / reason")
    for p in photos:
        t0 = time.monotonic()
        try:
            image, mime = prepare(p.read_bytes())  # rotate, shrink, strip metadata
            result = await inspect(image, mime, gemini)
        except (GeminiError, UnreadableImage) as e:
            failures += 1
            print(f"{p.name:28} {'INVALID':12} {time.monotonic() - t0:5.1f}  {e}")
            continue
        verdict = decide(result)
        (OUT / f"{p.stem}.json").write_text(
            json.dumps({"verdict": verdict.code, "inspection": result.model_dump()}, indent=2), encoding="utf-8"
        )
        detail = ", ".join(f"{i.type}@{i.location}({i.severity[0]})" for i in result.issues) or result.reason
        print(f"{p.name:28} {verdict.code:12} {time.monotonic() - t0:5.1f}  {detail[:90]}")
    print(f"\n{len(photos) - failures}/{len(photos)} valid JSON. Details in {OUT.relative_to(ROOT)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
