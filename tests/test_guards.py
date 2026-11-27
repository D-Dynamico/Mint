"""§8.1 dedupe."""

from app.guards import Dedupe


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_s8_1_first_time_then_duplicate():
    d = Dedupe()
    assert d.first_time("wamid.A")
    assert not d.first_time("wamid.A")
    assert d.first_time("wamid.B")


def test_s8_1_entries_expire_after_ttl():
    clock = FakeClock()
    d = Dedupe(ttl=60, clock=clock)
    d.first_time("wamid.A")
    clock.t += 59
    assert not d.first_time("wamid.A")
    clock.t += 2  # now 61s after first sight
    assert d.first_time("wamid.A")


def test_s8_1_old_entries_are_pruned():
    clock = FakeClock()
    d = Dedupe(ttl=60, clock=clock)
    for i in range(5):
        d.first_time(f"wamid.{i}")
    clock.t += 61
    d.first_time("wamid.new")
    assert len(d) == 1
