"""Each user's last job, kept briefly for follow-ups (§2, §11).

"Try again" re-runs the edit on the same photo without a new inspection;
"Just the after photo" resends the verified edit on its own. Memory only,
never written to disk, dropped after TTL_SECONDS or on restart. One entry
per user: a new photo replaces the old one.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from app.pipeline.inspect import Inspection

TTL_SECONDS = 15 * 60


@dataclass
class LastJob:
    photo: bytes  # prepared (rotated, shrunk, metadata stripped)
    inspection: Inspection
    after: bytes | None = None  # verified edit, set only when a preview was sent
    at: float = field(default=0.0)


class Recent:
    def __init__(self, ttl: float = TTL_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl
        self._clock = clock
        self._jobs: dict[str, LastJob] = {}

    def put(self, wa_id: str, photo: bytes, inspection: Inspection) -> None:
        self._prune()
        self._jobs[wa_id] = LastJob(photo, inspection, None, self._clock())

    def set_after(self, wa_id: str, after: bytes) -> None:
        job = self.get(wa_id)
        if job is not None:
            job.after = after
            job.at = self._clock()  # a fresh preview restarts the window

    def get(self, wa_id: str) -> LastJob | None:
        self._prune()
        return self._jobs.get(wa_id)

    def _prune(self) -> None:
        cutoff = self._clock() - self._ttl
        for k in [k for k, j in self._jobs.items() if j.at < cutoff]:
            del self._jobs[k]

    def clear(self) -> None:
        self._jobs.clear()

    def __len__(self) -> int:
        return len(self._jobs)


recent = Recent()
