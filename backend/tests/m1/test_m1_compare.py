"""M1 item 4: comparison keyed by (protocol, ip, port); plain-text change lines."""
import re

from modules import comparator, monitor


def entry(proto, ip, port, name="sshd"):
    return {"protocol": proto, "ip": ip, "port": port, "process_name": name}


def test_same_port_different_ip_is_not_the_same_entry():
    baseline = [entry("TCP", "0.0.0.0", 22)]
    current = [entry("TCP", "127.0.0.1", 22)]
    added, removed, changed = comparator.compare_scans(baseline, current)
    assert [(e["ip"], e["port"]) for e in added] == [("127.0.0.1", 22)]
    assert [(e["ip"], e["port"]) for e in removed] == [("0.0.0.0", 22)]
    assert changed == []
    # None means "no entries"
    assert comparator.compare_scans(None, [entry("TCP", "0.0.0.0", 22)])[0][0]["ip"] == "0.0.0.0"
    assert comparator.compare_scans([entry("TCP", "0.0.0.0", 22)], None)[1][0]["ip"] == "0.0.0.0"


def test_both_addresses_open_on_the_same_port_are_tracked_independently():
    baseline = [entry("TCP", "0.0.0.0", 22), entry("TCP", "127.0.0.1", 22)]
    current = [entry("TCP", "0.0.0.0", 22)]
    added, removed, changed = comparator.compare_scans(baseline, current)
    assert added == []
    assert [(e["ip"], e["port"]) for e in removed] == [("127.0.0.1", 22)]
    assert changed == []


def test_protocol_is_part_of_the_key():
    added, removed, changed = comparator.compare_scans(
        [entry("TCP", "0.0.0.0", 53)],
        [entry("TCP", "0.0.0.0", 53), entry("UDP", "0.0.0.0", 53), entry("TCP", "127.0.0.1", 53)],
    )
    assert sorted((e["protocol"], e["ip"], e["port"]) for e in added) == [
        ("TCP", "127.0.0.1", 53), ("UDP", "0.0.0.0", 53)]
    assert removed == [] and changed == []


def test_changed_item_shape():
    added, removed, changed = comparator.compare_scans(
        [entry("TCP", "127.0.0.1", 8080, "old")], [entry("TCP", "127.0.0.1", 8080, "new")]
    )
    assert added == [] and removed == []
    assert len(changed) == 1
    c = changed[0]
    assert c["protocol"] == "TCP"
    assert c["ip"] == "127.0.0.1"
    assert c["port"] == 8080
    assert c["old_process"] == "old"
    assert c["new_process"] == "new"


MARKUP = re.compile(r"\[/?(green|red|yellow|blue|dim|bold|cyan|magenta)[^\]]*\]")
TIMESTAMP = re.compile(r"\d{2}:\d{2}:\d{2}")


def test_describe_changes_lines():
    added = [entry("TCP", "127.0.0.1", 22, "sshd"), entry("TCP", "::", 22, "sshd")]
    removed = [entry("UDP", "0.0.0.0", 5353, "avahi")]
    changed = [{"protocol": "TCP", "ip": "10.0.0.5", "port": 8080,
                "old_process": "old", "new_process": "new"}]
    lines = monitor.describe_changes(added, removed, changed)
    assert len(lines) == 4
    assert all(isinstance(line, str) for line in lines)
    for line in lines:
        assert not MARKUP.search(line), line
        assert not TIMESTAMP.search(line), line
    joined = "\n".join(lines)
    assert any("127.0.0.1:22/TCP" in line and "sshd" in line for line in lines)
    assert any("[::]:22/TCP" in line for line in lines)
    assert any("0.0.0.0:5353/UDP" in line and "avahi" in line for line in lines)
    assert any("10.0.0.5:8080/TCP" in line and "old" in line and "new" in line for line in lines)
    assert "[green]" not in joined


def test_describe_changes_empty():
    assert monitor.describe_changes([], [], []) == []
