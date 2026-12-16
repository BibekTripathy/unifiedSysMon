import pytest

from modules import netscan
from modules.netscan import InvalidPorts, NetscanError, parse_ports


def test_error_hierarchy():
    assert issubclass(NetscanError, ValueError)
    for cls in (netscan.InvalidTarget, netscan.InvalidPorts, netscan.ScanTooLarge,
                netscan.TargetNotAllowed):
        assert issubclass(cls, NetscanError)


def test_limit_constants():
    assert netscan.MAX_HOSTS == 256
    assert netscan.MAX_PROBES == 65_536
    assert (netscan.MIN_CONCURRENCY, netscan.MAX_CONCURRENCY, netscan.DEFAULT_CONCURRENCY) == (1, 500, 200)
    assert (netscan.MIN_TIMEOUT_MS, netscan.MAX_TIMEOUT_MS, netscan.DEFAULT_TIMEOUT_MS) == (50, 5000, 800)
    assert netscan.GLOBAL_CONNECTION_LIMIT == 512
    assert netscan.BANNER_BYTES == 256


def test_list_and_range():
    assert parse_ports("22,80,443,8000-8003") == [22, 80, 443, 8000, 8001, 8002, 8003]


def test_spaces_allowed():
    assert parse_ports(" 22 , 80 ,  8000 - 8002 ") == [22, 80, 8000, 8001, 8002]


def test_dedupe_and_sort():
    assert parse_ports("443,22,80,22,80-82,81") == [22, 80, 81, 82, 443]


def test_single_and_bounds():
    assert parse_ports("1") == [1]
    assert parse_ports("65535") == [65535]
    assert parse_ports("65534-65535") == [65534, 65535]
    assert parse_ports("5-5") == [5]


def test_top100_preset():
    ports = parse_ports("top100")
    assert len(ports) == 100
    assert len(set(ports)) == 100
    assert ports == sorted(ports)
    assert all(1 <= p <= 65535 for p in ports)


def test_load_presets_has_top100():
    presets = netscan.load_presets()
    assert isinstance(presets, dict)
    assert len(presets["top100"]) == 100
    assert len(set(presets["top100"])) == 100


@pytest.mark.parametrize("spec", [
    "", "   ", ",", "22,", ",22", "22,,80", "abc", "22-", "-22", "90-80", "0", "65536",
    "0-10", "1-65536", "22;80", "22.5", "-1", "1e3", "unknownpreset", "top101", "22-80-90",
    "22 80x",
])
def test_invalid_ports(spec):
    with pytest.raises(InvalidPorts):
        parse_ports(spec)


def test_invalid_ports_is_value_error():
    with pytest.raises(ValueError):
        parse_ports("nope")
