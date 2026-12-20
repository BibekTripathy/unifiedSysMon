"""
Lookup deadline: hostname lookups share one total deadline; when it passes the request
is refused (HTTP 422) and no scan starts.
"""
import time

import pytest

from modules import netscan

DEADLINE = "UNIFIEDSYSMON_NETSCAN_LOOKUP_DEADLINE"
SLOW_BOUND = 3.0  # generous, so slow CI machines do not flake


def test_default_deadline_constant():
    """The documented default is 10 seconds."""
    assert netscan.DEFAULT_LOOKUP_DEADLINE_SECONDS == 10


def test_lookup_timeout_is_a_netscan_error():
    """The API's existing NetscanError branch must answer 422 for it."""
    assert issubclass(netscan.LookupTimeout, netscan.NetscanError)


def test_slow_name_raises_lookup_timeout(slow_resolver):
    """One stuck lookup: build_plan gives up after the deadline and names the host."""
    start = time.monotonic()
    with pytest.raises(netscan.LookupTimeout) as exc:
        netscan.build_plan("stuck.example.test", "22", resolver=slow_resolver,
                           lookup_deadline=0.3)
    assert time.monotonic() - start < SLOW_BOUND
    assert "stuck.example.test" in str(exc.value)
    assert isinstance(exc.value, netscan.NetscanError)


def test_many_slow_names_share_one_deadline(slow_resolver):
    """20 stuck names cost about one deadline, not twenty."""
    names = [f"slow{i}.example.test" for i in range(20)]
    start = time.monotonic()
    with pytest.raises(netscan.LookupTimeout) as exc:
        netscan.build_plan(" ".join(names), "22", resolver=slow_resolver, lookup_deadline=0.5)
    assert time.monotonic() - start < SLOW_BOUND
    assert any(n in str(exc.value) for n in names)


def test_only_unresolved_names_are_reported(release):
    """Names that resolved in time are not blamed; the stuck one is."""
    def resolve(name):
        if name == "slow.example.test":
            release.wait(30)
        return ["10.0.0.5"]

    with pytest.raises(netscan.LookupTimeout) as exc:
        netscan.build_plan("fast1.example.test slow.example.test fast2.example.test", "22",
                           resolver=resolve, lookup_deadline=0.4)
    msg = str(exc.value)
    assert "slow.example.test" in msg
    assert "fast1.example.test" not in msg
    assert "fast2.example.test" not in msg


def test_fast_resolver_builds_plan_as_before():
    """With quick lookups: each name once, first-seen order, IPs/CIDRs skip the resolver."""
    calls = []

    def resolve(name):
        calls.append(name)
        return {"b.example.test": ["10.0.0.20"], "a.example.test": ["10.0.0.10"]}[name]

    plan = netscan.build_plan("b.example.test 10.0.0.1 a.example.test b.example.test 10.0.1.0/30",
                              "22", resolver=resolve, lookup_deadline=5)
    assert sorted(calls) == ["a.example.test", "b.example.test"]
    assert plan.hosts == ["10.0.0.20", "10.0.0.1", "10.0.0.10", "10.0.1.1", "10.0.1.2"]


def test_ip_targets_never_call_the_resolver():
    """No hostnames means no resolver call at all."""
    def resolve(name):
        raise AssertionError("resolver must not be called")

    plan = netscan.build_plan("10.0.0.1 10.0.0.0/30", "22", resolver=resolve, lookup_deadline=5)
    assert plan.hosts[0] == "10.0.0.1"


def test_resolver_oserror_is_invalid_target_not_timeout():
    """A failing lookup is a normal 'Cannot resolve host' error, not a timeout."""
    def resolve(name):
        raise OSError("no such host")

    with pytest.raises(netscan.InvalidTarget) as exc:
        netscan.build_plan("nope.example.test", "22", resolver=resolve, lookup_deadline=5)
    assert not isinstance(exc.value, netscan.LookupTimeout)
    assert "Cannot resolve host" in str(exc.value)


def test_default_deadline_argument_works():
    """lookup_deadline=None uses the default and a fast resolver is fine."""
    plan = netscan.build_plan("ok.example.test", "22", resolver=lambda n: ["10.0.0.3"],
                              lookup_deadline=None)
    assert plan.hosts == ["10.0.0.3"]


# ------------------------------------------------------------------------- API

def test_api_deadline_refuses_with_422_and_starts_no_job(logged_in_client, job_manager,
                                                        slow_resolver, blocking, monkeypatch):
    """A stuck lookup gives 422 naming the host, and no job is created."""
    monkeypatch.setenv(DEADLINE, "0.3")
    job_manager.set_resolver(slow_resolver)
    start = time.monotonic()
    r = logged_in_client.post("/api/netscan", json={"targets": "stuck.example.test",
                                                    "ports": "22"})
    assert time.monotonic() - start < SLOW_BOUND
    assert r.status_code == 422
    assert "stuck.example.test" in r.json()["detail"]
    listed = logged_in_client.get("/api/netscan")
    assert listed.status_code == 200
    assert listed.json()["data"] == []


@pytest.mark.parametrize("bad", ["x", "0", "-1", ""])
def test_api_invalid_deadline_uses_default(logged_in_client, job_manager, fast_connect,
                                           monkeypatch, bad):
    """A bad deadline value means the default: a fast lookup still gets 202, never a 500."""
    monkeypatch.setenv(DEADLINE, bad)
    job_manager.set_resolver(lambda name: ["10.0.0.4"])
    r = logged_in_client.post("/api/netscan", json={"targets": "ok.example.test",
                                                    "ports": "22"})
    assert r.status_code == 202, r.text
