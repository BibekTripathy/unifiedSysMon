"""S2: X-Forwarded-For must not choose the address the login lockout counts."""
import os
import sys

import pytest
import uvicorn

import server


@pytest.fixture
def uvicorn_calls(monkeypatch):
    """Records uvicorn.run instead of serving; server.main's global changes are undone."""
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(sys, "path", list(sys.path))
    return calls


def test_server_does_not_trust_proxy_headers(uvicorn_calls):
    assert server.main(["--host", "127.0.0.1", "--port", "8765"]) == 0

    assert len(uvicorn_calls) == 1
    assert uvicorn_calls[0].get("proxy_headers") is False


def test_server_still_serves_on_the_requested_port(uvicorn_calls):
    assert server.main(["--port", "8765"]) == 0

    assert uvicorn_calls[0]["port"] == 8765
    assert uvicorn_calls[0]["host"]
