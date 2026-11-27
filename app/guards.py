"""Guards (§8). All state in memory, single instance (DECISIONS.md).

Dedupe (§8.1) and the spend cap `charge()` (§8.4). Per-user lock (§8.2) and
rate limit (§8.3) land here next.
"""

import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Literal

from app.config import Settings, get_settings

DEDUPE_TTL_SECONDS = 24 * 60 * 60


class Dedupe:
    """Remembers message IDs for 24h (§8.1). Meta can deliver an event twice."""

    def __init__(self, ttl: float = DEDUPE_TTL_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl
        self._clock = clock
        self._seen: dict[str, float] = {}

    def first_time(self, message_id: str) -> bool:
        """True the first time an ID is seen, False for repeats. Marks it seen."""
        now = self._clock()
        self._prune(now)
        if message_id in self._seen:
            return False
        self._seen[message_id] = now
        return True

    def _prune(self, now: float) -> None:
        cutoff = now - self._ttl
        # Dicts keep insertion order, so the oldest entries come first.
        for mid, ts in list(self._seen.items()):
            if ts >= cutoff:
                break
            del self._seen[mid]

    def clear(self) -> None:
        self._seen.clear()

    def __len__(self) -> int:
        return len(self._seen)


dedupe = Dedupe()


# --- §8.4 spend cap and kill switch -----------------------------------------

PaidKind = Literal["edit", "vision"]


class CapReached(Exception):
    """A paid call was refused before it was made (§8.4)."""

    def __init__(self, kind: str, reason: str):
        super().__init__(f"{kind}: {reason}")
        self.kind = kind
        self.reason = reason


class GenerationPaused(CapReached):
    """GENERATION_ENABLED=false: no paid calls at all (§8.4 kill switch)."""


class SpendCap:
    """Counts paid calls per UTC day and refuses them BEFORE they happen (§8.4).

    A refused call is not counted. An allowed call is counted even if the
    model call then fails, because the provider may still bill it.
    """

    def __init__(self, today: Callable[[], date] = lambda: datetime.now(UTC).date()):
        self._today = today
        self._day = today()
        self._used: dict[str, int] = {"edit": 0, "vision": 0}
        self._lock = threading.Lock()

    def charge(self, kind: PaidKind, settings: Settings) -> None:
        caps = {"edit": settings.daily_edit_cap, "vision": settings.daily_vision_cap}
        if kind not in caps:
            raise ValueError(f"unknown paid call kind: {kind!r}")
        if not settings.generation_enabled:
            raise GenerationPaused(kind, "generation disabled")
        with self._lock:
            self._roll_day()
            if self._used[kind] >= caps[kind]:
                raise CapReached(kind, f"daily cap {caps[kind]} reached")
            self._used[kind] += 1

    def used(self, kind: PaidKind) -> int:
        with self._lock:
            self._roll_day()
            return self._used[kind]

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            self._used = {k: 0 for k in self._used}

    def reset(self) -> None:
        with self._lock:
            self._day = self._today()
            self._used = {k: 0 for k in self._used}


spend = SpendCap()


def charge(kind: PaidKind, settings: Settings | None = None) -> None:
    """Call immediately before EVERY paid model call (§8.4). Raises CapReached.

        guards.charge("vision")
        result = await gemini_vision(...)
    """
    spend.charge(kind, settings or get_settings())
