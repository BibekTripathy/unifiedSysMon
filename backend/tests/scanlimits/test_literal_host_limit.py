"""
The host limit applies to IP literals and CIDR ranges before any hostname lookup:
a request whose literal addresses alone exceed the limit fails at once with
ScanTooLarge, without calling the resolver or waiting for it.

Uses only the public `netscan.build_plan` and `netscan.ScanTooLarge`. Resolvers are fakes.
"""
import time

import pytest

from modules import netscan

# A rejected request must not wait for the (blocked) resolver, which would take the
# whole lookup deadline.
FAST_BOUND = 1.0


def _never_called(calls):
    def resolve(name):
        calls.append(name)
        return ["10.9.9.9"]
    return resolve


def test_literals_over_limit_fail_before_lookup_with_slow_name_last(slow_resolver):
    """Two /24s are 508 hosts: ScanTooLarge at once, even with a stuck hostname."""
    start = time.monotonic()
    with pytest.raises(netscan.ScanTooLarge):
        netscan.build_plan("10.0.0.0/24 10.0.1.0/24 slow.example.test", "22",
                           resolver=slow_resolver, lookup_deadline=5)
    assert time.monotonic() - start < FAST_BOUND


def test_literals_over_limit_fail_before_lookup_with_slow_name_first(slow_resolver):
    """The hostname coming first in the list makes no difference."""
    start = time.monotonic()
    with pytest.raises(netscan.ScanTooLarge):
        netscan.build_plan("slow.example.test 10.0.0.0/24 10.0.1.0/24", "22",
                           resolver=slow_resolver, lookup_deadline=5)
    assert time.monotonic() - start < FAST_BOUND


def test_resolver_not_called_when_literals_exceed_limit():
    calls = []
    with pytest.raises(netscan.ScanTooLarge):
        netscan.build_plan("a.example.test 10.0.0.0/24 10.0.1.0/24", "22",
                           resolver=_never_called(calls), lookup_deadline=5)
    assert calls == []


def test_exactly_256_literal_hosts_are_allowed():
    """254 + 2 = 256 distinct hosts, no hostname: still a valid plan."""
    calls = []
    plan = netscan.build_plan("10.0.0.0/24 10.0.1.1 10.0.1.2", "22",
                              resolver=_never_called(calls), lookup_deadline=5)
    assert len(plan.hosts) == 256
    assert calls == []


def test_duplicate_literals_are_not_counted_twice():
    """The same /24 twice plus an address inside it is still 254 hosts."""
    plan = netscan.build_plan("10.0.0.0/24 10.0.0.0/24 10.0.0.5", "22",
                              resolver=_never_called([]), lookup_deadline=5)
    assert len(plan.hosts) == 254
