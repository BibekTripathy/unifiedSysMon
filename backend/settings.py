"""
settings.py

Runtime configuration for the backend. The same code runs in three shapes:

  * `desktop`  - launched as a sidecar by the Tauri shell. Binds loopback only and
                 trusts a one-shot token handed to it on startup, so the desktop UI
                 does not have to show a login screen for the machine you are sat at.
  * `server`   - the Docker image / bare-metal deployment. JWT login is mandatory.
  * `dev`      - `uvicorn main:app --reload` during development, behaves like `server`.

Everything here is driven by environment variables so that the Tauri shell, the
Dockerfile and the dev workflow can each configure the process without CLI parsing
having to happen before the FastAPI app is imported.
"""

import os
import platform
import secrets
import shutil
import sys
import time
from pathlib import Path

APP_NAME = "unifiedSysMon"
# The app was called portScanner before 2.2.1; its data folder and env vars still work.
LEGACY_APP_NAME = "portScanner"
APP_VERSION = "2.4.0"



def env(name: str, default: str | None = None) -> str | None:
    """`UNIFIEDSYSMON_<name>`, falling back to the pre-rename `PORTSCANNER_<name>`."""
    return os.environ.get(f"UNIFIEDSYSMON_{name}") or os.environ.get(f"PORTSCANNER_{name}") or default


# `desktop` is only ever set by the Tauri shell; anything else defaults to server rules.
MODE = env("MODE", "server").lower()
IS_DESKTOP = MODE == "desktop"
IS_FROZEN = getattr(sys, "frozen", False)


def _data_root() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming"))
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"))


def _default_data_dir() -> Path:
    """Per-user writable location for the database, generated secret and logs."""
    current = _data_root() / APP_NAME
    legacy = _data_root() / LEGACY_APP_NAME
    # Move a pre-rename data folder over once, so accounts and the signing key survive.
    if legacy.is_dir() and not current.exists():
        try:
            legacy.rename(current)
        except OSError:
            return legacy
    return current


def make_private(path: Path) -> None:
    """Directory -> 0700, regular file -> 0600. Missing paths and symlinks are skipped."""
    if os.name != "posix" or path.is_symlink():
        return
    if path.is_dir():
        path.chmod(0o700)
    elif path.is_file():
        path.chmod(0o600)


# Files in the data folder that are ours. The folder can be shared (e.g. ~), so other
# files are left alone. portscanner.db is the pre-rename database name.
_OWN_FILE_PREFIXES = ("unifiedsysmon.db", "portscanner.db", "secret.key")


def secure_data_dir(data_dir: Path) -> None:
    """Create the data and log folders (0700) and make our own files in them owner-only.

    In data_dir only the database (and its journal/wal/shm files) and secret.key are
    tightened. Everything in logs/ is ours, so all of it is tightened.
    """
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    make_private(data_dir)
    make_private(log_dir)
    for entry in data_dir.iterdir():
        if entry.name.startswith(_OWN_FILE_PREFIXES):
            make_private(entry)
    for entry in log_dir.iterdir():
        make_private(entry)


# Files the server creates from now on (database, journal, logs) are owner-only.
if os.name == "posix":
    os.umask(0o077)

DATA_DIR = Path(env("DATA_DIR") or _default_data_dir())
secure_data_dir(DATA_DIR)

LOG_DIR = DATA_DIR / "logs"

DB_PATH = DATA_DIR / "unifiedsysmon.db"

_pre_rename_db = DATA_DIR / "portscanner.db"
if _pre_rename_db.is_file() and not DB_PATH.exists():
    try:
        _pre_rename_db.rename(DB_PATH)
    except OSError:
        DB_PATH = _pre_rename_db

# Older versions kept the database next to the source tree. Carry it over once so
# existing accounts survive the move to a proper per-user data directory.
_legacy_db = Path(__file__).resolve().parent / "portscanner.db"
if _legacy_db.is_file() and not DB_PATH.exists():
    try:
        shutil.copy2(_legacy_db, DB_PATH)
    except OSError:
        pass

# copy2 keeps the old (looser) mode, and a renamed database keeps its own; fix both.
make_private(DB_PATH)


def load_or_create_secret_key(data_dir: Path) -> str:
    """
    Read `data_dir/secret.key`, creating it with a fresh key if it does not exist.

    The file is created with mode 0600 in a single step, so it is never readable by
    others, and two processes starting together end up with the same key.
    """
    key_file = data_dir / "secret.key"

    if key_file.is_file():
        existing = key_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing

    try:
        # O_EXCL makes creation and permissions one atomic step (no write-then-chmod gap)
        # and fails if another process created the file first.
        fd = os.open(key_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        # Another process won the race. It may not have written the key yet, so
        # re-read until the file has content.
        deadline = time.monotonic() + 2.0
        while True:
            existing = key_file.read_text(encoding="utf-8").strip()
            if existing:
                return existing
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{key_file} exists but is empty; delete it and restart")
            time.sleep(0.05)

    generated = secrets.token_urlsafe(48)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(generated)
    except OSError:
        # Do not leave an empty key file behind: the next start would fail on it.
        key_file.unlink(missing_ok=True)
        raise
    return generated


def _load_secret_key() -> str:
    """
    The JWT signing key. Supplied by the environment in a deployment, otherwise
    generated once and persisted with owner-only permissions.
    """
    env_key = env("SECRET_KEY")
    if env_key:
        return env_key
    return load_or_create_secret_key(DATA_DIR)


SECRET_KEY = _load_secret_key()

# HS256 wants a key at least as long as its 32-byte output.
MIN_SECRET_KEY_BYTES = 32


def is_weak_secret_key(key: str) -> bool:
    return len(key.encode("utf-8")) < MIN_SECRET_KEY_BYTES


ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # one week

# Shared secret for the desktop shell. Only honoured in desktop mode, for loopback requests.
LOCAL_TOKEN = env("LOCAL_TOKEN")

# First-run setup code. Whoever reaches a fresh server first must not be able to claim
# it, so creating the first account needs this code, which the server prints in its
# logs at startup. Set it in the environment to choose your own; otherwise a new one is
# generated for each run (8 characters, no look-alikes such as 0/O or 1/I).
_SETUP_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generate_setup_code() -> str:
    chars = "".join(secrets.choice(_SETUP_CODE_ALPHABET) for _ in range(8))
    return f"{chars[:4]}-{chars[4:]}"


MIN_SETUP_CODE_LENGTH = 8


def normalise_setup_code(code: str) -> str:
    """Compare codes ignoring case, spaces and dashes, so typing it by hand is forgiving."""
    return code.replace(" ", "").replace("-", "").upper()


def choose_setup_code(env_value: str | None) -> str:
    """
    Use the configured code only if it is strong enough once spaces and dashes are
    ignored. A code like "--" would otherwise compare equal to an empty guess.
    """
    if env_value and len(normalise_setup_code(env_value)) >= MIN_SETUP_CODE_LENGTH:
        return env_value
    return _generate_setup_code()


_configured_setup_code = env("SETUP_CODE")
SETUP_CODE = choose_setup_code(_configured_setup_code)
# True when a code was configured but ignored as too short, so startup can say so.
SETUP_CODE_REJECTED = bool(_configured_setup_code) and SETUP_CODE != _configured_setup_code

# Optional: create the first admin account at startup instead of using the setup code.
ADMIN_USERNAME = env("ADMIN_USERNAME")
ADMIN_PASSWORD = env("ADMIN_PASSWORD")

# The API documentation pages (/docs, /redoc, /openapi.json). server.py turns them off
# unless asked for, so only `uvicorn main:app` has them by default.
DOCS_ENABLED = env("DOCS") != "0"

# Optional override for where the built frontend lives (used by tests and custom installs).
FRONTEND_DIST = env("FRONTEND_DIST")

HOST = env("HOST", "127.0.0.1" if IS_DESKTOP else "0.0.0.0")
PORT = int(env("PORT", "8000"))

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def describe() -> dict:
    """Public, unauthenticated description of this instance (see `GET /api/info`)."""
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "mode": MODE,
        "hostname": platform.node(),
        "platform": sys.platform,
        "system": platform.system(),
        "release": platform.release(),
        "auth_required": not IS_DESKTOP,
    }
