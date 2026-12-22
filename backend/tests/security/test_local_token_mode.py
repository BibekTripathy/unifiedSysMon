"""S19: the desktop token works in desktop mode only. The tests run in server mode."""
import logging

import pytest
from fastapi.testclient import TestClient

import main
import settings
from conftest import LOCAL_TOKEN, LOOPBACK_V4, LOOPBACK_V6, REMOTE, SETUP_CODE

PASSWORD = "correct-horse-1"
NAME = "UNIFIEDSYSMON_LOCAL_TOKEN"
# A token that cannot appear in a message by accident.
SECRET_TOKEN = "zzq-desktop-token-that-must-not-be-logged"


def bearer(token=LOCAL_TOKEN):
    return {"Authorization": f"Bearer {token}"}


def get_netscan(client, token=LOCAL_TOKEN):
    return client.get("/api/netscan", headers=bearer(token))


def register(client, username="admin", **kw):
    data = {"username": username, "password": PASSWORD, "setup_code": SETUP_CODE}
    return client.post("/api/register", data=data, **kw)


# ---- server mode ----

@pytest.mark.parametrize("path", ["/api/netscan", "/api/docker/containers"])
@pytest.mark.parametrize("address", [LOOPBACK_V4, LOOPBACK_V6, REMOTE])
def test_server_mode_refuses_the_desktop_token(make_client, fake_docker, address, path):
    r = make_client(address).get(path, headers=bearer())

    assert r.status_code == 401
    assert r.json() == {"detail": "Could not validate credentials"}


def test_server_mode_desktop_token_cannot_log_out(client):
    assert client.post("/api/logout", headers=bearer()).status_code == 401


def test_server_mode_desktop_token_cannot_add_an_account(client):
    assert register(client).status_code == 200

    assert register(client, "second", headers=bearer()).status_code == 401


def test_the_mode_is_checked_on_every_request(client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    assert get_netscan(client).status_code == 200

    monkeypatch.setattr(settings, "IS_DESKTOP", False)
    assert get_netscan(client).status_code == 401

    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    assert get_netscan(client).status_code == 200


def test_server_mode_login_still_works(client):
    assert register(client).status_code == 200
    r = client.post("/api/login", data={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200

    assert get_netscan(client, r.json()["access_token"]).status_code == 200


# ---- desktop mode ----

@pytest.mark.parametrize("address", [LOOPBACK_V4, LOOPBACK_V6])
def test_desktop_mode_accepts_the_token_from_loopback(make_client, monkeypatch, address):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)

    assert get_netscan(make_client(address)).status_code == 200


def test_desktop_mode_refuses_the_token_from_elsewhere(make_client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)

    assert get_netscan(make_client(REMOTE)).status_code == 401


# ---- the startup warning ----

@pytest.fixture
def logs(caplog):
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="PortGuardian")
    return caplog


def naming_the_token(records):
    return [r for r in records if NAME in r.getMessage()]


def test_ignored_token_logs_one_warning_without_the_value(monkeypatch, logs):
    monkeypatch.setattr(settings, "LOCAL_TOKEN", SECRET_TOKEN)
    monkeypatch.setenv(NAME, SECRET_TOKEN)

    main.warn_if_local_token_is_ignored()

    assert [r.levelno for r in logs.records] == [logging.WARNING]
    assert NAME in logs.records[0].getMessage()
    assert SECRET_TOKEN not in logs.text


@pytest.mark.parametrize("token", [None, ""], ids=["unset", "empty"])
def test_no_token_logs_nothing(monkeypatch, logs, token):
    monkeypatch.setattr(settings, "LOCAL_TOKEN", token)
    monkeypatch.delenv(NAME, raising=False)

    main.warn_if_local_token_is_ignored()

    assert logs.records == []


def test_desktop_mode_logs_nothing(monkeypatch, logs):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)

    main.warn_if_local_token_is_ignored()

    assert logs.records == []


def test_startup_warns_once_and_still_starts(monkeypatch, logs):
    monkeypatch.setattr(settings, "LOCAL_TOKEN", SECRET_TOKEN)
    monkeypatch.setenv(NAME, SECRET_TOKEN)

    with TestClient(main.app) as client:  # entering the client runs startup
        assert client.get("/api/info").status_code == 200

    warnings = naming_the_token(logs.records)
    assert [r.levelno for r in warnings] == [logging.WARNING]
    assert SECRET_TOKEN not in logs.text
