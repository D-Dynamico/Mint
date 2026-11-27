"""Live §5/§6 run on fixtures: inspect, edit, verify, retry, compose.

Saves every attempt for manual review (WORKFLOWS.md Stage 2 "outputs saved
under out/"):
    out/edit/<stem>_try<n>.jpg     raw edit output (padding already cropped)
    out/edit/<stem>_preview.jpg    composed before/after, only if verified
    out/edit/<stem>.json           inspection, per-attempt SSIM, judge, timings
Uses app.pipeline.preview.generate, the same code the worker runs. All
paid calls go through guards.charge. Fixtures only.

    .venv\\Scripts\\python -m scripts.edit_fixtures              # fixable fixtures
    .venv\\Scripts\\python -m scripts.edit_fixtures dent.jpg     # just these
    .venv\\Scripts\\python -m scripts.edit_fixtures --tag run1   # save under out/edit/run1/
"""

import asyncio
import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

from app.config import get_settings
from app.pipeline import compose
from app.pipeline.gemini import Gemini, GeminiError
from app.pipeline.images import prepare
from app.pipeline.inspect import decide, inspect
from app.pipeline.preview import generate

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "cars"
OUT = ROOT / "out" / "edit"
DEFAULT = ["dent.jpg", "scratches.jpg", "muddy_car.jpg", "faded_headlights.jpg", "scratish_dent.jpeg"]  # verdict "fixable" in the inspection run


def size(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


async def run_one(name: str, gemini: Gemini, settings, out: Path) -> bool:
    stem = Path(name).stem
    t0 = time.monotonic()
    photo, _ = prepare((FIXTURES / name).read_bytes())
    inspection = await inspect(photo, "image/jpeg", gemini)
    verdict = decide(inspection)
    record = {"photo": name, "size": size(photo), "verdict": verdict.code, "inspection": inspection.model_dump(), "attempts": []}
    if not verdict.proceed:
        print(f"{name:16} stop: {verdict.code}")
        (out / f"{stem}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        return False

    preview = await generate(photo, inspection, gemini, settings)
    for a in preview.attempts:
        row = {"try": a.number, "seconds": round(a.seconds, 1), "image": a.output is not None}
        if a.output is not None:
            (out / f"{stem}_try{a.number}.jpg").write_bytes(a.output[0])
            v = a.verification
            row |= {
                "out_size": size(a.output[0]),
                "mime": a.output[1],
                "ssim": v.similarity.score,
                "edge": v.similarity.edge_score,
                "similarity": v.similarity.reason,
                "passed": v.passed,
                "failed": list(v.failed),
                "judge": v.judgement.model_dump() if v.judgement else None,
            }
        record["attempts"].append(row)
        ssim = f"{row['ssim']:.3f}" if row.get("ssim") is not None else "-"
        edge = f"{row['edge']:.3f}" if row.get("edge") is not None else "-"
        status = "no image" if not row["image"] else ("PASS" if row["passed"] else f"fail {row['similarity']} " + ",".join(row["failed"]))
        print(f"{name:22} try {a.number}  {a.seconds:5.1f}s  ssim {ssim}  edge {edge}  {status}")

    if preview.image is not None:
        (out / f"{stem}_preview.jpg").write_bytes(compose.compose(photo, preview.image))
    record["sent"] = preview.image is not None
    record["total_seconds"] = round(time.monotonic() - t0, 1)
    (out / f"{stem}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"{name:16} => {'preview' if record['sent'] else 'NOT CONFIDENT'} in {record['total_seconds']}s (input {record['size']})")
    return record["sent"]


async def main(names: list[str], tag: str | None = None) -> int:
    out = OUT / tag if tag else OUT
    out.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    gemini = Gemini(settings)
    sent = errors = 0
    for name in names:
        try:
            sent += await run_one(name, gemini, settings, out)
        except GeminiError as e:
            errors += 1
            print(f"{name:16} ERROR {e}")
    print(f"\n{sent}/{len(names)} previews verified, {errors} errors. Review {out.relative_to(ROOT)}")
    return 1 if errors else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    tag = None
    if "--tag" in args:
        i = args.index("--tag")
        tag = args[i + 1]
        del args[i : i + 2]
    sys.exit(asyncio.run(main(args or DEFAULT, tag)))
