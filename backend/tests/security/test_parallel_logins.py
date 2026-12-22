"""S3: guesses sent at the same moment must not all get past the lockout."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import auth
import main
from conftest import LOOPBACK_V4, SETUP_CODE
from modules.login_limiter import LoginLimiter

PASSWORD = "correct-horse-1"
PARALLEL = 25


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_limiter(clock=None):
    return LoginLimiter(max_failures=3, lockout_seconds=100, clock=clock)


def test_begin_attempt_blocks_after_max_failures():
    limiter = make_limiter(Clock())

    assert [limiter.begin_attempt("a") for _ in range(3)] == [0, 0, 0]
    wait = limiter.begin_attempt("a")

    assert isinstance(wait, int)
    assert 0 < wait <= 101
    assert limiter.begin_attempt("b") == 0  # other addresses are unaffected


def test_lockout_ends_and_blocked_attempts_do_not_extend_it():
    clock = Clock()
    limiter = make_limiter(clock)
    for _ in range(3):
        limiter.begin_attempt("a")

    first_wait = limiter.begin_attempt("a")
    clock.now += 60
    later_wait = limiter.begin_attempt("a")
    assert 0 < later_wait < first_wait

    clock.now += 41  # past the window that began with the first attempt
    assert limiter.begin_attempt("a") == 0


def test_success_clears_the_attempts():
    limiter = make_limiter(Clock())
    for _ in range(3):
        limiter.begin_attempt("a")

    limiter.record_success("a")

    assert [limiter.begin_attempt("a") for _ in range(3)] == [0, 0, 0]


def test_simultaneous_attempts_are_counted_in_one_step():
    limiter = LoginLimiter(max_failures=10, lockout_seconds=300)
    start = threading.Barrier(50)

    def attempt(_):
        start.wait(timeout=10)
        return limiter.begin_attempt("a")

    with ThreadPoolExecutor(max_workers=50) as pool:
        waits = list(pool.map(attempt, range(50)))

    assert waits.count(0) == 10


def test_parallel_wrong_logins_cannot_beat_the_lockout(make_client, monkeypatch):
    clients = [make_client(LOOPBACK_V4) for _ in range(PARALLEL)]
    r = clients[0].post("/api/register", data={"username": "admin", "password": PASSWORD,
                                               "setup_code": SETUP_CODE})
    assert r.status_code == 200

    def slow_wrong_password(plain, hashed):
        time.sleep(0.1)  # stands in for bcrypt: the window in which guesses overlap
        return False

    monkeypatch.setattr(auth, "verify_password", slow_wrong_password)
    start = threading.Barrier(PARALLEL)

    def guess(client):
        start.wait(timeout=10)
        return client.post("/api/login",
                           data={"username": "admin", "password": "wrong-password"}).status_code

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        statuses = list(pool.map(guess, clients))

    assert statuses.count(401) <= main.MAX_LOGIN_FAILURES
    assert statuses.count(401) + statuses.count(429) == PARALLEL
