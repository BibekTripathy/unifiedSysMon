"""S18: a bearer token with non-ASCII bytes is refused with 401, not a 500."""
import pytest

import settings
from conftest import LOCAL_TOKEN, LOOPBACK_V4, LOOPBACK_V6, REMOTE

# Sent as bytes, as a hostile client would put them on the wire.
HEADERS = [
    b"Bearer \xe9",
    b"Bearer " + LOCAL_TOKEN.encode() + b"\xff",
    "Bearer tökén".encode("utf-8"),
]


@pytest.mark.parametrize("header", HEADERS)
@pytest.mark.parametrize("address", [LOOPBACK_V4, LOOPBACK_V6, REMOTE])
def test_non_ascii_token_is_unauthorised(make_client, address, header, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    r = make_client(address).get("/api/netscan", headers={"Authorization": header})
    assert r.status_code == 401
    assert r.json() == {"detail": "Could not validate credentials"}


def test_non_ascii_token_cannot_register_a_second_account(logged_in_client):
    r = logged_in_client.post("/api/register",
                              data={"username": "other", "password": "correct-horse-1"},
                              headers={"Authorization": b"Bearer \xe9"})
    assert r.status_code == 401


def test_desktop_token_still_works_from_loopback(client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    r = client.get("/api/netscan", headers={"Authorization": f"Bearer {LOCAL_TOKEN}"})
    assert r.status_code == 200


def test_desktop_token_is_still_refused_from_elsewhere(make_client, monkeypatch):
    monkeypatch.setattr(settings, "IS_DESKTOP", True)
    r = make_client(REMOTE).get("/api/netscan",
                                headers={"Authorization": f"Bearer {LOCAL_TOKEN}"})
    assert r.status_code == 401


def test_login_token_still_works(logged_in_client):
    assert logged_in_client.get("/api/netscan").status_code == 200
