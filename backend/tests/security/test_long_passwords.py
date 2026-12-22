"""S6: bcrypt only takes 72 bytes; longer input must not crash or skip the lockout."""
import logging

import bcrypt
import pytest

import auth
import main
import models
import settings
from conftest import SETUP_CODE

PASSWORD = "correct-horse-1"
LONG = "x" * 80


def register(client, username="admin", password=PASSWORD):
    return client.post("/api/register", data={"username": username, "password": password,
                                              "setup_code": SETUP_CODE})


def login(client, username="admin", password=PASSWORD):
    return client.post("/api/login", data={"username": username, "password": password})


def add_account_as_older_bcrypt_did(db, username, password):
    """Older bcrypt silently hashed only the first 72 bytes."""
    hashed = bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")
    db.add(models.User(username=username, hashed_password=hashed))
    db.commit()


def test_limit_is_72_bytes():
    assert auth.MAX_PASSWORD_BYTES == 72


@pytest.mark.parametrize("password", ["a" * 80, "a" + "é" * 40],
                         ids=["ascii", "cut-mid-character"])
def test_verify_compares_the_first_72_bytes(password):
    cut = password.encode("utf-8")[:72]
    hashed = bcrypt.hashpw(cut, bcrypt.gensalt()).decode("utf-8")

    assert auth.verify_password(password, hashed) is True
    assert auth.verify_password("b" + password[1:], hashed) is False


def test_verify_long_input_against_a_short_password_is_false():
    assert auth.verify_password(LONG, auth.get_password_hash(PASSWORD)) is False


@pytest.mark.parametrize("username", ["admin", "nobody"])
def test_long_wrong_password_is_401(client, username):
    assert register(client).status_code == 200

    assert login(client, username, LONG).status_code == 401


def test_long_wrong_passwords_count_toward_the_lockout(client):
    assert register(client).status_code == 200

    statuses = [login(client, password=LONG).status_code for _ in range(main.MAX_LOGIN_FAILURES)]

    assert statuses == [401] * main.MAX_LOGIN_FAILURES
    assert login(client).status_code == 429


def test_old_account_with_a_long_password_can_log_in(client, db_session):
    add_account_as_older_bcrypt_did(db_session, "veteran", LONG)

    assert login(client, "veteran", LONG).status_code == 200


@pytest.mark.parametrize("password", ["a" * 73, "é" * 37],
                         ids=["73-bytes", "37-characters-74-bytes"])
def test_register_over_72_bytes_is_400(client, db_session, password):
    assert register(client, password=password).status_code == 400
    assert db_session.query(models.User).count() == 0


@pytest.mark.parametrize("password", ["a" * 72, "é" * 36], ids=["ascii", "two-byte-chars"])
def test_register_of_exactly_72_bytes_still_works(client, password):
    assert register(client, password=password).status_code == 200
    assert login(client, password=password).status_code == 200


def test_bootstrap_refuses_a_long_admin_password(db_session, monkeypatch, caplog):
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", LONG)
    caplog.set_level(logging.WARNING, logger="PortGuardian")

    main.bootstrap_accounts(db_session)

    assert db_session.query(models.User).count() == 0
    assert any(r.levelno >= logging.ERROR for r in caplog.records)
    assert not any(LONG in r.getMessage() for r in caplog.records)
