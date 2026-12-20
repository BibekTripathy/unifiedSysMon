"""Audit 2, batch 2: null fields in the process list, and host_count on network scan jobs."""
import time

import psutil

from tests.m2.conftest import make_open_connect, wait_for_state


class FakeProc:
    """Looks like a psutil.Process from process_iter: an .info dict and cpu_percent()."""

    def __init__(self, pid, **info):
        base = {"pid": pid, "name": f"p{pid}", "username": "me", "status": "running",
                "cpu_percent": 0.0, "memory_percent": 1.0}
        base.update(info)
        self.info = base

    def cpu_percent(self, interval=None):
        return 0.0


def test_processes_with_null_fields(logged_in_client, monkeypatch):
    procs = [
        FakeProc(1, cpu_percent=None, name=None),
        FakeProc(2, cpu_percent=5.0),
        FakeProc(3, cpu_percent=None, username=None, memory_percent=None),
        FakeProc(4, cpu_percent=50.0),
        FakeProc(5, cpu_percent=0.0),
    ]
    monkeypatch.setattr(time, "sleep", lambda *a, **k: None)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None, ad_value=None: iter(procs))

    r = logged_in_client.get("/api/processes")
    assert r.status_code == 200
    rows = r.json()["data"]
    assert len(rows) == 5

    # Numeric CPU first, highest first. Rows with null CPU sort as 0, so they come last.
    assert [row["pid"] for row in rows[:2]] == [4, 2]
    assert {row["pid"] for row in rows[2:]} == {1, 3, 5}
    by_pid = {row["pid"]: row for row in rows}
    assert by_pid[1]["cpu_percent"] is None and by_pid[1]["name"] is None
    assert by_pid[3]["cpu_percent"] is None
    assert by_pid[3]["username"] is None and by_pid[3]["memory_percent"] is None
    assert by_pid[2]["cpu_percent"] == 5.0


def test_netscan_job_reports_host_count(logged_in_client):
    from modules.netscan_jobs import job_manager
    job_manager.set_connect(make_open_connect({22}))
    r = logged_in_client.post("/api/netscan", json={"targets": "127.0.0.1", "ports": "22"})
    assert r.status_code == 202
    started = r.json()["data"]
    assert started["host_count"] == 1

    wait_for_state(logged_in_client, started["id"], {"completed"})
    got = logged_in_client.get(f"/api/netscan/{started['id']}").json()["data"]
    assert got["host_count"] == 1
