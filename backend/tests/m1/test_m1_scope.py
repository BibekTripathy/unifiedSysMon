"""M1 item 1: address scope (loopback / all_interfaces / address) and `exposed`."""
import pytest

from modules import scanner

CASES = [
    ("127.0.0.1", "loopback", False),
    ("127.8.9.10", "loopback", False),
    ("::1", "loopback", False),
    ("::ffff:127.0.0.1", "loopback", False),
    ("::ffff:127.9.9.9", "loopback", False),
    ("0.0.0.0", "all_interfaces", True),
    ("::", "all_interfaces", True),
    ("::ffff:0.0.0.0", "all_interfaces", True),
    ("192.168.1.20", "address", True),
    ("10.0.0.5", "address", True),
    ("203.0.113.7", "address", True),
    ("2001:db8::1", "address", True),
    ("::ffff:192.168.1.20", "address", True),
    ("fe80::1", "address", True),
    ("fe80::1%eth0", "address", True),
    ("not-an-ip", "address", True),
    ("", "address", True),
]


@pytest.mark.parametrize("ip,scope,exposed", CASES)
def test_classify_address(ip, scope, exposed):
    assert scanner.classify_address(ip) == (scope, exposed)


def test_scan_listening_ports_entries_have_scope_and_exposed(
    fake_net_connections, process_registry, conn_factory
):
    fake_net_connections([
        conn_factory("TCP", "127.0.0.1", 8001, pid=11),
        conn_factory("TCP", "0.0.0.0", 8002, pid=12),
        conn_factory("TCP", "::", 8003, pid=13),
        conn_factory("TCP", "192.168.1.20", 8004, pid=14),
        conn_factory("TCP", "::1", 8005, pid=15),
    ])
    by_port = {e["port"]: e for e in scanner.scan_listening_ports()}
    assert set(by_port) == {8001, 8002, 8003, 8004, 8005}
    assert (by_port[8001]["scope"], by_port[8001]["exposed"]) == ("loopback", False)
    assert (by_port[8002]["scope"], by_port[8002]["exposed"]) == ("all_interfaces", True)
    assert (by_port[8003]["scope"], by_port[8003]["exposed"]) == ("all_interfaces", True)
    assert (by_port[8004]["scope"], by_port[8004]["exposed"]) == ("address", True)
    assert (by_port[8005]["scope"], by_port[8005]["exposed"]) == ("loopback", False)
    for entry in by_port.values():
        for field in ("protocol", "port", "ip", "pid", "process_name"):
            assert field in entry


def test_api_scan_entries_have_scope_and_exposed(
    logged_in_client, fake_net_connections, process_registry, conn_factory, sleep_calls
):
    fake_net_connections([
        conn_factory("TCP", "127.0.0.1", 8001, pid=11),
        conn_factory("TCP", "0.0.0.0", 8002, pid=12),
        conn_factory("TCP", "10.1.2.3", 8004, pid=14),
    ])
    r = logged_in_client.get("/api/scan")
    assert r.status_code == 200
    by_port = {e["port"]: e for e in r.json()["data"]}
    assert (by_port[8001]["scope"], by_port[8001]["exposed"]) == ("loopback", False)
    assert (by_port[8002]["scope"], by_port[8002]["exposed"]) == ("all_interfaces", True)
    assert (by_port[8004]["scope"], by_port[8004]["exposed"]) == ("address", True)
    for entry in by_port.values():
        for field in ("protocol", "port", "ip", "pid", "process_name"):
            assert field in entry
