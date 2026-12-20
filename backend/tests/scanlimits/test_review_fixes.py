"""
Review fixes for the scan limits: the lookup deadline setting is bounded, and cheap
target checks (IP literals, CIDR size, address policy) run before any DNS lookup.
"""
import time

import pytest

from modules import netscan

DEADLINE = "UNIFIEDSYSMON_NETSCAN_LOOKUP_DEADLINE"
QUICK = 1.0  # "immediately": no lookup was waited for (lookup_deadline is 5 s in these tests)


def test_max_lookup_deadline_constant():
    """The deadline setting is capped at 300 seconds."""
    assert netscan.MAX_LOOKUP_DEADLINE_SECONDS == 300


@pytest.mark.parametrize("bad", ["inf", "1e18", "1e999", "nan", "301"])
def test_api_out_of_range_deadline_uses_default(logged_in_client, job_manager, fast_connect,
                                                monkeypatch, bad):
    """inf, huge, nan and above-cap values mean the default: 202, never a 500."""
    monkeypatch.setenv(DEADLINE, bad)
    job_manager.set_resolver(lambda name: ["10.0.0.4"])
    r = logged_in_client.post("/api/netscan", json={"targets": "ok.example.test",
                                                    "ports": "22"})
    assert r.status_code == 202, r.text


def test_api_infinite_deadline_still_times_out_at_default(logged_in_client, job_manager,
                                                          slow_resolver, blocking, monkeypatch):
    """The one slow test: with 'inf' the default 10 s applies, so a stuck lookup gives 422."""
    monkeypatch.setenv(DEADLINE, "inf")
    job_manager.set_resolver(slow_resolver)
    start = time.monotonic()
    r = logged_in_client.post("/api/netscan", json={"targets": "stuck.example.test",
                                                    "ports": "22"})
    assert time.monotonic() - start < 15
    assert r.status_code == 422, r.text
    assert "stuck.example.test" in r.json()["detail"]


def _never_called(calls):
    def resolve(name):
        calls.append(name)
        raise AssertionError("resolver must not be called")
    return resolve


@pytest.mark.parametrize("targets, error", [
    ("169.254.169.254 slow.example", netscan.TargetNotAllowed),
    ("8.8.8.8 slow.example", netscan.TargetNotAllowed),
    ("10.0.0.0/8 slow.example", netscan.ScanTooLarge),
    ("slow.example 169.254.169.254", netscan.TargetNotAllowed),
    ("slow.example 8.8.8.8", netscan.TargetNotAllowed),
    ("slow.example 10.0.0.0/8", netscan.ScanTooLarge),
])
def test_bad_literal_fails_before_any_lookup(targets, error):
    """A forbidden IP or too-large CIDR is refused at once, wherever it sits in the list."""
    calls = []
    start = time.monotonic()
    with pytest.raises(error):
        netscan.build_plan(targets, "22", resolver=_never_called(calls), lookup_deadline=5)
    assert time.monotonic() - start < QUICK
    assert calls == []


def test_valid_mix_keeps_first_seen_order():
    """Hostnames and literals still come out in the order they were written."""
    table = {"a.local": ["10.0.0.5"], "b.local": ["10.0.0.7"]}
    plan = netscan.build_plan("a.local 10.0.0.1 b.local", "22", resolver=lambda n: table[n],
                              lookup_deadline=5)
    assert plan.hosts == ["10.0.0.5", "10.0.0.1", "10.0.0.7"]
