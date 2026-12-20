"""main.bootstrap_accounts: create the admin from the environment, or log the setup code."""
import logging

import pytest

import main
import models
import settings

SECRET_PASSWORD = "env-admin-secret-pw-9"


@pytest.fixture(autouse=True)
def no_env_admin(monkeypatch):
    monkeypatch.setattr(settings, "SETUP_CODE", "ABCD-EFGH")
    monkeypatch.setattr(settings, "ADMIN_USERNAME", None)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", None)


@pytest.fixture
def warnings_captured(caplog):
    caplog.set_level(logging.WARNING, logger="PortGuardian")
    return caplog


def set_admin(monkeypatch, username="envadmin", password=SECRET_PASSWORD):
    monkeypatch.setattr(settings, "ADMIN_USERNAME", username)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", password)


def login(client, username, password):
    return client.post("/api/login", data={"username": username, "password": password})


def test_creates_admin_from_env(client, db_session, monkeypatch):
    set_admin(monkeypatch)
    main.bootstrap_accounts(db_session)
    assert main.count_users(db_session) == 1
    assert login(client, "envadmin", SECRET_PASSWORD).status_code == 200


def test_register_closed_after_env_admin(client, db_session, monkeypatch):
    set_admin(monkeypatch)
    main.bootstrap_accounts(db_session)
    r = client.post("/api/register", data={"username": "x", "password": "correct-horse-1",
                                           "setup_code": "ABCD-EFGH"})
    assert r.status_code == 401
    assert client.get("/api/info").json()["data"]["setup_required"] is False


def test_does_nothing_when_accounts_exist(client, db_session, monkeypatch):
    # Create an existing account through the normal flow.
    r = client.post("/api/register", data={"username": "existing", "password": "correct-horse-1",
                                           "setup_code": "ABCD-EFGH"})
    assert r.status_code == 200
    set_admin(monkeypatch, "other", "another-password-1")
    main.bootstrap_accounts(db_session)
    db_session.expire_all()
    assert main.count_users(db_session) == 1
    assert login(client, "existing", "correct-horse-1").status_code == 200
    assert login(client, "other", "another-password-1").status_code == 401
    assert login(client, "existing", "another-password-1").status_code == 401


def test_no_env_admin_creates_nothing_and_logs_code(db_session, warnings_captured):
    main.bootstrap_accounts(db_session)
    assert main.count_users(db_session) == 0
    records = [r for r in warnings_captured.records
               if r.name == "PortGuardian" and r.levelno == logging.WARNING]
    assert any("ABCD-EFGH" in r.getMessage() for r in records)


def test_setup_still_required_after_no_env_admin(client, db_session):
    main.bootstrap_accounts(db_session)
    assert client.get("/api/info").json()["data"]["setup_required"] is True


@pytest.mark.parametrize("username,password", [("envadmin", None), (None, SECRET_PASSWORD)])
def test_only_one_of_the_two_set_creates_nothing(db_session, monkeypatch, warnings_captured,
                                                 username, password):
    monkeypatch.setattr(settings, "ADMIN_USERNAME", username)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", password)
    main.bootstrap_accounts(db_session)
    assert main.count_users(db_session) == 0
    assert any("ABCD-EFGH" in r.getMessage() for r in warnings_captured.records)


def test_short_env_password_creates_nothing_and_logs_code(db_session, monkeypatch, warnings_captured):
    short = "x" * (main.MIN_PASSWORD_LENGTH - 1)
    set_admin(monkeypatch, password=short)
    main.bootstrap_accounts(db_session)
    assert main.count_users(db_session) == 0
    assert any("ABCD-EFGH" in r.getMessage() for r in warnings_captured.records)
    assert not any(short in r.getMessage() for r in warnings_captured.records)


def test_password_never_logged_when_admin_created(db_session, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    set_admin(monkeypatch)
    main.bootstrap_accounts(db_session)
    assert main.count_users(db_session) == 1
    assert not any(SECRET_PASSWORD in r.getMessage() for r in caplog.records)


def test_calling_twice_is_harmless(client, db_session, monkeypatch):
    set_admin(monkeypatch)
    main.bootstrap_accounts(db_session)
    main.bootstrap_accounts(db_session)
    db_session.expire_all()
    assert db_session.query(models.User).count() == 1
    assert login(client, "envadmin", SECRET_PASSWORD).status_code == 200
