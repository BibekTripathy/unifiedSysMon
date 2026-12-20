"""
Fixtures for the scan-limit and lookup-deadline tests. The harness in ../conftest.py
(fresh database, runtime reset, `client`, `make_client`, `logged_in_client`) applies too.

Nothing here touches the network: connects and resolvers are fakes. The helpers are
copied from the M2 fixtures on purpose, so this folder does not depend on another test
package.
"""
import asyncio
import threading
import time

import pytest


class FakeReader:
    async def read(self, n=-1):
        return b""

    async def readline(self):
        return b""


class FakeWriter:
    def close(self):
        pass

    async def wait_closed(self):
        return None

    def is_closing(self):
        return True

    def get_extra_info(self, name, default=None):
        return default


async def blocking_connect(host, port):
    """Never completes until the job is cancelled, so the job stays 'running'."""
    await asyncio.Event().wait()


async def quick_connect(host, port):
    """Every port is refused at once, so a job finishes straight away."""
    raise ConnectionRefusedError(111, "refused")


@pytest.fixture
def job_manager():
    from modules.netscan_jobs import job_manager as jm
    return jm


@pytest.fixture
def blocking(job_manager):
    job_manager.set_connect(blocking_connect)


@pytest.fixture
def fast_connect(job_manager):
    job_manager.set_connect(quick_connect)


@pytest.fixture
def release():
    """An Event that slow resolvers wait on. Set at teardown so abandoned threads exit."""
    ev = threading.Event()
    yield ev
    ev.set()


@pytest.fixture
def slow_resolver(release):
    """Resolver that blocks (up to 30 s, or until teardown) and then answers."""
    def resolve(name):
        release.wait(30)
        return ["10.0.0.9"]
    return resolve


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
