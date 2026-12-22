"""S5: logging out ends that session on the server, not only in the browser."""
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest

import auth
import models
import settings
from conftest import LOCAL_TOKEN, REMOTE, SETUP_CODE

PASSWORD = "correct-horse-1"
LOGGED_OUT = {"msg": "Logged out"}
BASE64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


@pytest.fixture
def account(client):
    r = client.post("/api/register", data={"username": "admin", "password": PASSWORD,
                                           "setup_code": SETUP_CODE})
    assert r.status_code == 200
    return client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def log_in(client):
    r = client.post("/api/login", data={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200
    return r.json()["access_token"]


def log_out(client, token):
    return client.post("/api/logout", headers=bearer(token))


def works(client, token):
    return client.get("/api/netscan", headers=bearer(token)).status_code == 200


def old_token(expires_at):
    """A token as issued before this change: no jti."""
    return jwt.encode({"sub": "admin", "exp": expires_at}, auth.SECRET_KEY,
                      algorithm=auth.ALGORITHM)


def in_one_hour():
    return datetime.now(timezone.utc) + timedelta(hours=1)


def claims(token):
    return jwt.decode(token, options={"verify_signature": False})


def test_logout_needs_a_login(account):
    assert account.post("/api/logout").status_code == 401
    assert log_out(account, "not-a-token").status_code == 401


def test_logged_out_token_is_refused_everywhere(account, fake_docker):
    token = log_in(account)

    r = log_out(account, token)

    assert r.status_code == 200
    assert r.json() == LOGGED_OUT
    headers = bearer(token)
    assert account.get("/api/netscan", headers=headers).status_code == 401
    assert account.get("/api/docker/containers", headers=headers).status_code == 401
    assert account.post("/api/register", headers=headers,
                        data={"username": "second", "password": PASSWORD}).status_code == 401
    assert log_out(account, token).status_code == 401


def test_reencoded_variants_of_the_token_are_refused(account):
    token = log_in(account)
    # Padding is optional, and the last signature character carries 2 unused bits (some
    # PyJWT versions ignore them), so other strings can verify as the same token.
    last = BASE64URL.index(token[-1])
    candidates = [token[:-1] + BASE64URL[last ^ bits] for bits in (1, 2, 3)]
    candidates.append(token + "=")
    variants = []
    for candidate in candidates:
        try:
            jwt.decode(candidate, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        except jwt.PyJWTError:
            continue
        variants.append(candidate)
    assert token + "=" in variants
    assert all(works(account, v) for v in variants)  # they really are accepted before

    assert log_out(account, token).status_code == 200

    assert [v for v in variants if works(account, v)] == []


def test_other_session_from_the_same_second_keeps_working(account, monkeypatch):
    monkeypatch.setattr(auth, "verify_password", lambda plain, hashed: True)  # quick logins
    for _ in range(20):
        first, second = log_in(account), log_in(account)
        if claims(first)["exp"] == claims(second)["exp"]:
            break
    assert claims(first)["exp"] == claims(second)["exp"]
    assert first != second

    assert log_out(account, first).status_code == 200

    assert not works(account, first)
    assert works(account, second)


def test_logout_survives_a_restart(account):
    import main

    token = log_in(account)
    assert log_out(account, token).status_code == 200

    main.reset_runtime_state()

    assert not works(account, token)


def test_token_without_jti_works_and_can_be_logged_out(account):
    token = old_token(in_one_hour())
    other = old_token(in_one_hour() + timedelta(minutes=5))
    assert works(account, token)

    assert log_out(account, token).status_code == 200

    assert not works(account, token)
    assert works(account, other)


def test_desktop_token_keeps_working_after_logout(client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    r = log_out(client, LOCAL_TOKEN)

    assert r.status_code == 200
    assert r.json() == LOGGED_OUT
    assert works(client, LOCAL_TOKEN)


def test_desktop_token_cannot_log_out_from_another_machine(make_client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    assert log_out(make_client(REMOTE), LOCAL_TOKEN).status_code == 401


def test_revoked_tokens_table(account, db_session):
    assert models.RevokedToken.__tablename__ == "revoked_tokens"
    assert log_out(account, log_in(account)).status_code == 200

    assert db_session.query(models.RevokedToken).count() == 1


def test_expired_rows_are_removed_at_the_next_logout(account, db_session):
    expires_at = int(time.time()) + 2
    assert log_out(account, old_token(expires_at)).status_code == 200
    assert db_session.query(models.RevokedToken).count() == 1
    time.sleep(max(0.0, expires_at + 1.1 - time.time()))  # let that token expire
    db_session.rollback()

    assert log_out(account, log_in(account)).status_code == 200

    db_session.rollback()
    assert db_session.query(models.RevokedToken).count() == 1  # only the new one


def test_users_table_is_unchanged():
    assert [c.name for c in models.User.__table__.columns] == ["id", "username", "hashed_password"]
