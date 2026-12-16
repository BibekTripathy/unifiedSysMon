"""M1 item 8: the kill endpoint refuses PID 0, PID 1, this process and its ancestors."""
import os

import pytest


def _kill(client, pid):
    return client.post(f"/api/processes/{pid}/kill")


@pytest.mark.parametrize("pid", [0, 1], ids=["pid0", "pid1"])
def test_kill_refuses_system_pids(quiet_client, process_registry, pid):
    assert _kill(quiet_client, pid).status_code == 403
    assert process_registry.terminate_calls == []


def test_kill_refuses_own_pid(quiet_client, process_registry):
    assert _kill(quiet_client, os.getpid()).status_code == 403
    assert process_registry.terminate_calls == []


def test_kill_refuses_every_parent_of_own_process(quiet_client, process_registry):
    process_registry.parent_pids = [4242, 4343, 4444]
    for pid in process_registry.parent_pids:
        assert _kill(quiet_client, pid).status_code == 403, pid
    assert process_registry.terminate_calls == []


def test_kill_allows_an_ordinary_pid(quiet_client, process_registry):
    process_registry.parent_pids = [4242, 4343]
    assert _kill(quiet_client, 1).status_code == 403  # the guard exists...
    r = _kill(quiet_client, 987654)                   # ...and does not block other pids
    assert r.status_code == 200
    assert process_registry.terminate_calls == [987654]
