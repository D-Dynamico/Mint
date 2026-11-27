"""Save rejected previews locally for manual review (§6, §11). OFF by default.

Only for the testing phase while the developer is the only user: shows
whether a §6.3 refusal was right (bad edit) or wrong (good edit blocked),
which is the evidence for retuning thresholds (DECISIONS.md 2026-11-28).

- DEBUG_SAVE_FAILED=true to enable. A warning is logged at startup while on.
- Saves the prepared original (already rotated, metadata stripped) and each
  failed attempt, plus a JSON summary. No phone number or message ID in
  file names or JSON.
- Folders older than RETENTION_DAYS are deleted on every save.
- out/ is gitignored. Never enable on a deployed instance.
"""

import json
import logging
import shutil
import time
import uuid
from pathlib import Path

from app.config import Settings
from app.pipeline.inspect import Inspection
from app.pipeline.preview import Preview
from app.textsafe import mask_numbers

log = logging.getLogger("mint.debug")

ROOT = Path(__file__).resolve().parent.parent / "out" / "failed"
RETENTION_DAYS = 7


def warn_if_enabled(settings: Settings) -> None:
    if settings.debug_save_failed:
        log.warning("DEBUG_SAVE_FAILED is ON: rejected user photos are saved to %s. Turn off before others test.", ROOT)


def _prune(root: Path, now: float) -> None:
    if not root.exists():
        return
    cutoff = now - RETENTION_DAYS * 86400
    for d in root.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


def save_failed(photo: bytes, inspection: Inspection, preview: Preview, settings: Settings, root: Path | None = None) -> Path | None:
    """Write one folder per rejected photo. Never raises: debugging must not break a reply."""
    if not settings.debug_save_failed:
        return None
    root = root or ROOT
    try:
        now = time.time()
        _prune(root, now)
        folder = root / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        (folder / "original.jpg").write_bytes(photo)
        attempts = []
        for a in preview.attempts:
            row = {"try": a.number, "seconds": round(a.seconds, 1), "image": a.output is not None}
            if a.output is not None:
                ext = ".png" if a.output[1] == "image/png" else ".jpg"
                (folder / f"try{a.number}{ext}").write_bytes(a.output[0])
                v = a.verification
                row |= {
                    "similarity": v.similarity.reason,
                    "ssim": v.similarity.score,
                    "edge": v.similarity.edge_score,
                    "failed": list(v.failed),
                    "judge": v.judgement.model_dump() if v.judgement else None,
                }
            attempts.append(row)
        summary = {"inspection": inspection.model_dump(), "attempts": attempts}
        (folder / "summary.json").write_text(mask_numbers(json.dumps(summary, indent=2)), encoding="utf-8")
        return folder
    except Exception as e:  # noqa: BLE001
        log.error("could not save failed preview: %s", e)
        return None
