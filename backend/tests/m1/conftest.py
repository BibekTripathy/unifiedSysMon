"""
Fixtures for the M1 tests. The M0 harness in ../conftest.py (fresh database, runtime reset,
unavailable Docker, `client`, `logged_in_client`, `fake_docker`, ...) applies here too.

Everything fake here patches public entry points only: `psutil.net_connections`,
`psutil.Process`, `psutil.process_iter`, `time.sleep` and the Docker client factory. No real
process is ever signalled and no Docker daemon is contacted.
"""
import collections
import socket
import time

import psutil
import pytest
from fastapi.testclient import TestClient

import main

LOOPBACK_V4 = ("127.0.0.1", 50000)

Addr = collections.namedtuple("Addr", ["ip", "port"])
Conn = collections.namedtuple("Conn", ["fd", "family", "type", "laddr", "raddr", "status", "pid"])


def make_conn(proto, ip, port, pid=None, status=None, raddr=()):
    """A fake psutil connection. UDP defaults to CONN_NONE, TCP to CONN_LISTEN."""
    udp = proto.upper() == "UDP"
    if status is None:
        status = psutil.CONN_NONE if udp else psutil.CONN_LISTEN
    family = socket.AF_INET6 if ip and ":" in ip else socket.AF_INET
    laddr = Addr(ip, port) if ip is not None else ()
    return Conn(-1, family, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM,
                laddr, raddr, status, pid)


@pytest.fixture
def conn_factory():
    return make_conn


@pytest.fixture
def fake_net_connections(monkeypatch):
    """Returns a setter: `set_connections([...])` patches psutil.net_connections."""
    def _set(conns):
        def net_connections(kind="inet"):
            return list(conns)
        monkeypatch.setattr(psutil, "net_connections", net_connections)
    return _set


@pytest.fixture
def sleep_calls(monkeypatch):
    """Replaces time.sleep with a recorder that does not wait."""
    calls = []
    monkeypatch.setattr(time, "sleep", lambda *a, **k: calls.append((a, k)))
    return calls


class RecordingProcess:
    """Fake psutil.Process. Every method the scanner, mapper and kill path may use."""

    def __init__(self, registry, pid):
        self.registry = registry
        self.pid = pid

    def name(self):
        return f"proc-{self.pid}"

    def username(self):
        return "tester"

    def exe(self):
        return f"/usr/bin/proc-{self.pid}"

    def cmdline(self):
        return [f"/usr/bin/proc-{self.pid}", "--flag"]

    def status(self):
        return "running"

    def create_time(self):
        return 1_700_000_000.0

    def is_running(self):
        return True

    def memory_info(self):
        return collections.namedtuple("mem", ["rss", "vms"])(50 * 1024 * 1024, 100 * 1024 * 1024)

    def cpu_percent(self, interval=None):
        self.registry.cpu_calls.append((self.pid, interval))
        if interval:  # real psutil blocks for `interval` seconds
            time.sleep(interval)
        return 0.0

    def parents(self):
        return [RecordingProcess(self.registry, p) for p in self.registry.parent_pids]

    def parent(self):
        return None

    def terminate(self):
        self.registry.terminate_calls.append(self.pid)
        err = self.registry.terminate_errors.get(self.pid)
        if err:
            raise err

    kill = terminate


class ProcessRegistry:
    def __init__(self):
        self.constructed = []        # every pid psutil.Process(...) was called with
        self.cpu_calls = []          # (pid, interval)
        self.terminate_calls = []    # pids that had terminate() called
        self.terminate_errors = {}   # pid -> exception raised by terminate()
        self.construct_errors = {}   # pid -> exception raised by psutil.Process(pid)
        self.parent_pids = [4242, 4343]  # what psutil.Process(os.getpid()).parents() returns

    def __call__(self, pid=None):
        import os
        pid = os.getpid() if pid is None else pid
        self.constructed.append(pid)
        err = self.construct_errors.get(pid)
        if err:
            raise err
        return RecordingProcess(self, pid)


@pytest.fixture
def process_registry(monkeypatch):
    """psutil.Process returns a recording fake for every pid (including os.getpid())."""
    registry = ProcessRegistry()
    monkeypatch.setattr(psutil, "Process", registry)
    return registry


@pytest.fixture
def quiet_client(logged_in_client):
    """Logged-in client that returns 500 responses instead of re-raising server errors."""
    c = TestClient(main.app, client=LOOPBACK_V4, raise_server_exceptions=False)
    c.headers["Authorization"] = logged_in_client.headers["Authorization"]
    yield c
    c.close()


# --- Docker ---------------------------------------------------------------------------

class SparseContainer:
    """What `containers.list(sparse=True)` yields: only `attrs`; reads that would need an
    extra API call are recorded."""

    def __init__(self, log, attrs):
        self._log = log
        self.attrs = attrs
        self.name = None
        self.status = None

    @property
    def image(self):
        self._log.image_reads.append(self.attrs.get("Id"))
        return collections.namedtuple("Image", ["tags"])([])

    @property
    def short_id(self):
        return self.attrs["Id"][:12]

    def reload(self):
        self._log.api_calls.append(("reload", self.attrs.get("Id")))

    def inspect(self):
        self._log.api_calls.append(("inspect", self.attrs.get("Id")))


class ActionContainer:
    """Container for control/logs tests; records which method was called."""

    def __init__(self, calls, logs=b"line one\nline two\n"):
        self.calls = calls
        self._logs = logs

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def restart(self):
        self.calls.append("restart")

    def remove(self, **kwargs):
        self.calls.append("remove")

    def logs(self, **kwargs):
        self.calls.append("logs")
        return self._logs


class FakeContainersApi:
    def __init__(self, log):
        self._log = log

    def list(self, **kwargs):
        self._log.api_calls.append(("containers.list", kwargs))
        return [SparseContainer(self._log, a) for a in self._log.sparse_attrs]

    def get(self, container_id):
        import docker.errors
        self._log.api_calls.append(("containers.get", container_id))
        if self._log.get_error is not None:
            raise self._log.get_error
        if container_id not in self._log.known:
            raise docker.errors.NotFound("no such container")
        return self._log.known[container_id]


class CountingDockerClient:
    """Docker client that records every API call (ping excluded)."""

    def __init__(self):
        self.api_calls = []
        self.image_reads = []
        self.sparse_attrs = []
        self.known = {}          # container id -> ActionContainer
        self.get_error = None    # raised by containers.get when set
        self.action_calls = []   # method names called on ActionContainers
        self.containers = FakeContainersApi(self)

    def ping(self):
        return True

    def __getattr__(self, name):
        # Anything else (images, api, df, ...) is an unexpected API call.
        if name.startswith("__"):
            raise AttributeError(name)
        self.__dict__.setdefault("api_calls", []).append(("client." + name, None))
        raise AttributeError(name)


@pytest.fixture
def counting_docker():
    """Available Docker client that records API calls and holds sparse-shaped containers."""
    from modules.docker_service import docker_service
    fake = CountingDockerClient()
    docker_service.set_docker_client_factory(lambda: fake)
    return fake


@pytest.fixture
def action_container_factory():
    return ActionContainer
