"""M1 item 12: the signing key file is created atomically and read race-free."""
import os
import pathlib
import sys
import threading
import time

import pytest

import settings


def test_existing_key_is_returned_and_not_rewritten(tmp_path):
    key_file = tmp_path / "secret.key"
    key_file.write_text("  existing-key-value \n", encoding="utf-8")
    before = (key_file.read_bytes(), key_file.stat().st_mtime_ns)
    assert settings.load_or_create_secret_key(tmp_path) == "existing-key-value"
    assert (key_file.read_bytes(), key_file.stat().st_mtime_ns) == before


def test_missing_key_is_created_and_stable(tmp_path):
    key = settings.load_or_create_secret_key(tmp_path)
    assert isinstance(key, str) and len(key) >= 32
    assert (tmp_path / "secret.key").read_text(encoding="utf-8").strip() == key
    assert settings.load_or_create_secret_key(tmp_path) == key


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_key_file_is_0600_with_umask_zero_and_no_chmod(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "chmod", lambda *a, **k: None)
    monkeypatch.setattr(pathlib.Path, "chmod", lambda *a, **k: None)
    old_umask = os.umask(0)
    try:
        settings.load_or_create_secret_key(tmp_path)
    finally:
        os.umask(old_umask)
    assert (tmp_path / "secret.key").stat().st_mode & 0o777 == 0o600


def test_empty_file_is_retried_until_it_has_content(tmp_path):
    key_file = tmp_path / "secret.key"
    key_file.write_text("", encoding="utf-8")

    def writer():
        time.sleep(0.2)
        key_file.write_text("late-written-key\n", encoding="utf-8")

    t = threading.Thread(target=writer)
    t.start()
    try:
        assert settings.load_or_create_secret_key(tmp_path) == "late-written-key"
    finally:
        t.join(timeout=10)
    assert key_file.read_text(encoding="utf-8").strip() == "late-written-key"


@pytest.mark.parametrize("round_", range(5))
def test_two_threads_on_an_empty_folder_get_the_same_key(tmp_path, round_):
    folder = tmp_path / f"data-{round_}"
    folder.mkdir()
    barrier = threading.Barrier(2)
    results = [None, None]
    errors = []

    def worker(i):
        try:
            barrier.wait(timeout=10)
            results[i] = settings.load_or_create_secret_key(folder)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, errors
    assert results[0] and results[0] == results[1]
    assert (folder / "secret.key").read_text(encoding="utf-8").strip() == results[0]
