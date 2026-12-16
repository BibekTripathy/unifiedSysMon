import pytest

from modules.netscan import is_allowed_address

PRIVATE = [
    "127.0.0.1", "127.255.255.254", "10.0.0.1", "10.255.255.255", "172.16.0.1",
    "172.31.255.255", "192.168.0.1", "192.168.255.254", "100.64.0.1", "100.127.255.254",
    "::1", "fc00::1", "fd12:3456::1", "fdff::1",
]

PUBLIC = [
    "8.8.8.8", "1.1.1.1", "172.15.255.255", "172.32.0.1", "100.63.255.255",
    "100.128.0.1", "11.0.0.1", "192.169.0.1", "203.0.113.5",
    "2001:4860:4860::8888", "2606:4700::1", "fe00::1", "fb00::1",
]

ALWAYS_REFUSED = [
    "169.254.169.254", "169.254.0.1", "169.254.255.254", "fe80::1", "febf::1",
    "0.0.0.0", "0.1.2.3", "0.255.255.255", "::",
    "224.0.0.1", "239.255.255.255", "ff02::1", "ff00::1",
    "255.255.255.255",
    "::ffff:169.254.169.254", "::ffff:0.0.0.0", "::ffff:224.0.0.1",
    "64:ff9b::a9fe:a9fe",   # NAT64 of 169.254.169.254
    "2002:a9fe:a9fe::1",    # 6to4 of 169.254.169.254
]


@pytest.mark.parametrize("ip", PRIVATE)
@pytest.mark.parametrize("flag", [False, True])
def test_private_allowed(ip, flag):
    assert is_allowed_address(ip, flag) is True


@pytest.mark.parametrize("ip", PUBLIC)
def test_public_needs_flag(ip):
    assert is_allowed_address(ip, False) is False
    assert is_allowed_address(ip, True) is True


@pytest.mark.parametrize("ip", ALWAYS_REFUSED)
@pytest.mark.parametrize("flag", [False, True])
def test_always_refused(ip, flag):
    assert is_allowed_address(ip, flag) is False


@pytest.mark.parametrize("ip,flag,expected", [
    ("::ffff:192.168.1.5", False, True),
    ("::ffff:127.0.0.1", False, True),
    ("::ffff:8.8.8.8", False, False),
    ("::ffff:8.8.8.8", True, True),
    ("64:ff9b::c0a8:105", False, True),     # 192.168.1.5
    ("64:ff9b::808:808", False, False),     # 8.8.8.8
    ("64:ff9b::808:808", True, True),
    ("2002:c0a8:0105::1", False, True),     # 192.168.1.5
    ("2002:0808:0808::1", False, False),    # 8.8.8.8
    ("2002:0808:0808::1", True, True),
])
def test_embedded_ipv4(ip, flag, expected):
    assert is_allowed_address(ip, flag) is expected


@pytest.mark.parametrize("ip", ["2001:0:4136:e378:8000:63bf:3fff:fdd2", "2001:0:c0a8:105::1"])
def test_teredo_is_public(ip):
    assert is_allowed_address(ip, False) is False
    assert is_allowed_address(ip, True) is True
