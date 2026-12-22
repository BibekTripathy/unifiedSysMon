"""S11: the login lockout counts IPv6 clients per /64 network, not per address."""
import pytest

import main
from conftest import SETUP_CODE
from modules import login_limiter

PASSWORD = "correct-horse-1"


def client_key(address):
    return login_limiter.client_key(address)


@pytest.mark.parametrize("address", ["127.0.0.1", "203.0.113.5", "unknown", "testclient", ""])
def test_ipv4_and_non_addresses_are_unchanged(address):
    assert client_key(address) == address


@pytest.mark.parametrize("mapped", ["::ffff:203.0.113.5", "::ffff:cb00:7105"])
def test_ipv4_mapped_address_becomes_ipv4(mapped):
    assert client_key(mapped) == "203.0.113.5"


def test_addresses_in_one_64_have_the_same_key():
    keys = {client_key(a) for a in (
        "2001:db8:1:2::1", "2001:db8:1:2::2", "2001:db8:1:2:ffff:ffff:ffff:ffff",
        "2001:0DB8:0001:0002:0:0:0:9")}
    assert len(keys) == 1


def test_different_64_networks_have_different_keys():
    assert client_key("2001:db8:1:2::1") != client_key("2001:db8:1:3::1")
    assert client_key("2001:db8:1:2::1") != client_key("2001:db8:2:2::1")


def test_zone_is_removed():
    assert client_key("fe80::1%eth0") == client_key("fe80::2%wlan0") == client_key("fe80::3")


def login(client, password):
    return client.post("/api/login", data={"username": "admin", "password": password})


def create_admin(client):
    r = client.post("/api/register", data={"username": "admin", "password": PASSWORD,
                                           "setup_code": SETUP_CODE})
    assert r.status_code == 200


def guess_from(make_client, addresses):
    for address in addresses:
        assert login(make_client((address, 50000)), "wrong-password").status_code == 401


def test_guesses_across_one_64_share_a_lockout(client, make_client):
    create_admin(client)
    guess_from(make_client, [f"2001:db8:1:2::{i:x}" for i in range(1, main.MAX_LOGIN_FAILURES + 1)])

    fresh = make_client(("2001:db8:1:2:abcd::1", 50000))
    assert login(fresh, "wrong-password").status_code == 429
    assert login(fresh, PASSWORD).status_code == 429


def test_another_64_is_not_locked_out(client, make_client):
    create_admin(client)
    guess_from(make_client, [f"2001:db8:1:2::{i:x}" for i in range(1, main.MAX_LOGIN_FAILURES + 1)])

    other = make_client(("2001:db8:1:3::1", 50000))
    assert login(other, PASSWORD).status_code == 200


def test_ipv4_mapped_shares_the_ipv4_lockout(client, make_client):
    create_admin(client)
    guess_from(make_client, ["203.0.113.5"] * main.MAX_LOGIN_FAILURES)

    mapped = make_client(("::ffff:203.0.113.5", 50000))
    assert login(mapped, PASSWORD).status_code == 429


def test_neighbouring_ipv4_addresses_stay_separate(client, make_client):
    create_admin(client)
    guess_from(make_client, ["203.0.113.5"] * main.MAX_LOGIN_FAILURES)

    assert login(make_client(("203.0.113.6", 50000)), PASSWORD).status_code == 200


def test_setup_code_guesses_across_one_64_share_a_lockout(make_client):
    def register(address, code):
        return make_client((address, 50000)).post(
            "/api/register",
            data={"username": "admin", "password": PASSWORD, "setup_code": code})

    for i in range(1, main.MAX_LOGIN_FAILURES + 1):
        assert register(f"2001:db8:1:2::{i:x}", "WRNG-CODE").status_code == 403
    assert register("2001:db8:1:2::ff", SETUP_CODE).status_code == 429
