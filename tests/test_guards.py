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


# --- §8.4 spend cap ---------------------------------------------------------

from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402

from app import guards  # noqa: E402
from app.guards import CapReached, GenerationPaused, SpendCap  # noqa: E402


class FakeDay:
    def __init__(self):
        self.d = date(2026, 11, 27)

    def __call__(self):
        return self.d


def caps(settings, edit=2, vision=3, enabled=True):
    return settings.model_copy(update={"daily_edit_cap": edit, "daily_vision_cap": vision, "generation_enabled": enabled})


def test_s8_4_cap_blocks_before_call(settings):
    s, cap, model_calls = caps(settings, edit=2), SpendCap(), []

    def paid_edit():
        cap.charge("edit", s)  # the guard runs first...
        model_calls.append(1)  # ...the "model" only after it allowed the call

    paid_edit()
    paid_edit()
    with pytest.raises(CapReached):
        paid_edit()
    assert len(model_calls) == 2
    assert cap.used("edit") == 2  # the refused call is not counted


def test_s8_4_edit_and_vision_counted_separately(settings):
    s, cap = caps(settings, edit=1, vision=3), SpendCap()
    cap.charge("edit", s)
    with pytest.raises(CapReached):
        cap.charge("edit", s)
    for _ in range(3):
        cap.charge("vision", s)
    with pytest.raises(CapReached) as e:
        cap.charge("vision", s)
    assert e.value.kind == "vision"


def test_s8_4_kill_switch_blocks_all_paid_calls(settings):
    s, cap = caps(settings, enabled=False), SpendCap()
    for kind in ("edit", "vision"):
        with pytest.raises(GenerationPaused):
            cap.charge(kind, s)
    assert cap.used("edit") == 0 and cap.used("vision") == 0


def test_s8_4_kill_switch_is_a_cap_reached(settings):
    # Callers catching CapReached also handle the kill switch (same §9 reply).
    assert issubclass(GenerationPaused, CapReached)


def test_s8_4_day_rollover_resets(settings):
    s, day = caps(settings, edit=1), FakeDay()
    cap = SpendCap(today=day)
    cap.charge("edit", s)
    with pytest.raises(CapReached):
        cap.charge("edit", s)
    day.d += timedelta(days=1)
    cap.charge("edit", s)
    assert cap.used("edit") == 1


def test_s8_4_zero_cap_blocks_everything(settings):
    with pytest.raises(CapReached):
        SpendCap().charge("edit", caps(settings, edit=0))


def test_s8_4_unknown_kind_rejected(settings):
    with pytest.raises(ValueError):
        SpendCap().charge("image", settings)


def test_s8_4_module_charge_uses_shared_counter(settings):
    guards.spend.reset()
    guards.charge("vision", settings)
    assert guards.spend.used("vision") == 1
    guards.spend.reset()


# --- §8.2 per-user lock, §8.3 rate limit ---

from app.guards import RateLimit, UserLock  # noqa: E402


def test_s8_2_second_acquire_refused_until_release():
    lock = UserLock()
    assert lock.acquire("a") and not lock.acquire("a") and lock.acquire("b")
    lock.release("a")
    assert lock.acquire("a")


def test_s8_2_busy_notice_once_per_burst_resets_on_release():
    lock = UserLock()
    lock.acquire("a")
    assert lock.first_busy_notice("a") and not lock.first_busy_notice("a")
    lock.release("a")
    lock.acquire("a")
    assert lock.first_busy_notice("a")


def test_s8_3_rate_limit_rolling_hour():
    now = [0.0]
    rl = RateLimit(clock=lambda: now[0])
    assert all(rl.allow("a", 5) for _ in range(5))
    assert not rl.allow("a", 5) and rl.allow("b", 5)
    now[0] = 3599
    assert not rl.allow("a", 5)
    now[0] = 3601
    assert rl.allow("a", 5)


def test_s8_3_refused_job_not_counted():
    now = [0.0]
    rl = RateLimit(clock=lambda: now[0])
    rl.allow("a", 1)
    for _ in range(10):
        rl.allow("a", 1)  # refused, must not extend the window
    now[0] = 3601
    assert rl.allow("a", 1)
