"""M1 item 7: query parameter bounds."""
import pytest


def test_processes_limit_bounds(logged_in_client, fake_processes, sleep_calls):
    for bad in ("0", "-1", "501", "100000", "abc"):
        r = logged_in_client.get("/api/processes", params={"limit": bad})
        assert r.status_code == 422, f"limit={bad} gave {r.status_code}"
    for good in ("1", "50", "500"):
        r = logged_in_client.get("/api/processes", params={"limit": good})
        assert r.status_code == 200, f"limit={good} gave {r.status_code}"
    assert logged_in_client.get("/api/processes").status_code == 200  # default 50


@pytest.mark.parametrize("bad", ["0", "-1", "501", "100000"])
def test_processes_limit_rejected(logged_in_client, fake_processes, sleep_calls, bad):
    assert logged_in_client.get("/api/processes", params={"limit": bad}).status_code == 422


def test_logs_tail_bounds(logged_in_client, counting_docker, action_container_factory):
    counting_docker.known["abc"] = action_container_factory(counting_docker.action_calls)
    for bad in ("0", "-1", "5001", "100000", "abc"):
        r = logged_in_client.get("/api/docker/containers/abc/logs", params={"tail": bad})
        assert r.status_code == 422, f"tail={bad} gave {r.status_code}"
    for good in ("1", "100", "5000"):
        r = logged_in_client.get("/api/docker/containers/abc/logs", params={"tail": good})
        assert r.status_code == 200, f"tail={good} gave {r.status_code}"
    assert logged_in_client.get("/api/docker/containers/abc/logs").status_code == 200


@pytest.mark.parametrize("bad", ["0", "-1", "5001", "100000"])
def test_logs_tail_rejected(logged_in_client, counting_docker, action_container_factory, bad):
    counting_docker.known["abc"] = action_container_factory(counting_docker.action_calls)
    r = logged_in_client.get("/api/docker/containers/abc/logs", params={"tail": bad})
    assert r.status_code == 422
