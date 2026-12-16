"""M1 item 3: a scan does no waiting and looks each PID up once."""
import collections

import pytest


@pytest.fixture
def scan_response(logged_in_client, fake_net_connections, process_registry, conn_factory,
                  sleep_calls):
    fake_net_connections([
        conn_factory("TCP", "0.0.0.0", 8001, pid=100),
        conn_factory("TCP", "::", 8001, pid=100),
        conn_factory("TCP", "127.0.0.1", 8002, pid=200),
        conn_factory("TCP", "127.0.0.1", 8003, pid=300),
    ])
    r = logged_in_client.get("/api/scan")
    assert r.status_code == 200
    return r


def test_process_constructed_at_most_once_per_pid(scan_response, process_registry):
    counts = collections.Counter(process_registry.constructed)
    assert set(counts) >= {100, 200, 300}
    assert all(n <= 1 for n in counts.values()), dict(counts)


def test_cpu_percent_never_waits(scan_response, process_registry):
    intervals = [i for _, i in process_registry.cpu_calls]
    assert all(not i for i in intervals), intervals  # None or 0 only


def test_scan_never_sleeps_and_keeps_process_fields(scan_response, sleep_calls):
    assert sleep_calls == []
    entries = scan_response.json()["data"]
    assert len(entries) == 4
    for e in entries:
        for field in ("memory_mb", "process_name", "process_user", "exe_path", "cmdline", "status"):
            assert field in e, field
        assert e["process_name"] == f"proc-{e['pid']}"
        assert e["memory_mb"] == pytest.approx(50.0)
        assert e["status"] == "running"
