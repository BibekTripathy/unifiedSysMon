import pytest

from .conftest import make_open_connect, wait_for_state


def post(c, **body):
    body.setdefault("targets", "10.0.0.1")
    return c.post("/api/netscan", json=body)


# ---------------------------------------------------------------- auth

def test_all_routes_need_login(client):
    assert client.post("/api/netscan", json={"targets": "10.0.0.1"}).status_code == 401
    assert client.get("/api/netscan").status_code == 401
    assert client.get("/api/netscan/abc").status_code == 401
    assert client.delete("/api/netscan/abc").status_code == 401


# ---------------------------------------------------------------- start and results

def test_start_returns_202(logged_in_client, fast_connect):
    r = post(logged_in_client, ports="21,22,23")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "success"
    data = body["data"]
    assert isinstance(data["id"], str) and data["id"]
    assert data["state"] == "running"
    assert data["progress"]["total"] == 3
    assert data["progress"]["done"] == 0


def test_job_completes_with_counts_and_results(logged_in_client, fast_connect):
    r = post(logged_in_client, targets="10.0.0.1 10.0.0.2", ports="21,22,23")
    job_id = r.json()["data"]["id"]
    data = wait_for_state(logged_in_client, job_id, {"completed"})
    assert data["id"] == job_id
    assert data["counts"] == {"open": 2, "closed": 4, "filtered": 0, "error": 0}
    assert data["progress"] == {"done": 6, "total": 6}
    assert sorted((x["host"], x["port"]) for x in data["results"]) == [
        ("10.0.0.1", 22), ("10.0.0.2", 22)]
    assert all(x["state"] == "open" for x in data["results"])
    assert data["started_at"] is not None and data["finished_at"] is not None
    for key in ("targets", "ports", "concurrency", "timeout_ms", "banner"):
        assert key in data


def test_defaults_are_reported(logged_in_client, fast_connect):
    job_id = post(logged_in_client).json()["data"]["id"]
    data = wait_for_state(logged_in_client, job_id, {"completed"})
    assert data["concurrency"] == 200
    assert data["timeout_ms"] == 800
    assert data["banner"] is False
    assert data["progress"]["total"] == 100  # top100


def test_include_all_returns_every_probe(logged_in_client, fast_connect):
    job_id = post(logged_in_client, ports="21,22,23").json()["data"]["id"]
    wait_for_state(logged_in_client, job_id, {"completed"})
    r = logged_in_client.get(f"/api/netscan/{job_id}", params={"include": "all"})
    assert r.status_code == 200
    results = r.json()["data"]["results"]
    assert sorted(x["port"] for x in results) == [21, 22, 23]
    assert {x["port"]: x["state"] for x in results} == {21: "closed", 22: "open", 23: "closed"}
    for x in results:
        for key in ("host", "port", "state", "latency_ms", "banner", "service"):
            assert key in x


def test_banner_job(logged_in_client, job_manager):
    job_manager.set_connect(make_open_connect({22}, banner=b"SSH-2.0-test\r\n"))
    job_id = post(logged_in_client, ports="22", banner=True).json()["data"]["id"]
    data = wait_for_state(logged_in_client, job_id, {"completed"})
    assert data["results"][0]["banner"] == "SSH-2.0-test"
    assert data["results"][0]["service"] == "SSH"


def test_hostname_through_resolver(logged_in_client, job_manager, fast_connect):
    job_manager.set_resolver(lambda name: ["10.0.0.7", "10.0.0.8"])
    r = post(logged_in_client, targets="box.local", ports="22")
    assert r.status_code == 202
    assert r.json()["data"]["progress"]["total"] == 2


def test_unresolvable_hostname_is_422(logged_in_client, job_manager, fast_connect):
    def resolver(name):
        raise OSError("no such host")
    job_manager.set_resolver(resolver)
    assert post(logged_in_client, targets="nope.invalid").status_code == 422


# ---------------------------------------------------------------- validation

@pytest.mark.parametrize("body", [
    {"ports": "90-80"},
    {"ports": ""},
    {"ports": "abc"},
    {"ports": "70000"},
    {"ports": "nopreset"},
    {"targets": ""},
    {"targets": "10.0.0.1/99"},
    {"targets": "10.0.0.0/8"},
    {"targets": "10.0.0.0/24", "ports": "1-300"},
    {"concurrency": 0},
    {"concurrency": 501},
    {"concurrency": -5},
    {"timeout_ms": 49},
    {"timeout_ms": 5001},
    {"timeout_ms": 0},
])
def test_invalid_requests_are_422(logged_in_client, fast_connect, body):
    assert post(logged_in_client, **body).status_code == 422


def test_missing_targets_is_422(logged_in_client, fast_connect):
    assert logged_in_client.post("/api/netscan", json={}).status_code == 422


@pytest.mark.parametrize("body", [{"concurrency": 1}, {"concurrency": 500},
                                  {"timeout_ms": 50}, {"timeout_ms": 5000}])
def test_limit_boundaries_accepted(logged_in_client, fast_connect, body):
    r = post(logged_in_client, ports="22", **body)
    assert r.status_code == 202
    wait_for_state(logged_in_client, r.json()["data"]["id"], {"completed"})


# ---------------------------------------------------------------- target policy

def test_public_target_forbidden_by_default(logged_in_client, fast_connect):
    assert post(logged_in_client, targets="8.8.8.8").status_code == 403


def test_public_target_allowed_with_env(logged_in_client, fast_connect, monkeypatch):
    monkeypatch.setenv("UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC", "1")
    r = post(logged_in_client, targets="8.8.8.8", ports="22")
    assert r.status_code == 202
    data = wait_for_state(logged_in_client, r.json()["data"]["id"], {"completed"})
    assert data["counts"]["open"] == 1


def test_public_hostname_forbidden(logged_in_client, job_manager, fast_connect):
    job_manager.set_resolver(lambda name: ["93.184.216.34"])
    assert post(logged_in_client, targets="example.test").status_code == 403


@pytest.mark.parametrize("flag", [None, "1"])
@pytest.mark.parametrize("target", ["169.254.169.254", "fe80::1", "::ffff:169.254.169.254"])
def test_link_local_always_forbidden(logged_in_client, fast_connect, monkeypatch, flag, target):
    if flag:
        monkeypatch.setenv("UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC", flag)
    assert post(logged_in_client, targets=target).status_code == 403


# ---------------------------------------------------------------- caps, cancel, ownership

def test_third_running_job_gets_429(logged_in_client, blocking):
    ids = []
    for _ in range(2):
        r = post(logged_in_client, ports="22")
        assert r.status_code == 202
        ids.append(r.json()["data"]["id"])
    assert post(logged_in_client, ports="22").status_code == 429
    for i in ids:
        logged_in_client.delete(f"/api/netscan/{i}")


def test_delete_cancels_and_frees_slot(logged_in_client, blocking):
    ids = [post(logged_in_client, ports="22").json()["data"]["id"] for _ in range(2)]
    r = logged_in_client.delete(f"/api/netscan/{ids[0]}")
    assert r.status_code == 200
    assert r.json()["status"] == "success"
    assert r.json()["data"]["id"] == ids[0]
    data = wait_for_state(logged_in_client, ids[0], {"cancelled"}, timeout=5)
    assert data["state"] == "cancelled"
    r = post(logged_in_client, ports="22")
    assert r.status_code == 202
    for i in (ids[1], r.json()["data"]["id"]):
        logged_in_client.delete(f"/api/netscan/{i}")


def test_unknown_id_is_404(logged_in_client, fast_connect):
    assert logged_in_client.get("/api/netscan/does-not-exist").status_code == 404
    assert logged_in_client.delete("/api/netscan/does-not-exist").status_code == 404


def test_other_users_job_is_404(logged_in_client, second_user_client, blocking):
    job_id = post(logged_in_client, ports="22").json()["data"]["id"]
    assert second_user_client.get(f"/api/netscan/{job_id}").status_code == 404
    assert second_user_client.delete(f"/api/netscan/{job_id}").status_code == 404
    # still running for the owner
    assert logged_in_client.get(f"/api/netscan/{job_id}").json()["data"]["state"] == "running"
    logged_in_client.delete(f"/api/netscan/{job_id}")


def test_list_only_own_jobs(logged_in_client, second_user_client, fast_connect):
    mine = post(logged_in_client, ports="22").json()["data"]["id"]
    theirs = post(second_user_client, ports="22").json()["data"]["id"]
    wait_for_state(logged_in_client, mine, {"completed"})
    wait_for_state(second_user_client, theirs, {"completed"})
    r = logged_in_client.get("/api/netscan")
    assert r.status_code == 200
    jobs = r.json()["data"]
    assert [j["id"] for j in jobs] == [mine]
    assert "results" not in jobs[0]
    assert [j["id"] for j in second_user_client.get("/api/netscan").json()["data"]] == [theirs]


def test_list_newest_first(logged_in_client, fast_connect):
    a = post(logged_in_client, ports="22").json()["data"]["id"]
    wait_for_state(logged_in_client, a, {"completed"})
    b = post(logged_in_client, ports="22").json()["data"]["id"]
    wait_for_state(logged_in_client, b, {"completed"})
    assert [j["id"] for j in logged_in_client.get("/api/netscan").json()["data"]] == [b, a]


def test_other_requests_answer_during_scan(logged_in_client, blocking):
    job_id = post(logged_in_client, targets="10.0.0.0/28", ports="1-50").json()["data"]["id"]
    for _ in range(5):
        r = logged_in_client.get("/api/info")
        assert r.status_code == 200
    assert logged_in_client.get(f"/api/netscan/{job_id}").json()["data"]["state"] == "running"
    logged_in_client.delete(f"/api/netscan/{job_id}")


def test_reset_runtime_state_clears_jobs(logged_in_client, blocking, job_manager):
    job_id = post(logged_in_client, ports="22").json()["data"]["id"]
    import main
    main.reset_runtime_state()
    assert logged_in_client.get(f"/api/netscan/{job_id}").status_code == 404
    assert logged_in_client.get("/api/netscan").json()["data"] == []
