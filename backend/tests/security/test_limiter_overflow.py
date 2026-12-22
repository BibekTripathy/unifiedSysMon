"""
S11/S3 follow-up: the shared overflow entry of a full LoginLimiter.

When every table entry is locked out, new addresses are counted together. A successful
login must give back its own attempt there, and nothing else.
"""
import pytest

from modules.login_limiter import LoginLimiter

MAX_FAILURES = 3


@pytest.fixture
def now():
    return [1000.0]


@pytest.fixture
def limiter(now):
    """A limiter whose two table entries are both locked out."""
    limiter = LoginLimiter(max_entries=2, max_failures=MAX_FAILURES, lockout_seconds=60,
                           clock=lambda: now[0])
    for address in ("192.0.2.1", "192.0.2.2"):
        for _ in range(MAX_FAILURES):
            limiter.record_failure(address)
    return limiter


def log_in(limiter, address):
    """A password check that turns out to be right."""
    assert limiter.begin_attempt(address) == 0
    limiter.record_success(address)


def test_successful_logins_never_lock_anyone_out(limiter):
    for i in range(1, 5 * MAX_FAILURES):
        log_in(limiter, f"198.51.100.{i}")
    assert limiter.seconds_blocked("203.0.113.1") == 0


def test_one_user_logging_in_again_and_again(limiter):
    for _ in range(5 * MAX_FAILURES):
        log_in(limiter, "198.51.100.1")


def test_a_success_leaves_the_failures_as_they_were(limiter):
    for i in range(MAX_FAILURES - 1):
        limiter.record_failure(f"198.51.100.{i}")

    log_in(limiter, "203.0.113.1")

    assert limiter.seconds_blocked("203.0.113.2") == 0
    limiter.record_failure("203.0.113.3")  # the last one allowed
    assert limiter.seconds_blocked("203.0.113.4") > 0


def test_a_success_between_other_attempts_gives_back_only_its_own(limiter):
    limiter.record_failure("198.51.100.1")
    assert limiter.begin_attempt("203.0.113.1") == 0  # will succeed
    assert limiter.begin_attempt("198.51.100.2") == 0  # will fail
    limiter.record_success("203.0.113.1")

    assert limiter.seconds_blocked("203.0.113.9") == 0
    limiter.record_failure("198.51.100.3")
    assert limiter.seconds_blocked("203.0.113.9") > 0


def test_failures_in_the_overflow_entry_still_lock(limiter):
    for i in range(MAX_FAILURES):
        assert limiter.begin_attempt(f"198.51.100.{i}") == 0
    assert limiter.begin_attempt("203.0.113.1") > 0
    assert limiter.seconds_blocked("203.0.113.2") > 0


def test_a_success_does_not_unlock_the_overflow_entry_for_others(limiter):
    for i in range(MAX_FAILURES - 1):
        limiter.record_failure(f"198.51.100.{i}")
    log_in(limiter, "203.0.113.1")
    log_in(limiter, "203.0.113.1")
    limiter.record_failure("198.51.100.9")
    assert limiter.seconds_blocked("203.0.113.1") > 0


def test_table_entries_stay_locked(limiter):
    log_in(limiter, "203.0.113.1")
    assert limiter.seconds_blocked("192.0.2.1") > 0
    assert limiter.seconds_blocked("192.0.2.2") > 0
