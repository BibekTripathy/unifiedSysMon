"""First-run setup code: the first account needs the one-time code from the server log."""
import threading
import time

import pytest

import main
import settings
from conftest import LOCAL_TOKEN, LOOPBACK_V6, SETUP_CODE

GOOD = "correct-horse-1"


@pytest.fixture(autouse=True)
def fixed_code(monkeypatch):
    """Use a code with a dash so the 'ignore spaces and dashes' rule is visible."""
    monkeypatch.setattr(settings, "SETUP_CODE", "ABCD-EFGH")


def register(client, code=None, username="admin", password=GOOD, **kw):
    data = {"username": username, "password": password}
    if code is not None:
        data["setup_code"] = code
    return client.post("/api/register", data=data, **kw)


def login(client, username="admin", password=GOOD):
    return client.post("/api/login", data={"username": username, "password": password})


# ---- the code is required ----

def test_missing_code_403(client):
    r = register(client)
    assert r.status_code == 403
    assert "setup code" in r.json()["detail"].lower()


def test_empty_code_403(client):
    r = register(client, code="")
    assert r.status_code == 403
    assert "setup code" in r.json()["detail"].lower()


def test_wrong_code_403(client):
    r = register(client, code="WXYZ-2345")
    assert r.status_code == 403
    assert "setup code" in r.json()["detail"].lower()


def test_wrong_code_creates_no_account(client, db_session):
    register(client, code="WXYZ-2345")
    assert main.count_users(db_session) == 0


def test_correct_code_creates_account_that_can_log_in(client):
    assert register(client, code="ABCD-EFGH").status_code == 200
    assert login(client).status_code == 200


@pytest.mark.parametrize("typed", ["abcd efgh", "ABCDEFGH", "abcd-efgh", " ABCD - EFGH ", "Abcd-Efgh"])
def test_code_ignores_case_spaces_and_dashes(client, typed):
    assert register(client, code=typed).status_code == 200


def test_code_check_comes_before_password_check(client):
    assert register(client, code="WXYZ-2345", password="short").status_code == 403


def test_correct_code_with_short_password_400(client):
    assert register(client, code="ABCD-EFGH", password="short").status_code == 400


def test_local_token_does_not_replace_code(client):
    r = register(client, headers={"Authorization": f"Bearer {LOCAL_TOKEN}"})
    assert r.status_code == 403


# ---- the code is ignored once an account exists ----

def test_code_ignored_once_accounts_exist(client):
    assert register(client, code="ABCD-EFGH").status_code == 200
    assert register(client, code="ABCD-EFGH", username="second").status_code == 401


# ---- brute-force limiter shared with /api/login ----

def _bad_codes(client, n):
    for _ in range(n):
        assert register(client, code="WXYZ-2345").status_code == 403


def test_bad_codes_lock_out_the_address(client):
    _bad_codes(client, main.MAX_LOGIN_FAILURES)
    assert register(client, code="WXYZ-2345").status_code == 429
    # Even the right code is refused while blocked.
    assert register(client, code="ABCD-EFGH").status_code == 429


def test_missing_codes_count_as_failures(client):
    for _ in range(main.MAX_LOGIN_FAILURES):
        assert register(client).status_code == 403
    assert register(client, code="ABCD-EFGH").status_code == 429


def test_lockout_does_not_affect_other_address(client, make_client):
    _bad_codes(client, main.MAX_LOGIN_FAILURES)
    assert register(client, code="ABCD-EFGH").status_code == 429
    other = make_client(LOOPBACK_V6)
    assert register(other, code="ABCD-EFGH").status_code == 200


def test_lockout_expires(client, monkeypatch):
    _bad_codes(client, main.MAX_LOGIN_FAILURES)
    assert register(client, code="ABCD-EFGH").status_code == 429
    real = time.monotonic
    offset = main.LOGIN_LOCKOUT_SECONDS + 10
    monkeypatch.setattr(time, "monotonic", lambda: real() + offset)
    assert register(client, code="ABCD-EFGH").status_code == 200


# ---- /api/info ----

def test_info_setup_required_without_accounts(client):
    data = client.get("/api/info").json()["data"]
    assert data["setup_required"] is True
    assert data["registration_open"] is True


def test_info_setup_not_required_with_accounts(client):
    assert register(client, code="ABCD-EFGH").status_code == 200
    data = client.get("/api/info").json()["data"]
    assert data["setup_required"] is False
    assert data["registration_open"] is False


# ---- race: both requests know the code, only one may win ----

def test_concurrent_first_registrations_with_code(make_client, db_session, monkeypatch):
    original_count_users = main.count_users
    barrier = threading.Barrier(2)

    def waiting_count_users(db):
        try:
            barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return original_count_users(db)

    monkeypatch.setattr(main, "count_users", waiting_count_users)

    clients = [make_client(), make_client()]
    statuses = [None, None]
    errors = []

    def go(i, username):
        try:
            statuses[i] = register(clients[i], code="ABCD-EFGH", username=username).status_code
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=go, args=(i, n)) for i, n in enumerate(["alice", "bob"])]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, errors
    assert sorted(statuses) == [200, 401]
    db_session.expire_all()
    assert original_count_users(db_session) == 1
