"""Guards (§8). All state in memory, single instance (DECISIONS.md).

Stage 1 has dedupe only (§8.1). Per-user lock (§8.2), rate limit (§8.3) and
the spend cap `charge()` (§8.4) land here in later stages.
"""

import time
from collections.abc import Callable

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
