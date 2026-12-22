"""S21: /docs, /redoc and /openapi.json are off when server.py starts the app.

The app is built when main is imported, so each configuration needs its own process.
"""
import json
import os
import subprocess
import sys

import pytest

from conftest import BACKEND_DIR

PAGE_MARKER = "UNIFIEDSYSMON-DOCS-TEST-APP-PAGE"
DOCS_PATHS = ["/docs", "/redoc", "/openapi.json"]

# Asks the app in the child process for each page and prints what came back.
LOOK = """
import json
from fastapi.testclient import TestClient

def look(app):
    import settings  # only now: server.main sets the environment before it is first imported

    client = TestClient(app, base_url="http://127.0.0.1:43199", client=("127.0.0.1", 50000))
    pages = {}
    for path in ["/docs", "/redoc", "/openapi.json", "/some-frontend-route", "/api/info"]:
        r = client.get(path)
        pages[path] = {"status": r.status_code, "body": r.text,
                       "type": r.headers.get("content-type", ""),
                       "csp": r.headers.get("content-security-policy")}
    print("RESULT " + json.dumps({"enabled": getattr(settings, "DOCS_ENABLED", None), "pages": pages}))
"""

# server.main starts the app as usual, except that uvicorn.run only looks: nothing listens.
THROUGH_SERVER = LOOK + """
import sys
import uvicorn
import server

uvicorn.run = lambda app, **kwargs: look(app)
sys.exit(server.main(sys.argv[1:]))
"""

THROUGH_MAIN = LOOK + """
import main

look(main.app)
"""


def start(tmp_path, code, args=(), docs=None):
    """Runs `code` in a new process with a temporary data folder and built frontend."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(f"<html><body>{PAGE_MARKER}</body></html>", encoding="utf-8")
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("UNIFIEDSYSMON_", "PORTSCANNER_"))}
    env["UNIFIEDSYSMON_DATA_DIR"] = str(tmp_path / "data")
    env["UNIFIEDSYSMON_FRONTEND_DIST"] = str(dist)
    if docs is not None:
        env["UNIFIEDSYSMON_DOCS"] = docs
    done = subprocess.run([sys.executable, "-c", code, *args], cwd=BACKEND_DIR, env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    results = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert len(results) == 1, done.stdout
    return json.loads(results[0][len("RESULT "):])


def through_server(tmp_path, mode="server", docs=None):
    args = ["--mode", mode, "--host", "127.0.0.1", "--port", "43199",
            "--data-dir", str(tmp_path / "data")]
    return start(tmp_path, THROUGH_SERVER, args, docs)


def assert_docs_off(result):
    pages = result["pages"]
    app_page = pages["/some-frontend-route"]
    assert PAGE_MARKER in app_page["body"]
    assert "default-src 'self'" in app_page["csp"]
    for path in DOCS_PATHS:
        page = pages[path]
        assert page["status"] == 200, path
        assert page["body"] == app_page["body"], path
        assert page["csp"] == app_page["csp"], path
    assert pages["/api/info"]["status"] == 200
    assert result["enabled"] is False  # settings.DOCS_ENABLED


def assert_docs_on(result):
    pages = result["pages"]
    for path, word in [("/docs", "swagger"), ("/redoc", "redoc")]:
        page = pages[path]
        assert page["status"] == 200, path
        assert word in page["body"].lower(), path
        assert PAGE_MARKER not in page["body"], path
        assert page["csp"] is None, path
    schema = pages["/openapi.json"]
    assert schema["status"] == 200
    assert schema["type"].startswith("application/json")
    assert "/api/info" in json.loads(schema["body"])["paths"]
    assert pages["/api/info"]["status"] == 200
    assert result["enabled"] is True  # settings.DOCS_ENABLED


@pytest.mark.parametrize("mode", ["server", "desktop"])
def test_server_py_turns_the_docs_off(tmp_path, mode):
    assert_docs_off(through_server(tmp_path, mode))


def test_server_py_keeps_the_docs_when_asked(tmp_path):
    assert_docs_on(through_server(tmp_path, docs="1"))


def test_importing_main_keeps_the_docs(tmp_path):
    assert_docs_on(start(tmp_path, THROUGH_MAIN))


def test_importing_main_with_0_turns_the_docs_off(tmp_path):
    assert_docs_off(start(tmp_path, THROUGH_MAIN, docs="0"))


@pytest.mark.parametrize("value", ["1", "false"])
def test_only_0_turns_the_docs_off(tmp_path, value):
    assert_docs_on(start(tmp_path, THROUGH_MAIN, docs=value))
