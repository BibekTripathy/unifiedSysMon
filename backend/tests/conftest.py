"""
Shared harness for the backend tests.

settings.py reads its environment and main.py builds the app (tables, static files)
when first imported, so the environment is prepared here at import time of this
conftest, before any test module or fixture imports `main`.
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

SESSION_ROOT = Path(tempfile.mkdtemp(prefix="unifiedsysmon-tests-")).resolve()
atexit.register(shutil.rmtree, SESSION_ROOT, ignore_errors=True)

DATA_DIR = SESSION_ROOT / "data"
DIST_DIR = SESSION_ROOT / "dist"
SECRET_FILE = SESSION_ROOT / "secret.txt"  # outside dist, must never be served
INDEX_MARKER = "UNIFIEDSYSMON-TEST-INDEX-SHELL"
ASSET_MARKER = "UNIFIEDSYSMON-TEST-ASSET-FILE"
SECRET_MARKER = "UNIFIEDSYSMON-TEST-OUTSIDE-SECRET"
LOCAL_TOKEN = "test-desktop-token-0123456789"
SETUP_CODE = "TEST-ABCD"  # the first account needs this code (alphabet has no I, O, 0, 1)

DATA_DIR.mkdir()
(DIST_DIR / "assets").mkdir(parents=True)
(DIST_DIR / "index.html").write_text(f"<html><body>{INDEX_MARKER}</body></html>", encoding="utf-8")
(DIST_DIR / "assets" / "app.js").write_text(f"/* {ASSET_MARKER} */", encoding="utf-8")
(DIST_DIR / "favicon.txt").write_text("FAVICON-IN-DIST", encoding="utf-8")
SECRET_FILE.write_text(SECRET_MARKER, encoding="utf-8")

os.environ["UNIFIEDSYSMON_DATA_DIR"] = str(DATA_DIR)
os.environ["UNIFIEDSYSMON_FRONTEND_DIST"] = str(DIST_DIR)
os.environ["UNIFIEDSYSMON_LOCAL_TOKEN"] = LOCAL_TOKEN
os.environ.pop("PORTSCANNER_LOCAL_TOKEN", None)
os.environ.pop("PORTSCANNER_DATA_DIR", None)
os.environ.pop("UNIFIEDSYSMON_MODE", None)
os.environ.pop("PORTSCANNER_MODE", None)
os.environ["UNIFIEDSYSMON_SETUP_CODE"] = SETUP_CODE
for _name in ("PORTSCANNER_SETUP_CODE", "UNIFIEDSYSMON_ADMIN_USERNAME", "UNIFIEDSYSMON_ADMIN_PASSWORD",
              "PORTSCANNER_ADMIN_USERNAME", "PORTSCANNER_ADMIN_PASSWORD"):
    os.environ.pop(_name, None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import database  # noqa: E402
import main  # noqa: E402
import models  # noqa: E402
from modules.docker_service import docker_service  # noqa: E402

LOOPBACK_V4 = ("127.0.0.1", 50000)
LOOPBACK_V6 = ("::1", 50000)
REMOTE = ("203.0.113.5", 50000)


def _docker_unavailable():
    raise RuntimeError("Docker is not available in tests")


@pytest.fixture(autouse=True)
def db_engine(tmp_path):
    """A fresh SQLite file per test, wired in through dependency_overrides."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    models.Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    main.reset_runtime_state()
    docker_service.set_docker_client_factory(_docker_unavailable)
    main.app.dependency_overrides[database.get_db] = override_get_db
    try:
        yield engine
    finally:
        main.app.dependency_overrides.pop(database.get_db, None)
        main.reset_runtime_state()
        engine.dispose()


@pytest.fixture
def db_session(db_engine):
    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    db = Session()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def make_client():
    clients = []

    def _make(host_port=LOOPBACK_V4):
        c = TestClient(main.app, client=host_port)
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.close()


@pytest.fixture
def client(make_client):
    return make_client(LOOPBACK_V4)


@pytest.fixture
def logged_in_client(client):
    """Registers the first account, logs in and sets the Bearer header."""
    r = client.post("/api/register", data={"username": "admin", "password": "correct-horse-1",
                                           "setup_code": SETUP_CODE})
    assert r.status_code == 200
    r = client.post("/api/login", data={"username": "admin", "password": "correct-horse-1"})
    assert r.status_code == 200
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


class FakeContainers:
    def list(self, **kwargs):
        return []

    def get(self, container_id):
        import docker.errors

        raise docker.errors.NotFound("no such container")


class FakeDockerClient:
    def __init__(self):
        self.containers = FakeContainers()

    def ping(self):
        return True


@pytest.fixture
def fake_docker():
    """Makes Docker available through a fake client with no containers."""
    fake = FakeDockerClient()
    docker_service.set_docker_client_factory(lambda: fake)
    return fake


class FakeProcess:
    def __init__(self, pid=1234, name="fakeproc"):
        self.pid = pid
        self._name = name
        self.info = {"pid": pid, "name": name, "username": "tester",
                     "cpu_percent": 0.0, "memory_percent": 0.0, "status": "running"}

    def name(self):
        return self._name

    def is_running(self):
        return True


@pytest.fixture
def fake_processes(monkeypatch):
    """Patches the public psutil entry points with simple fakes."""
    import psutil

    procs = {1234: FakeProcess(1234, "fakeproc")}

    def process_iter(attrs=None, ad_value=None):
        return iter(list(procs.values()))

    def Process(pid=None):
        if pid not in procs:
            raise psutil.NoSuchProcess(pid)
        return procs[pid]

    monkeypatch.setattr(psutil, "process_iter", process_iter)
    monkeypatch.setattr(psutil, "Process", Process)
    return procs
