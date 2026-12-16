"""M1 item 2: UDP sockets are listed; connected UDP and non-LISTEN TCP are not."""
import psutil

from modules import scanner


def _keys(entries):
    return {(e["protocol"], e["ip"], e["port"]) for e in entries}


def test_scan_includes_unconnected_udp_and_listening_tcp_only(
    fake_net_connections, process_registry, conn_factory
):
    fake_net_connections([
        conn_factory("TCP", "0.0.0.0", 80, pid=1),                                  # listed
        conn_factory("TCP", "127.0.0.1", 5000, pid=2, status=psutil.CONN_ESTABLISHED,
                     raddr=("203.0.113.5", 443)),                                    # not listed
        conn_factory("TCP", "127.0.0.1", 5001, pid=2, status=psutil.CONN_TIME_WAIT),  # not listed
        conn_factory("UDP", "0.0.0.0", 5353, pid=3),                                 # listed
        conn_factory("UDP", "::", 546, pid=3),                                       # listed
        conn_factory("UDP", "127.0.0.1", 40000, pid=4,
                     raddr=("198.51.100.9", 53)),                                    # connected: not listed
        conn_factory("UDP", None, 0, pid=5),                                         # no local address
    ])
    entries = scanner.scan_listening_ports()
    assert _keys(entries) == {
        ("TCP", "0.0.0.0", 80),
        ("UDP", "0.0.0.0", 5353),
        ("UDP", "::", 546),
    }


def test_udp_entry_fields(fake_net_connections, process_registry, conn_factory):
    fake_net_connections([conn_factory("UDP", "0.0.0.0", 5353, pid=3)])
    entries = scanner.scan_listening_ports()
    assert len(entries) == 1
    e = entries[0]
    assert e["protocol"] == "UDP"
    assert e["port"] == 5353
    assert e["ip"] == "0.0.0.0"
    assert e["pid"] == 3
    assert "process_name" in e


def test_api_scan_lists_udp(logged_in_client, fake_net_connections, process_registry,
                            conn_factory, sleep_calls):
    fake_net_connections([
        conn_factory("TCP", "0.0.0.0", 80, pid=1),
        conn_factory("UDP", "0.0.0.0", 5353, pid=3),
        conn_factory("UDP", "127.0.0.1", 40000, pid=4, raddr=("198.51.100.9", 53)),
    ])
    r = logged_in_client.get("/api/scan")
    assert r.status_code == 200
    assert _keys(r.json()["data"]) == {("TCP", "0.0.0.0", 80), ("UDP", "0.0.0.0", 5353)}
