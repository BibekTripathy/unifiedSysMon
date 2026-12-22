"""
S12: an unknown username costs the same password check as a known one.
No timing assertions: we count calls to auth.verify_password.
"""
import pytest

import auth
import main
from conftest import SETUP_CODE

PASSWORD = "correct-horse-1"


@pytest.fixture
def account(client):
    r = client.post("/api/register", data={"username": "admin", "password": PASSWORD,
                                           "setup_code": SETUP_CODE})
    assert r.status_code == 200
    return client


@pytest.fixture
def checks(monkeypatch):
    """Records each password check while still running the real one."""
    calls = []
    real = auth.verify_password

    def recording(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(auth, "verify_password", recording)
    return calls


def login(client, username, password):
    return client.post("/api/login", data={"username": username, "password": password})


@pytest.mark.parametrize("password", ["wrong-password", PASSWORD])
def test_known_user_is_checked_once(account, checks, password):
    r = login(account, "admin", password)
    assert r.status_code == (200 if password == PASSWORD else 401)
    assert len(checks) == 1


@pytest.mark.parametrize("password", ["wrong-password", PASSWORD])
def test_unknown_user_is_checked_once(account, checks, password):
    r = login(account, "nobody", password)
    assert r.status_code == 401
    assert len(checks) == 1


def test_unknown_and_known_users_get_the_same_answer(account):
    known = login(account, "admin", "wrong-password")
    unknown = login(account, "nobody", "wrong-password")
    assert known.status_code == unknown.status_code == 401
    assert known.json() == unknown.json()


def test_unknown_user_guesses_still_count_toward_the_lockout(account):
    for _ in range(main.MAX_LOGIN_FAILURES):
        assert login(account, "nobody", "wrong-password").status_code == 401
    assert login(account, "nobody", "wrong-password").status_code == 429
