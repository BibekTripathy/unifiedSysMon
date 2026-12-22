"""S14: the desktop backend sends no CORS headers and accepts only loopback Host values."""
import os
import subprocess
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import main
from conftest import BACKEND_DIR, LOCAL_TOKEN

ORIGIN = "http://evil.example"
PREFLIGHT = {
    "Origin": ORIGIN,
    "Access-Control-Request-Method": "GET",
    "Access-Control-Request-Headers": "Authorization",
}


def client_for(desktop):
    app = FastAPI()

    @app.get("/thing")
    def thing():
        return {"ok": True}

    main.configure_browser_access(app, desktop=desktop)
    return TestClient(app, base_url="http://127.0.0.1:43123")


@pytest.mark.parametrize("host", [
    "127.0.0.1", "127.0.0.1:43123", "localhost", "localhost:8000", "[::1]", "[::1]:43123",
])
def test_desktop_accepts_loopback_hosts(host):
    r = client_for(desktop=True).get("/thing", headers={"Host": host})
    assert r.status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:43123", "127.0.0.1.evil.example", "localhost.evil.example:80",
    "192.168.1.5:8000", "0.0.0.0:43123", "[2001:db8::1]:43123",
])
def test_desktop_refuses_other_hosts(host):
    r = client_for(desktop=True).get("/thing", headers={"Host": host})
    assert r.status_code == 400


def test_desktop_sends_no_cors_header():
    r = client_for(desktop=True).get("/thing", headers={"Origin": ORIGIN})
    assert r.status_code == 200
    assert "access-control-allow-origin" not in r.headers


def test_desktop_does_not_approve_a_preflight():
    r = client_for(desktop=True).options("/thing", headers=PREFLIGHT)
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("host", ["evil.example", "192.168.1.5:8000", "[2001:db8::1]:8000"])
def test_server_mode_accepts_any_host(host):
    r = client_for(desktop=False).get("/thing", headers={"Host": host})
    assert r.status_code == 200


def test_server_mode_keeps_cors():
    client = client_for(desktop=False)
    r = client.get("/thing", headers={"Origin": ORIGIN})
    assert r.headers.get("access-control-allow-origin") == "*"

    preflight = client.options("/thing", headers=PREFLIGHT)
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"
    assert "authorization" in preflight.headers.get("access-control-allow-headers", "").lower()


def test_the_server_app_keeps_cors_and_any_host(client):
    r = client.get("/api/info", headers={"Origin": ORIGIN, "Host": "monitor.example:8000"})
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "*"


# The mode is read when main is imported, so the real desktop app needs its own process.
DESKTOP_APP_CHECK = """
from fastapi.testclient import TestClient
import main
from modules.docker_service import docker_service

def no_docker():
    raise RuntimeError("Docker is not available in tests")

docker_service.set_docker_client_factory(no_docker)
client = TestClient(main.app, base_url="http://127.0.0.1:43123", client=("127.0.0.1", 50000))
good = client.get("/api/info", headers={"Origin": "http://evil.example"})
rebound = client.get("/api/info", headers={"Host": "evil.example:43123"})
print(good.status_code, "access-control-allow-origin" in good.headers, rebound.status_code)
"""


def test_the_desktop_app_is_closed_to_other_websites(tmp_path):
    env = dict(os.environ)
    env.update(UNIFIEDSYSMON_MODE="desktop", UNIFIEDSYSMON_DATA_DIR=str(tmp_path),
               UNIFIEDSYSMON_LOCAL_TOKEN=LOCAL_TOKEN)
    done = subprocess.run([sys.executable, "-c", DESKTOP_APP_CHECK], cwd=BACKEND_DIR, env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().splitlines()[-1] == "200 False 400"
