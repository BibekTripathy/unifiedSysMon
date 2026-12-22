import time

import pytest

import main
import settings
from conftest import LOCAL_TOKEN, LOOPBACK_V4, LOOPBACK_V6, REMOTE, SETUP_CODE

GOOD = "correct-horse-1"


def register(client, username="admin", password=GOOD, setup_code=SETUP_CODE, **kw):
    """Sends the setup code by default; pass setup_code=None to leave it out."""
    data = {"username": username, "password": password}
    if setup_code is not None:
        data["setup_code"] = setup_code
    return client.post("/api/register", data=data, **kw)


def login(client, username="admin", password=GOOD):
    return client.post("/api/login", data={"username": username, "password": password})


# ---- register ----

def test_first_account_needs_setup_code(client):
    assert register(client, setup_code=None).status_code == 403
    assert register(client).status_code == 200


def test_register_gated_after_first_account(client):
    assert register(client).status_code == 200
    # Even with the setup code, a second account needs a login.
    assert register(client, "second", setup_code=SETUP_CODE).status_code == 401


def test_register_allowed_with_jwt(logged_in_client):
    r = register(logged_in_client, "second")
    assert r.status_code == 200


def test_register_short_password_400(client):
    assert register(client, password="short").status_code == 400


def test_register_duplicate_username_400(logged_in_client):
    assert register(logged_in_client, "admin").status_code == 400


def test_count_users_returns_account_count(client, db_session):
    assert main.count_users(db_session) == 0
    assert register(client).status_code == 200
    assert main.count_users(db_session) == 1
    client.headers["Authorization"] = f"Bearer {login(client).json()['access_token']}"
    assert register(client, "second").status_code == 200
    db_session.expire_all()
    assert main.count_users(db_session) == 2


# ---- login ----

def test_login_success_returns_token(client):
    register(client)
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"


def test_login_wrong_password_401(client):
    register(client)
    assert login(client, password="wrong-password").status_code == 401


def test_login_unknown_user_401(client):
    assert login(client, "nobody").status_code == 401


def _fail(client, n):
    for _ in range(n):
        assert login(client, password="wrong-password").status_code == 401


def test_lockout_after_max_failures_even_with_correct_password(client):
    register(client)
    _fail(client, main.MAX_LOGIN_FAILURES)
    assert login(client, password="wrong-password").status_code == 429
    assert login(client).status_code == 429


def test_lockout_does_not_affect_other_address(client, make_client):
    register(client)
    _fail(client, main.MAX_LOGIN_FAILURES)
    assert login(client).status_code == 429
    other = make_client(LOOPBACK_V6)
    assert login(other).status_code == 200


def test_lockout_expires_with_time(client, monkeypatch):
    register(client)
    _fail(client, main.MAX_LOGIN_FAILURES)
    assert login(client).status_code == 429

    real = time.monotonic
    offset = main.LOGIN_LOCKOUT_SECONDS + 10
    monkeypatch.setattr(time, "monotonic", lambda: real() + offset)
    assert login(client).status_code == 200


def test_lockout_still_active_inside_window(client, monkeypatch):
    register(client)
    _fail(client, main.MAX_LOGIN_FAILURES)
    real = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + main.LOGIN_LOCKOUT_SECONDS - 60)
    assert login(client).status_code == 429


def test_successful_login_clears_failure_count(client):
    register(client)
    _fail(client, main.MAX_LOGIN_FAILURES - 1)
    assert login(client).status_code == 200
    # Count was cleared, so another run of failures below the limit is still not locked.
    _fail(client, main.MAX_LOGIN_FAILURES - 1)
    assert login(client).status_code == 200


# ---- /api/info ----

def test_info_fields_no_login(client):
    r = client.get("/api/info")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "success"
    data = body["data"]
    assert data["app"] == "unifiedSysMon"
    assert "version" in data
    assert "mode" in data
    assert isinstance(data["auth_required"], bool)
    assert isinstance(data["docker_available"], bool)
    assert isinstance(data["registration_open"], bool)


def test_info_registration_open_only_without_accounts(client):
    assert client.get("/api/info").json()["data"]["registration_open"] is True
    register(client)
    assert client.get("/api/info").json()["data"]["registration_open"] is False


def test_info_docker_unavailable_by_default(client):
    assert client.get("/api/info").json()["data"]["docker_available"] is False


def test_info_docker_available_follows_factory(client, fake_docker):
    assert client.get("/api/info").json()["data"]["docker_available"] is True


# ---- desktop token ----

def _containers(client, token=LOCAL_TOKEN):
    return client.get("/api/docker/containers", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize("addr", [LOOPBACK_V4, LOOPBACK_V6])
def test_desktop_token_accepted_on_loopback(make_client, fake_docker, addr, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    r = _containers(make_client(addr))
    assert r.status_code == 200
    assert r.json()["data"] == []


def test_desktop_token_refused_from_non_loopback(make_client, fake_docker, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    assert _containers(make_client(REMOTE)).status_code == 401


def test_wrong_desktop_token_refused_on_loopback(client, fake_docker, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    assert _containers(client, "not-the-token").status_code == 401


def test_protected_endpoint_requires_login(client, fake_docker):
    assert client.get("/api/docker/containers").status_code == 401
