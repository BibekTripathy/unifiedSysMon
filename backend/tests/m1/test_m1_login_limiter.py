"""M1 item 11: LoginLimiter behaviour, bounds and thread safety."""
import threading

import pytest

import main


class _LazyModule:
    """modules.login_limiter is imported on first use, so a missing module fails each test."""

    def __getattr__(self, name):
        import importlib
        return getattr(importlib.import_module("modules.login_limiter"), name)


ll = _LazyModule()


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


MAX_FAILURES = 3
LOCKOUT = 100


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(clock):
    return ll.LoginLimiter(max_entries=3, max_failures=MAX_FAILURES, lockout_seconds=LOCKOUT,
                           clock=clock)


def fail(limiter, address, times=1):
    for _ in range(times):
        limiter.record_failure(address)


def lock_out(limiter, address):
    fail(limiter, address, MAX_FAILURES)
    assert limiter.seconds_blocked(address) > 0


def test_unknown_address_may_try(limiter):
    assert limiter.seconds_blocked("a") == 0
    assert len(limiter) == 0


def test_not_blocked_below_threshold(limiter):
    fail(limiter, "a", MAX_FAILURES - 1)
    assert limiter.seconds_blocked("a") == 0


def test_blocked_at_threshold_with_seconds_left(limiter, clock):
    fail(limiter, "a", MAX_FAILURES)
    wait = limiter.seconds_blocked("a")
    assert 0 < wait <= LOCKOUT + 1
    clock.advance(40)
    later = limiter.seconds_blocked("a")
    assert 0 < later < wait


def test_other_addresses_unaffected(limiter):
    lock_out(limiter, "a")
    assert limiter.seconds_blocked("b") == 0


def test_window_counts_from_first_failure(limiter, clock):
    fail(limiter, "a")
    clock.advance(60)
    fail(limiter, "a")
    clock.advance(LOCKOUT - 60 + 1)   # now > lockout after the first failure
    assert limiter.seconds_blocked("a") == 0
    fail(limiter, "a")                # starts a fresh window: one failure, not three
    assert limiter.seconds_blocked("a") == 0


def test_failures_inside_the_window_lock_out(limiter, clock):
    fail(limiter, "a")
    clock.advance(LOCKOUT - 1)
    fail(limiter, "a", MAX_FAILURES - 1)
    assert limiter.seconds_blocked("a") > 0


def test_lockout_expires_and_entry_is_forgotten(limiter, clock):
    lock_out(limiter, "a")
    clock.advance(LOCKOUT + 1)
    assert limiter.seconds_blocked("a") == 0
    assert len(limiter) == 0
    fail(limiter, "a", MAX_FAILURES - 1)
    assert limiter.seconds_blocked("a") == 0


def test_success_clears_the_count(limiter):
    fail(limiter, "a", MAX_FAILURES - 1)
    limiter.record_success("a")
    assert len(limiter) == 0
    fail(limiter, "a", MAX_FAILURES - 1)
    assert limiter.seconds_blocked("a") == 0


def test_success_on_unknown_address_is_harmless(limiter):
    limiter.record_success("never-seen")
    assert len(limiter) == 0


def test_eviction_takes_oldest_entry_that_is_not_locked_out(limiter, clock):
    lock_out(limiter, "a")                    # oldest, but locked out
    clock.advance(1)
    fail(limiter, "b", MAX_FAILURES - 1)      # oldest not locked out
    clock.advance(1)
    fail(limiter, "c", MAX_FAILURES - 1)
    fail(limiter, "d")                        # table is full: evicts b
    assert len(limiter) <= 3 + 1
    assert limiter.seconds_blocked("a") > 0   # lockout persists
    fail(limiter, "b")                        # b starts over: 1 failure, not 3
    assert limiter.seconds_blocked("b") == 0


def test_eviction_prefers_an_expired_entry(limiter, clock):
    lock_out(limiter, "a")                    # first failure at t0
    clock.advance(50)
    fail(limiter, "b", MAX_FAILURES - 1)
    fail(limiter, "c", MAX_FAILURES - 1)
    clock.advance(LOCKOUT - 50 + 1)           # a's window is over, b and c are still open
    fail(limiter, "d")                        # table full: the expired a goes first
    fail(limiter, "b")                        # b kept its count, so this locks it out
    assert limiter.seconds_blocked("b") > 0
    assert limiter.seconds_blocked("a") == 0


def test_full_table_of_lockouts_shares_one_overflow_entry(limiter):
    for address in ("a", "b", "c"):
        lock_out(limiter, address)
    fail(limiter, "x", MAX_FAILURES)
    assert limiter.seconds_blocked("x") > 0   # new addresses can be locked out too
    for address in ("a", "b", "c"):
        assert limiter.seconds_blocked(address) > 0
    assert len(limiter) <= 3 + 1


def test_flood_of_new_addresses_never_clears_a_lockout(limiter, clock):
    lock_out(limiter, "victim")
    for i in range(200):
        fail(limiter, f"flood-{i}")
        clock.advance(0.01)
        assert len(limiter) <= 3 + 1
        assert limiter.seconds_blocked("victim") > 0


def test_len_never_exceeds_max_entries_plus_one(limiter, clock):
    for i in range(50):
        fail(limiter, f"addr-{i}", MAX_FAILURES if i % 2 else 1)
        clock.advance(0.5)
        assert len(limiter) <= 3 + 1


def test_main_login_limiter_is_a_limiter_and_is_reset():
    assert isinstance(main.login_limiter, ll.LoginLimiter)
    fail(main.login_limiter, "203.0.113.9", main.MAX_LOGIN_FAILURES)
    assert main.login_limiter.seconds_blocked("203.0.113.9") > 0
    main.reset_runtime_state()
    assert len(main.login_limiter) == 0
    assert main.login_limiter.seconds_blocked("203.0.113.9") == 0


def test_threads_recording_failures_neither_raise_nor_miscount():
    limiter = ll.LoginLimiter(max_entries=50, max_failures=40, lockout_seconds=300)
    errors = []
    start = threading.Barrier(8)

    def worker(n):
        try:
            start.wait(timeout=10)
            for i in range(5):
                limiter.record_failure("shared")
                limiter.seconds_blocked("shared")
                limiter.record_failure(f"own-{n}-{i}")
                limiter.seconds_blocked(f"own-{n}-{i}")
                assert len(limiter) <= 50 + 1
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, errors
    assert len(limiter) <= 50 + 1
    assert limiter.seconds_blocked("shared") > 0  # 8 threads x 5 = 40 failures


def test_threaded_count_stops_one_short_of_the_limit():
    limiter = ll.LoginLimiter(max_entries=50, max_failures=40, lockout_seconds=300)
    threads = [threading.Thread(target=lambda: [limiter.record_failure("shared") for _ in range(5)])
               for _ in range(8)]
    threads[0] = threading.Thread(target=lambda: [limiter.record_failure("shared") for _ in range(4)])
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert limiter.seconds_blocked("shared") == 0  # 39 failures
    limiter.record_failure("shared")
    assert limiter.seconds_blocked("shared") > 0
