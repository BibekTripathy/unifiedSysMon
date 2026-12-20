"""
Scan limits: a per-user cap and a server-wide cap on running jobs, both configurable
through environment variables that are read on every request.
"""
import pytest

from modules import netscan, netscan_jobs
from modules.netscan_jobs import TooManyJobs

PER_USER = "UNIFIEDSYSMON_NETSCAN_MAX_JOBS_PER_USER"
TOTAL = "UNIFIEDSYSMON_NETSCAN_MAX_JOBS"
USER_MSG = "You already have"
SERVER_MSG = "The server is already running"


def start(c, target="10.0.0.1"):
    return c.post("/api/netscan", json={"targets": target, "ports": "22"})


def start_ok(c):
    r = start(c)
    assert r.status_code == 202, r.text
    return r.json()["data"]["id"]


def test_default_constants():
    """The documented defaults: 2 running scans per user, 8 on the whole server."""
    assert netscan_jobs.DEFAULT_MAX_JOBS_PER_USER == 2
    assert netscan_jobs.DEFAULT_MAX_JOBS == 8


def test_third_scan_of_one_user_gets_429(logged_in_client, blocking):
    """By default one user may run 2 scans; the 3rd is refused with the per-user message."""
    start_ok(logged_in_client)
    start_ok(logged_in_client)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(USER_MSG)


def test_other_user_not_blocked_by_a_full_user(logged_in_client, second_user_client, blocking):
    """One user at their limit must not stop another user from scanning."""
    start_ok(logged_in_client)
    start_ok(logged_in_client)
    assert start(logged_in_client).status_code == 429
    start_ok(second_user_client)


def test_global_cap_and_per_user_message_order(logged_in_client, second_user_client,
                                               blocking, monkeypatch):
    """With a server cap of 3: B hits the server message, A (also at own limit) the user message."""
    monkeypatch.setenv(TOTAL, "3")
    start_ok(logged_in_client)
    start_ok(logged_in_client)
    start_ok(second_user_client)
    r = start(second_user_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(SERVER_MSG)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(USER_MSG)


def test_per_user_limit_is_configurable_and_read_per_request(logged_in_client, blocking,
                                                             monkeypatch):
    """Changing the variable between requests applies at once, no restart."""
    monkeypatch.setenv(PER_USER, "1")
    start_ok(logged_in_client)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(USER_MSG)
    monkeypatch.setenv(PER_USER, "3")
    start_ok(logged_in_client)
    start_ok(logged_in_client)
    assert start(logged_in_client).status_code == 429


@pytest.mark.parametrize("bad", ["abc", "0", "-3", "", "1.5"])
def test_invalid_limits_fall_back_to_defaults(logged_in_client, blocking, monkeypatch, bad):
    """A bad value means the default (2 per user, 8 total): never a 500."""
    monkeypatch.setenv(PER_USER, bad)
    monkeypatch.setenv(TOTAL, bad)
    start_ok(logged_in_client)
    start_ok(logged_in_client)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(USER_MSG)


def test_invalid_total_limit_falls_back_to_8(logged_in_client, blocking, monkeypatch):
    """A bad server cap still enforces the default of 8."""
    monkeypatch.setenv(PER_USER, "20")
    monkeypatch.setenv(TOTAL, "nonsense")
    for _ in range(8):
        start_ok(logged_in_client)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(SERVER_MSG)


def test_cancel_frees_a_per_user_slot(logged_in_client, blocking):
    """DELETE on a running job lets the owner start another one at once."""
    ids = [start_ok(logged_in_client), start_ok(logged_in_client)]
    assert start(logged_in_client).status_code == 429
    assert logged_in_client.delete(f"/api/netscan/{ids[0]}").status_code == 200
    start_ok(logged_in_client)


def test_cancel_frees_a_global_slot(logged_in_client, second_user_client, blocking, monkeypatch):
    """Cancelling a job of user A frees server capacity for user B."""
    monkeypatch.setenv(TOTAL, "2")
    a1 = start_ok(logged_in_client)
    start_ok(logged_in_client)
    r = start(second_user_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(SERVER_MSG)
    assert logged_in_client.delete(f"/api/netscan/{a1}").status_code == 200
    start_ok(second_user_client)


def test_finished_jobs_do_not_count(logged_in_client, fast_connect, wait_state):
    """Only running jobs count: finished ones leave the slots free."""
    for _ in range(4):
        job_id = start_ok(logged_in_client)
        wait_state(logged_in_client, job_id, {"completed"})


def test_default_global_cap_is_8(logged_in_client, blocking, monkeypatch):
    """With the per-user limit out of the way, the 9th running scan hits the server cap."""
    monkeypatch.setenv(PER_USER, "20")
    for _ in range(8):
        start_ok(logged_in_client)
    r = start(logged_in_client)
    assert r.status_code == 429
    assert r.json()["detail"].startswith(SERVER_MSG)


def test_job_manager_start_limits_directly(job_manager, blocking):
    """JobManager.start takes max_per_user and max_total and raises TooManyJobs with the two messages."""
    plan = netscan.build_plan("10.0.0.1", "22")

    def go(owner, **limits):
        return job_manager.start(owner, plan, "10.0.0.1", "22", 10, 500, False, **limits)

    go(1, max_per_user=2, max_total=3)
    go(1, max_per_user=2, max_total=3)
    with pytest.raises(TooManyJobs) as exc:
        go(1, max_per_user=2, max_total=3)
    assert str(exc.value).startswith(USER_MSG)

    go(2, max_per_user=2, max_total=3)
    with pytest.raises(TooManyJobs) as exc:
        go(2, max_per_user=2, max_total=3)
    assert str(exc.value).startswith(SERVER_MSG)

    # A different owner is not counted against owner 3's own limit, only the total.
    with pytest.raises(TooManyJobs) as exc:
        go(3, max_per_user=2, max_total=3)
    assert str(exc.value).startswith(SERVER_MSG)
    # Raising the total lets owner 3 in.
    go(3, max_per_user=2, max_total=4)
