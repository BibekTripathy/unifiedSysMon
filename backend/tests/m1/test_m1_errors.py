"""M1 item 6: HTTP status codes for errors; the exception text is never in the body."""
import docker.errors
import psutil
import pytest

import main

MARKER = "leak-marker-123"
LEAK = RuntimeError(MARKER)


# --- unexpected exceptions: 500 and no leak ---------------------------------------------

def _boom(*args, **kwargs):
    raise LEAK


def _assert_500_without_leak(r):
    assert r.status_code == 500
    assert MARKER not in r.text


def test_scan_unexpected_error_is_500(quiet_client, monkeypatch):
    monkeypatch.setattr(psutil, "net_connections", _boom)
    _assert_500_without_leak(quiet_client.get("/api/scan"))


def test_metrics_unexpected_error_is_500(quiet_client, monkeypatch):
    monkeypatch.setattr(psutil, "cpu_percent", _boom)
    _assert_500_without_leak(quiet_client.get("/api/metrics"))


def test_processes_unexpected_error_is_500(quiet_client, monkeypatch, sleep_calls):
    monkeypatch.setattr(psutil, "process_iter", _boom)
    _assert_500_without_leak(quiet_client.get("/api/processes"))


def test_kill_unexpected_error_is_500(quiet_client, process_registry):
    process_registry.construct_errors[777001] = LEAK
    _assert_500_without_leak(quiet_client.post("/api/processes/777001/kill"))


def test_docker_list_unexpected_error_is_500(quiet_client, counting_docker):
    counting_docker.get_error = None
    counting_docker.containers.list = _boom
    _assert_500_without_leak(quiet_client.get("/api/docker/containers"))


def test_docker_control_unexpected_error_is_500(quiet_client, counting_docker):
    counting_docker.get_error = LEAK
    r = quiet_client.post("/api/docker/containers/abc/control", json={"action": "start"})
    _assert_500_without_leak(r)


def test_docker_logs_unexpected_error_is_500(quiet_client, counting_docker):
    counting_docker.get_error = LEAK
    _assert_500_without_leak(quiet_client.get("/api/docker/containers/abc/logs"))


# --- scan: 403 --------------------------------------------------------------------------

@pytest.mark.parametrize("error", [psutil.AccessDenied(), PermissionError("denied")],
                         ids=["AccessDenied", "PermissionError"])
def test_scan_permission_errors_are_403(quiet_client, monkeypatch, error):
    def deny(*args, **kwargs):
        raise error
    monkeypatch.setattr(psutil, "net_connections", deny)
    assert quiet_client.get("/api/scan").status_code == 403


# --- kill -------------------------------------------------------------------------------

def test_kill_no_such_process_is_404(quiet_client, process_registry):
    process_registry.construct_errors[777002] = psutil.NoSuchProcess(777002)
    assert quiet_client.post("/api/processes/777002/kill").status_code == 404


def test_kill_access_denied_is_403(quiet_client, process_registry):
    process_registry.terminate_errors[777003] = psutil.AccessDenied(777003)
    assert quiet_client.post("/api/processes/777003/kill").status_code == 403
    assert process_registry.terminate_calls == [777003]


def test_kill_success_is_200(quiet_client, process_registry):
    # an unknown process is reported as 404 (a success path must not mask it)
    process_registry.construct_errors[777005] = psutil.NoSuchProcess(777005)
    assert quiet_client.post("/api/processes/777005/kill").status_code == 404
    r = quiet_client.post("/api/processes/777004/kill")
    assert r.status_code == 200
    assert r.json()["status"] == "success"
    assert process_registry.terminate_calls == [777004]


# --- docker containers ------------------------------------------------------------------

def test_docker_list_unavailable_is_503(quiet_client):
    # The M0 harness leaves Docker unavailable (the factory raises).
    assert quiet_client.get("/api/docker/containers").status_code == 503


@pytest.mark.parametrize("action", ["explode", "pause", "", "START"])
def test_docker_control_bad_action_is_422(quiet_client, counting_docker, action_container_factory,
                                          action):
    counting_docker.known["abc"] = action_container_factory(counting_docker.action_calls)
    r = quiet_client.post("/api/docker/containers/abc/control", json={"action": action})
    assert r.status_code == 422
    assert counting_docker.action_calls == []


def test_docker_control_unavailable_is_503(quiet_client):
    r = quiet_client.post("/api/docker/containers/abc/control", json={"action": "start"})
    assert r.status_code == 503


def test_docker_control_not_found_is_404(quiet_client, counting_docker):
    r = quiet_client.post("/api/docker/containers/missing/control", json={"action": "stop"})
    assert r.status_code == 404


@pytest.mark.parametrize("action", ["start", "stop", "restart", "remove"])
def test_docker_control_success_is_200(quiet_client, counting_docker, action_container_factory,
                                       action):
    # an unknown container is 404, a known one succeeds
    r = quiet_client.post("/api/docker/containers/missing/control", json={"action": action})
    assert r.status_code == 404
    counting_docker.known["abc"] = action_container_factory(counting_docker.action_calls)
    r = quiet_client.post("/api/docker/containers/abc/control", json={"action": action})
    assert r.status_code == 200
    assert counting_docker.action_calls == [action]


# --- docker logs ------------------------------------------------------------------------

def test_docker_logs_unavailable_is_503(quiet_client):
    assert quiet_client.get("/api/docker/containers/abc/logs").status_code == 503


def test_docker_logs_not_found_is_404(quiet_client, counting_docker):
    assert quiet_client.get("/api/docker/containers/missing/logs").status_code == 404


def test_docker_logs_success_is_200_with_string(quiet_client, counting_docker,
                                                action_container_factory):
    assert quiet_client.get("/api/docker/containers/missing/logs").status_code == 404
    counting_docker.known["abc"] = action_container_factory(counting_docker.action_calls)
    r = quiet_client.get("/api/docker/containers/abc/logs")
    assert r.status_code == 200
    assert isinstance(r.json()["logs"], str)
    assert "line one" in r.json()["logs"]
