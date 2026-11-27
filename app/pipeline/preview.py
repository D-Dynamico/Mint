"""Edit + verify with one stricter retry (§5, §6, §6.3).

Shared by the worker and scripts/edit_fixtures.py so the live fixture run
exercises exactly the code users get. Max 2 edit calls per photo (§8.4).
Never returns a failed output as the result: `Preview.image` is set only
when an attempt passed verification.
"""

import logging
import time
from dataclasses import dataclass, field

from app.config import Settings
from app.pipeline.edit import edit
from app.pipeline.gemini import Gemini
from app.pipeline.inspect import Inspection
from app.pipeline.verify import Verification, verify
from app.textsafe import mask_numbers

log = logging.getLogger("mint.preview")

MAX_EDIT_ATTEMPTS = 2  # first try + one retry (§6.3, §8.4)


@dataclass(frozen=True)
class Attempt:
    number: int
    output: tuple[bytes, str] | None  # None: model returned no image (§9)
    verification: Verification | None  # None when there was no image
    seconds: float


@dataclass
class Preview:
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def image(self) -> bytes | None:
        """The verified edit, or None. Never a failed attempt's output."""
        for a in self.attempts:
            if a.verification is not None and a.verification.passed:
                return a.output[0]
        return None


async def generate(photo: bytes, inspection: Inspection, gemini: Gemini, settings: Settings) -> Preview:
    """Up to MAX_EDIT_ATTEMPTS edits; stops at the first that passes verify()."""
    preview = Preview()
    hints: list[str] | None = None
    for n in range(1, MAX_EDIT_ATTEMPTS + 1):
        t0 = time.monotonic()
        out = await edit(photo, inspection, gemini, hints)
        if out is None:  # §9: no image counts as a failed attempt
            preview.attempts.append(Attempt(n, None, None, time.monotonic() - t0))
            log.info("edit %d: no image", n)
            continue
        result = await verify(photo, out[0], out[1], inspection, gemini, settings)
        preview.attempts.append(Attempt(n, out, result, time.monotonic() - t0))
        sim = result.similarity
        log.info(
            "edit %d: %s sim=%s ssim=%s edge=%s failed=%s",
            n, "pass" if result.passed else "fail", sim.reason,
            f"{sim.score:.3f}" if sim.score is not None else "-",
            f"{sim.edge_score:.3f}" if sim.edge_score is not None else "-",
            ",".join(result.failed) or "-",
        )  # fmt: skip
        if result.judgement is not None and not result.passed:
            j = result.judgement
            reasons = "; ".join(j.new_artifacts) or "; ".join(j.differences)
            log.info("edit %d judge: %s", n, mask_numbers(" ".join(reasons.split()))[:300])
        if result.passed:
            break
        hints = result.retry_hints
    return preview
