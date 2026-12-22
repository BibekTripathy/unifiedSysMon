"""
S26: a name that is not valid UTF-8 must not break the API.

The operating system may give any bytes; Python keeps the bad ones as lone surrogates
(b"bad\\xff" -> "bad\\udcff"). The API answers with "?" in their place.
"""
import socket
from types import SimpleNamespace

import psutil
import pytest

from conftest import FakeProcess

BAD = "bad\udcff\udcfe-\ud800é日本😀"
FIXED = "bad??-?é日本😀"
# Ordinary text, including something that only looks like an escape, must stay as it is.
NORMAL = "é日本😀 ? \\udcff"


def get(client, path):
    r = client.get(path)
    assert r.status_code == 200
    r.content.decode("utf-8")  # strict: raises if the body is not valid UTF-8
    body = r.json()
    assert body["status"] == "success"
    return body


# /api/processes

def process(pid, name, user):
    fake = FakeProcess(pid, name)
    fake.info["username"] = user
    return fake


@pytest.mark.parametrize("name, user, want_name, want_user", [
    (BAD, "tester", FIXED, "tester"),
    ("sshd", BAD, "sshd", FIXED),
    (NORMAL, NORMAL, NORMAL, NORMAL),
], ids=["name", "user", "ordinary-text"])
def test_processes(logged_in_client, fake_processes, name, user, want_name, want_user):
    fake_processes.clear()
    fake_processes[1234] = process(1234, name, user)

    body = get(logged_in_client, "/api/processes")

    assert body["data"] == [{
        "pid": 1234, "name": want_name, "username": want_user,
        "cpu_percent": 0.0, "memory_percent": 0.0, "status": "running",
    }]


# /api/scan

class Listener:
    def __init__(self, name="sshd", user="tester", exe="/usr/bin/x", cmdline=("x",)):
        self.pid = 4321
        self.values = {"name": name, "username": user, "exe": exe, "cmdline": list(cmdline)}

    def name(self):
        return self.values["name"]

    def username(self):
        return self.values["username"]

    def exe(self):
        return self.values["exe"]

    def cmdline(self):
        return self.values["cmdline"]

    def status(self):
        return "running"

    def create_time(self):
        return 1000.0

    def memory_info(self):
        return SimpleNamespace(rss=1024 * 1024)


def scan_with(client, monkeypatch, listener):
    connection = SimpleNamespace(
        laddr=("127.0.0.1", 50123), raddr=(), type=socket.SOCK_STREAM,
        status=psutil.CONN_LISTEN, pid=listener.pid)
    monkeypatch.setattr(psutil, "net_connections", lambda kind="inet": [connection])
    monkeypatch.setattr(psutil, "Process", lambda pid=None: listener)
    return get(client, "/api/scan")


@pytest.mark.parametrize("field, key", [
    ("name", "process_name"),
    ("user", "process_user"),
    ("exe", "exe_path"),
    ("cmdline", "cmdline"),
])
def test_scan(logged_in_client, monkeypatch, field, key):
    def listener(text):
        return Listener(**{field: ["prog", text] if field == "cmdline" else text})

    # What the answer must be: the same as if the name had held "?" all along.
    expected = scan_with(logged_in_client, monkeypatch, listener(FIXED))
    body = scan_with(logged_in_client, monkeypatch, listener(BAD))

    assert body == expected
    assert body["data"][0][key] == (["prog", FIXED] if field == "cmdline" else FIXED)


def test_scan_leaves_ordinary_text_alone(logged_in_client, monkeypatch):
    listener = Listener(name=NORMAL, user=NORMAL, exe=NORMAL, cmdline=[NORMAL])
    entry = scan_with(logged_in_client, monkeypatch, listener)["data"][0]
    assert entry["process_name"] == entry["process_user"] == entry["exe_path"] == NORMAL
    assert entry["cmdline"] == [NORMAL]
    assert entry["port"] == 50123 and entry["pid"] == 4321


# /api/metrics

@pytest.mark.parametrize("mountpoint, want", [
    ("/media/" + BAD, "/media/" + FIXED),
    ("/media/" + NORMAL, "/media/" + NORMAL),
], ids=["bad-mount-point", "ordinary-text"])
def test_metrics(logged_in_client, monkeypatch, mountpoint, want):
    partition = SimpleNamespace(device="/dev/sdz1", mountpoint=mountpoint)
    usage = SimpleNamespace(total=100, used=25, free=75, percent=25.0)
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: [partition])
    monkeypatch.setattr(psutil, "disk_usage", lambda path: usage)

    data = get(logged_in_client, "/api/metrics")["data"]

    assert data["disk"] == [{"device": "/dev/sdz1", "mountpoint": want,
                             "total": 100, "used": 25, "percent": 25.0}]
    assert {"cpu", "memory", "network", "uptime", "sampled_at"} <= set(data)
