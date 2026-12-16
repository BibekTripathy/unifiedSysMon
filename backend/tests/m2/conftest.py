"""
Fixtures for the M2 tests. The M0 harness in ../conftest.py (fresh database, runtime reset,
`client`, `make_client`, `logged_in_client`) applies here too.

Nothing here leaves the machine: scans of non-loopback addresses go through a fake connect
function and a fake resolver, so no real connection or DNS lookup is made.
"""
import asyncio
import socket
import time

import pytest

import main


class FakeReader:
    def __init__(self, data=b""):
        self._data = data

    async def read(self, n=-1):
        data, self._data = self._data, b""
        return data[:n] if n and n > 0 else data

    async def readline(self):
        return await self.read()


class FakeWriter:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True

    async def wait_closed(self):
        return None

    def is_closing(self):
        return self.closed

    def get_extra_info(self, name, default=None):
        return default


def make_open_connect(open_ports=None, banner=b"", record=None):
    """Connect function: ports in `open_ports` (all if None) succeed, others are refused."""
    async def connect(host, port):
        if record is not None:
            record.append((host, port))
        if open_ports is not None and port not in open_ports:
            raise ConnectionRefusedError(111, "refused")
        return FakeReader(banner), FakeWriter()
    return connect


async def blocking_connect(host, port):
    """Never completes until cancelled."""
    await asyncio.Event().wait()


@pytest.fixture
def open_connect():
    return make_open_connect


@pytest.fixture
def job_manager():
    from modules.netscan_jobs import job_manager as jm
    return jm


@pytest.fixture
def fast_connect(job_manager):
    """Port 22 open, everything else refused, no waiting."""
    job_manager.set_connect(make_open_connect({22}))
    return None


@pytest.fixture
def blocking(job_manager):
    job_manager.set_connect(blocking_connect)
    return None


@pytest.fixture
def listener():
    """Opens a TCP listener on 127.0.0.1 (ephemeral port). Returns a factory."""
    socks = []

    def _make(send=None):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        s.listen(16)
        s.settimeout(0.2)
        socks.append(s)
        if send is not None:
            import threading

            def serve():
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        c, _ = s.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        return
                    try:
                        c.sendall(send)
                        time.sleep(0.2)
                    finally:
                        c.close()
            threading.Thread(target=serve, daemon=True).start()
        return s, s.getsockname()[1]

    yield _make
    for s in socks:
        s.close()


@pytest.fixture
def closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_for_state(client, job_id, states, timeout=5.0):
    deadline = time.monotonic() + timeout
    data = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/netscan/{job_id}")
        assert r.status_code == 200
        data = r.json()["data"]
        if data["state"] in states:
            return data
        time.sleep(0.03)
    raise AssertionError(f"job {job_id} did not reach {states}; last: {data}")


@pytest.fixture
def wait_state():
    return wait_for_state


@pytest.fixture
def second_user_client(logged_in_client, make_client):
    """A client logged in as a second account (registered with the first user's token)."""
    r = logged_in_client.post("/api/register",
                              data={"username": "second", "password": "correct-horse-2"})
    assert r.status_code == 200
    c = make_client()
    r = c.post("/api/login", data={"username": "second", "password": "correct-horse-2"})
    assert r.status_code == 200
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c
