import pytest

from modules import netscan
from modules.netscan import (InvalidTarget, ScanTooLarge, TargetNotAllowed, build_plan)


def fake_resolver(mapping, calls=None):
    def resolve(name):
        if calls is not None:
            calls.append(name)
        if name not in mapping:
            raise OSError("no such host")
        return list(mapping[name])
    return resolve


def test_single_ip():
    plan = build_plan("192.168.1.5", "22,80")
    assert plan.hosts == ["192.168.1.5"]
    assert plan.ports == [22, 80]
    assert plan.total == 2


def test_cidr_24_is_254_hosts():
    plan = build_plan("192.168.1.0/24", "22")
    assert len(plan.hosts) == 254
    assert plan.hosts[0] == "192.168.1.1"
    assert plan.hosts[-1] == "192.168.1.254"
    assert plan.total == 254


def test_cidr_30_is_two_hosts():
    plan = build_plan("10.0.0.0/30", "22")
    assert plan.hosts == ["10.0.0.1", "10.0.0.2"]


def test_cidr_not_strict():
    plan = build_plan("10.0.0.5/30", "22")
    assert plan.hosts == ["10.0.0.5", "10.0.0.6"]


def test_ipv6_cidr():
    plan = build_plan("fd00::/126", "22")
    assert plan.hosts == ["fd00::1", "fd00::2", "fd00::3"]
    assert all(":" in h for h in plan.hosts)


def test_mixed_separators():
    plan = build_plan("10.0.0.1, 10.0.0.2  10.0.1.0/30,\t10.0.0.9\n10.0.0.10", "80")
    assert plan.hosts == ["10.0.0.1", "10.0.0.2", "10.0.1.1", "10.0.1.2", "10.0.0.9", "10.0.0.10"]


def test_dedupe_keeps_first_order():
    plan = build_plan("10.0.0.3 10.0.0.1 10.0.0.3 10.0.0.0/30 10.0.0.1", "80")
    assert plan.hosts == ["10.0.0.3", "10.0.0.1", "10.0.0.2"]


def test_total_is_hosts_times_ports():
    plan = build_plan("10.0.0.0/29", "1-10")
    assert plan.total == len(plan.hosts) * 10 == 60


def test_max_hosts_boundary():
    assert len(build_plan("10.0.0.0/24", "22").hosts) == 254  # below the limit
    with pytest.raises(ScanTooLarge):
        build_plan("10.0.0.0/23", "22")  # 510 hosts


def test_max_hosts_exactly_256_ok_257_fails():
    ok = ",".join(f"10.0.{i // 250}.{i % 250 + 1}" for i in range(256))
    assert len(build_plan(ok, "22").hosts) == 256
    bad = ok + ",10.9.9.9"
    with pytest.raises(ScanTooLarge):
        build_plan(bad, "22")


def test_max_probes():
    # 254 hosts x 300 ports = 76200 > 65536
    with pytest.raises(ScanTooLarge):
        build_plan("10.0.0.0/24", "1-300")
    # 254 x 258 = 65532 <= 65536
    assert build_plan("10.0.0.0/24", "1-258").total == 254 * 258


def test_huge_network_fails_fast():
    import time
    t = time.monotonic()
    with pytest.raises(ScanTooLarge):
        build_plan("10.0.0.0/8", "22")
    with pytest.raises(ScanTooLarge):
        build_plan("fd00::/64", "22")
    assert time.monotonic() - t < 1.0


@pytest.mark.parametrize("targets", ["", "   ", ",", "10.0.0.1/33", "10.0.0.256", "not a host!",
                                     "bad_host_name", "10.0.0.1/abc", "-bad.example", "a..b"])
def test_invalid_targets(targets):
    with pytest.raises(InvalidTarget):
        build_plan(targets, "22", resolver=fake_resolver({}))


def test_invalid_ports_propagate():
    with pytest.raises(netscan.InvalidPorts):
        build_plan("10.0.0.1", "90-80")


def test_public_ip_refused_by_default():
    with pytest.raises(TargetNotAllowed):
        build_plan("8.8.8.8", "22")


def test_public_ip_allowed_with_flag():
    assert build_plan("8.8.8.8", "22", allow_public=True).hosts == ["8.8.8.8"]


def test_link_local_refused_even_with_flag():
    with pytest.raises(TargetNotAllowed):
        build_plan("169.254.169.254", "80", allow_public=True)
    with pytest.raises(TargetNotAllowed):
        build_plan("fe80::1", "80", allow_public=True)


def test_one_bad_address_refuses_whole_plan():
    with pytest.raises(TargetNotAllowed):
        build_plan("10.0.0.1 8.8.8.8", "22")


def test_hostname_resolving_public_refused():
    r = fake_resolver({"example.test": ["93.184.216.34"]})
    with pytest.raises(TargetNotAllowed):
        build_plan("example.test", "22", resolver=r)


def test_hostname_resolving_public_allowed_with_flag():
    r = fake_resolver({"example.test": ["93.184.216.34"]})
    plan = build_plan("example.test", "22", resolver=r, allow_public=True)
    assert plan.hosts == ["93.184.216.34"]


def test_hostname_with_two_private_addresses_probes_both():
    r = fake_resolver({"nas.local": ["192.168.1.10", "192.168.1.11"]})
    plan = build_plan("nas.local", "22,80", resolver=r)
    assert plan.hosts == ["192.168.1.10", "192.168.1.11"]
    assert plan.total == 4


def test_hostname_mixed_private_and_public_refused():
    r = fake_resolver({"mixed.test": ["192.168.1.10", "93.184.216.34"]})
    with pytest.raises(TargetNotAllowed):
        build_plan("mixed.test", "22", resolver=r)


def test_hostname_resolving_link_local_refused():
    r = fake_resolver({"meta.test": ["169.254.169.254"]})
    with pytest.raises(TargetNotAllowed):
        build_plan("meta.test", "80", resolver=r, allow_public=True)


def test_resolve_once_per_hostname():
    calls = []
    r = fake_resolver({"a.local": ["10.0.0.5", "10.0.0.6"], "b.local": ["10.0.0.7"]}, calls)
    plan = build_plan("a.local b.local a.local", "22,80,443", resolver=r)
    assert sorted(calls) == ["a.local", "b.local"]
    assert plan.hosts == ["10.0.0.5", "10.0.0.6", "10.0.0.7"]
    assert all(h[0].isdigit() for h in plan.hosts)  # addresses only, never the hostname


def test_resolver_changing_answer_is_not_asked_twice():
    answers = iter([["10.0.0.5"], ["8.8.8.8"], ["8.8.4.4"]])
    calls = []

    def resolver(name):
        calls.append(name)
        return next(answers)

    plan = build_plan("rebind.local", "22", resolver=resolver)
    assert calls == ["rebind.local"]
    assert plan.hosts == ["10.0.0.5"]


def test_unresolvable_hostname_is_invalid_target():
    with pytest.raises(InvalidTarget):
        build_plan("nope.invalid", "22", resolver=fake_resolver({}))


def test_resolver_returning_nothing_is_invalid_target():
    with pytest.raises(InvalidTarget):
        build_plan("empty.local", "22", resolver=lambda n: [])


def test_ip_literals_do_not_call_resolver():
    calls = []
    build_plan("10.0.0.1 10.0.0.0/30", "22", resolver=fake_resolver({}, calls))
    assert calls == []
