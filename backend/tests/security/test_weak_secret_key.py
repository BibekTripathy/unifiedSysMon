"""S7: a short signing key lets anyone forge logins, so startup must say so."""
import logging

import pytest
from fastapi.testclient import TestClient

import main
import settings

# A key that cannot appear in a message by accident.
WEAK_KEY = "weak-zzq-key"


def error_messages(caplog):
    return [r.getMessage() for r in caplog.records
            if r.name == "PortGuardian" and r.levelno >= logging.ERROR]


@pytest.fixture
def logs(caplog):
    caplog.set_level(logging.DEBUG, logger="PortGuardian")
    return caplog


@pytest.mark.parametrize("key", ["", "change-me", "a" * 31, "é" * 15],
                         ids=["empty", "change-me", "31-bytes", "30-bytes-utf8"])
def test_keys_under_32_bytes_are_weak(key):
    assert settings.is_weak_secret_key(key) is True


@pytest.mark.parametrize("key", ["a" * 32, "é" * 16, "k" * 64],
                         ids=["32-bytes", "16-two-byte-chars", "64-bytes"])
def test_keys_of_32_bytes_or_more_are_not_weak(key):
    assert settings.is_weak_secret_key(key) is False


def test_weak_key_logs_one_error_without_the_key(monkeypatch, logs):
    monkeypatch.setattr(settings, "SECRET_KEY", WEAK_KEY)

    main.warn_if_secret_key_is_weak()

    errors = error_messages(logs)
    assert len(errors) == 1
    assert "UNIFIEDSYSMON_SECRET_KEY" in errors[0]
    assert not any(WEAK_KEY in r.getMessage() for r in logs.records)


def test_strong_key_logs_nothing(monkeypatch, logs):
    monkeypatch.setattr(settings, "SECRET_KEY", "a" * 48)

    main.warn_if_secret_key_is_weak()

    assert logs.records == []


def test_startup_warns_about_a_weak_key_and_still_starts(monkeypatch, logs):
    monkeypatch.setattr(settings, "SECRET_KEY", WEAK_KEY)

    with TestClient(main.app) as client:  # entering the client runs startup
        assert client.get("/api/info").status_code == 200

    assert len([m for m in error_messages(logs) if "UNIFIEDSYSMON_SECRET_KEY" in m]) == 1
    assert not any(WEAK_KEY in r.getMessage() for r in logs.records)
