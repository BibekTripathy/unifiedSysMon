"""A setup code that is empty or too short once spaces and dashes are removed must never
open the first-account door."""
import re

import pytest

import main
import settings

GENERATED = re.compile(r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")


def normalise(value):
    return value.replace(" ", "").replace("-", "").upper()


@pytest.mark.parametrize("weak", [None, "", "--", " ", " - ", "abc-1", "ab cd"])
def test_weak_env_code_is_replaced_by_generated_code(weak):
    code = settings.choose_setup_code(weak)
    assert GENERATED.match(code)
    assert normalise(code) != normalise(weak or "")


def test_strong_env_codes_are_kept_unchanged():
    assert settings.choose_setup_code("TEST-ABCD") == "TEST-ABCD"
    assert settings.choose_setup_code("abcd efgh") == "abcd efgh"


@pytest.mark.parametrize("configured", ["--", "", " - "])
def test_register_refused_when_configured_code_is_empty(client, db_session, monkeypatch, configured):
    monkeypatch.setattr(settings, "SETUP_CODE", configured)
    attempts = [
        {},
        {"setup_code": ""},
        {"setup_code": "--"},
        {"setup_code": " "},
    ]
    for extra in attempts:
        data = {"username": "first", "password": "correct-horse-1", **extra}
        assert client.post("/api/register", data=data).status_code == 403
    assert main.count_users(db_session) == 0
