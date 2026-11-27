"""Verifier calibration (§6, WORKFLOWS Stage 2): run verify() on labelled edits.

fixtures/calibration/ holds real edit outputs with a manual pass/fail label
(labels.json). Goal: zero manual fails get past verification. Vision calls
only (no edits), all through guards.charge, fixtures only.

    .venv\\Scripts\\python -m scripts.calibrate_verifier            # once
    .venv\\Scripts\\python -m scripts.calibrate_verifier --runs 3   # judge is not deterministic
"""

import asyncio
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.pipeline.gemini import Gemini, GeminiError
from app.pipeline.images import prepare
from app.pipeline.inspect import Inspection
from app.pipeline.verify import verify

ROOT = Path(__file__).resolve().parent.parent
CAL = ROOT / "fixtures" / "calibration"
CARS = ROOT / "fixtures" / "cars"


async def main(runs: int) -> int:
    settings = get_settings()
    gemini = Gemini(settings)
    labels = json.loads((CAL / "labels.json").read_text(encoding="utf-8"))
    leaked = blocked_good = errors = known = 0
    print(f"judge model: {settings.judge_model or settings.vision_model}\n")
    print(f"{'edited':22} {'manual':6} {'run':>3}  {'ssim':>5}  {'verify':6} failed / artifacts")
    for item in labels:
        original, _ = prepare((CARS / item["original"]).read_bytes())
        edited = (CAL / item["edited"]).read_bytes()
        inspection = Inspection.model_validate(item["inspection"])
        for r in range(1, runs + 1):
            try:
                v = await verify(original, edited, "image/jpeg", inspection, gemini, settings)
            except GeminiError as e:
                errors += 1
                print(f"{item['edited']:22} {item['manual']:6} {r:>3}  ERROR {e}")
                continue
            got = "pass" if v.passed else "fail"
            if item["manual"] == "borderline":
                mark = "border"
            elif item["manual"] == "fail" and v.passed and item.get("known_limit"):
                known += 1
                mark = "known"  # documented limit (DECISIONS.md), not counted as a leak
            elif item["manual"] == "fail" and v.passed:
                leaked += 1
                mark = "LEAK"
            elif item["manual"] == "pass" and not v.passed:
                blocked_good += 1
                mark = "strict"
            else:
                mark = "ok"
            arts = "; ".join(v.judgement.new_artifacts) if v.judgement else ""
            ssim = f"{v.similarity.score:.3f}" if v.similarity.score is not None else "-"
            print(f"{item['edited']:22} {item['manual']:6} {r:>3}  {ssim:>5}  {got:4} {mark:6} {','.join(v.failed)} {arts[:60]}")
    total = len(labels) * runs
    print(f"\n{leaked} bad outputs leaked, {known} known-limit passes, {blocked_good} good outputs blocked, {errors} errors, of {total} checks")
    return 1 if leaked or errors else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    runs = int(args[args.index("--runs") + 1]) if "--runs" in args else 1
    sys.exit(asyncio.run(main(runs)))
