"""Audit fix: the data and log folders are owner-only (dirs 0700, files 0600)."""
import os
import stat

import pytest

import settings

pytestmark = pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX-only")


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


# make_private

def test_make_private_directory(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    os.chmod(d, 0o755)
    settings.make_private(d)
    assert mode(d) == 0o700


def test_make_private_file(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    os.chmod(f, 0o644)
    settings.make_private(f)
    assert mode(f) == 0o600


def test_make_private_missing_path_is_ignored(tmp_path):
    settings.make_private(tmp_path / "does-not-exist")


def test_make_private_leaves_symlink_target_alone(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("x")
    os.chmod(target, 0o644)
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    settings.make_private(link)
    assert mode(target) == 0o644


# secure_data_dir

def test_secure_data_dir_tightens_existing_tree(tmp_path):
    data = tmp_path / "data"
    logs = data / "logs"
    logs.mkdir(parents=True)
    files = [data / "unifiedsysmon.db", data / "secret.key", logs / "unifiedsysmon.log"]
    for f in files:
        f.write_text("x")
        os.chmod(f, 0o644)
    os.chmod(data, 0o755)
    os.chmod(logs, 0o755)

    settings.secure_data_dir(data)

    assert mode(data) == 0o700
    assert mode(logs) == 0o700
    for f in files:
        assert mode(f) == 0o600


def test_secure_data_dir_creates_missing_folders(tmp_path):
    data = tmp_path / "new" / "data"
    settings.secure_data_dir(data)
    assert mode(data) == 0o700
    assert mode(data / "logs") == 0o700


def test_secure_data_dir_twice_is_harmless(tmp_path):
    data = tmp_path / "data"
    settings.secure_data_dir(data)
    (data / "secret.key").write_text("x")
    settings.secure_data_dir(data)
    settings.secure_data_dir(data)
    assert mode(data) == 0o700
    assert mode(data / "secret.key") == 0o600


# After the app is imported (conftest imports main)

def test_app_data_and_log_dirs_are_private():
    assert mode(settings.DATA_DIR) == 0o700
    assert mode(settings.LOG_DIR) == 0o700


def test_database_file_is_private_after_a_request(client):
    client.get("/api/info")
    assert mode(settings.DB_PATH) == 0o600


def test_new_files_in_data_dir_are_owner_only(client):
    new_file = settings.DATA_DIR / "created-by-test.tmp"
    try:
        with open(new_file, "w") as fh:
            fh.write("x")
        assert mode(new_file) == 0o600
    finally:
        new_file.unlink(missing_ok=True)
