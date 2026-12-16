import asyncio
import errno

import pytest

from modules import netscan
from modules.netscan import build_plan, guess_service, probe, run_scan

from .conftest import FakeReader, FakeWriter, make_open_connect


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- probe on loopback

def test_probe_open(listener):
    _, port = listener()
    r = run(probe("127.0.0.1", port, timeout_ms=2000))
    assert r["state"] == "open"
    assert r["host"] == "127.0.0.1" and r["port"] == port
    assert isinstance(r["latency_ms"], (int, float))
    assert r["banner"] is None


def test_probe_closed(closed_port):
    r = run(probe("127.0.0.1", closed_port, timeout_ms=5000))
    assert r["state"] == "closed"
    assert isinstance(r["latency_ms"], (int, float))
    assert r["banner"] is None


def test_probe_banner_and_service(listener):
    _, port = listener(send=b"SSH-2.0-test\r\n")
    r = run(probe("127.0.0.1", port, timeout_ms=2000, banner=True))
    assert r["state"] == "open"
    assert r["banner"] == "SSH-2.0-test"
    assert r["service"] == "SSH"


def test_probe_banner_off_by_default(listener):
    _, port = listener(send=b"SSH-2.0-test\r\n")
    r = run(probe("127.0.0.1", port, timeout_ms=2000, banner=False))
    assert r["state"] == "open"
    assert r["banner"] is None


def test_probe_banner_none_when_silent(listener):
    _, port = listener()
    r = run(probe("127.0.0.1", port, timeout_ms=300, banner=True))
    assert r["state"] == "open"
    assert r["banner"] is None


# ---------------------------------------------------------------- probe through connect

def test_probe_filtered_on_timeout():
    async def slow(host, port):
        await asyncio.sleep(10)

    r = run(probe("10.0.0.1", 80, timeout_ms=50, connect=slow))
    assert r["state"] == "filtered"
    assert r["latency_ms"] is None


def test_probe_refused_through_connect():
    r = run(probe("10.0.0.1", 80, timeout_ms=500, connect=make_open_connect(set())))
    assert r["state"] == "closed"
    assert isinstance(r["latency_ms"], (int, float))


def test_probe_other_oserror_is_error():
    async def boom(host, port):
        raise OSError(errno.ENETUNREACH, "unreachable")

    r = run(probe("10.0.0.1", 80, timeout_ms=500, connect=boom))
    assert r["state"] == "error"
    assert r["latency_ms"] is None


def test_probe_emfile_is_error():
    async def boom(host, port):
        raise OSError(errno.EMFILE, "Too many open files")

    r = run(probe("10.0.0.1", 80, timeout_ms=500, connect=boom))
    assert r["state"] == "error"
    assert r["latency_ms"] is None


def test_probe_closes_writer_without_banner():
    w = FakeWriter()

    async def connect(host, port):
        return FakeReader(b""), w

    r = run(probe("10.0.0.1", 80, timeout_ms=500, connect=connect))
    assert r["state"] == "open"
    assert w.closed is True


def test_probe_closes_writer_with_banner():
    w = FakeWriter()

    async def connect(host, port):
        return FakeReader(b"HTTP/1.1 200 OK\r\n"), w

    r = run(probe("10.0.0.1", 80, timeout_ms=500, banner=True, connect=connect))
    assert r["banner"] == "HTTP/1.1 200 OK"
    assert r["service"] == "HTTP"
    assert w.closed is True


def test_probe_banner_printable_ascii_only():
    async def connect(host, port):
        return FakeReader(b"\x00\x01Hello\xff\x80 world\r\n\x07"), FakeWriter()

    r = run(probe("10.0.0.1", 9999, timeout_ms=500, banner=True, connect=connect))
    assert r["banner"] == "Hello world"


def test_probe_banner_unprintable_only_is_none():
    async def connect(host, port):
        return FakeReader(b"\x00\x01\x02\xff"), FakeWriter()

    r = run(probe("10.0.0.1", 9999, timeout_ms=500, banner=True, connect=connect))
    assert r["state"] == "open"
    assert r["banner"] is None


def test_probe_banner_limited_to_banner_bytes():
    async def connect(host, port):
        return FakeReader(b"A" * 5000), FakeWriter()

    r = run(probe("10.0.0.1", 9999, timeout_ms=500, banner=True, connect=connect))
    assert 0 < len(r["banner"]) <= netscan.BANNER_BYTES


def test_probe_banner_read_that_hangs_does_not_hang_probe():
    class Hang:
        async def read(self, n=-1):
            await asyncio.sleep(10)

    async def connect(host, port):
        return Hang(), FakeWriter()

    r = run(asyncio.wait_for(
        probe("10.0.0.1", 9999, timeout_ms=100, banner=True, connect=connect), 3))
    assert r["state"] == "open"
    assert r["banner"] is None


# ---------------------------------------------------------------- guess_service

@pytest.mark.parametrize("port,banner,expected", [
    (2222, "SSH-2.0-OpenSSH_9", "SSH"),
    (8080, "HTTP/1.1 400 Bad Request", "HTTP"),
    (2121, "220 ProFTPD FTP Server ready", "FTP"),
    (2525, "220 mail.example.com ESMTP SMTP ready", "SMTP"),
])
def test_guess_service_banner_hints(port, banner, expected):
    assert guess_service(port, banner) == expected


def test_guess_service_banner_beats_port():
    assert guess_service(80, "SSH-2.0-x") == "SSH"


def test_guess_service_port_fallback():
    assert guess_service(22, None) == "SSH"
    assert guess_service(22, "") == "SSH"


def test_guess_service_unknown():
    assert guess_service(54321, None) is None
    assert guess_service(54321, "zzz") is None


# ---------------------------------------------------------------- run_scan

def test_run_scan_results_and_on_result():
    plan = build_plan("10.0.0.1 10.0.0.2", "21,22,23")
    seen = []
    results = run(run_scan(plan, concurrency=10, timeout_ms=500,
                           connect=make_open_connect({22}), on_result=seen.append))
    assert len(results) == plan.total == 6
    assert len(seen) == 6
    by = {(r["host"], r["port"]): r["state"] for r in results}
    assert set(by) == {(h, p) for h in plan.hosts for p in plan.ports}
    assert {k: v for k, v in by.items() if v == "open"} == {
        ("10.0.0.1", 22): "open", ("10.0.0.2", 22): "open"}
    assert all(v == "closed" for k, v in by.items() if k[1] != 22)
    assert sorted((r["host"], r["port"]) for r in seen) == sorted(by)


def test_run_scan_respects_concurrency():
    plan = build_plan("10.0.0.0/28", "1-10")
    state = {"now": 0, "max": 0}

    async def connect(host, port):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        try:
            await asyncio.sleep(0.01)
            return FakeReader(), FakeWriter()
        finally:
            state["now"] -= 1

    results = run(run_scan(plan, concurrency=7, timeout_ms=1000, connect=connect))
    assert len(results) == plan.total
    assert state["max"] <= 7
    assert state["max"] > 1


def test_run_scan_concurrency_one_is_serial():
    plan = build_plan("10.0.0.1", "1-5")
    state = {"now": 0, "max": 0}

    async def connect(host, port):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        await asyncio.sleep(0.005)
        state["now"] -= 1
        return FakeReader(), FakeWriter()

    run(run_scan(plan, concurrency=1, timeout_ms=1000, connect=connect))
    assert state["max"] == 1


def test_run_scan_global_limit_shared():
    plan = build_plan("10.0.0.0/29", "1-10")
    state = {"now": 0, "max": 0}

    async def connect(host, port):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        await asyncio.sleep(0.01)
        state["now"] -= 1
        return FakeReader(), FakeWriter()

    async def main():
        return await run_scan(plan, concurrency=50, timeout_ms=1000, connect=connect,
                              global_limit=asyncio.Semaphore(3))

    results = run(main())
    assert len(results) == plan.total
    assert state["max"] <= 3


def test_run_scan_emfile_does_not_stop_others():
    plan = build_plan("10.0.0.1", "1-9")

    async def connect(host, port):
        if port == 5:
            raise OSError(errno.EMFILE, "Too many open files")
        return FakeReader(), FakeWriter()

    results = run(run_scan(plan, concurrency=3, timeout_ms=500, connect=connect))
    assert len(results) == 9
    states = {r["port"]: r["state"] for r in results}
    assert states[5] == "error"
    assert all(s == "open" for p, s in states.items() if p != 5)


def test_run_scan_filtered_mixed():
    plan = build_plan("10.0.0.1", "1-4")

    async def connect(host, port):
        if port % 2 == 0:
            await asyncio.sleep(10)
        return FakeReader(), FakeWriter()

    results = run(run_scan(plan, concurrency=4, timeout_ms=50, connect=connect))
    states = {r["port"]: r["state"] for r in results}
    assert states == {1: "open", 2: "filtered", 3: "open", 4: "filtered"}


def test_run_scan_banner_flag():
    plan = build_plan("10.0.0.1", "22")

    async def connect(host, port):
        return FakeReader(b"SSH-2.0-x\r\n"), FakeWriter()

    on = run(run_scan(plan, concurrency=1, timeout_ms=500, banner=True, connect=connect))
    off = run(run_scan(plan, concurrency=1, timeout_ms=500, banner=False, connect=connect))
    assert on[0]["banner"] == "SSH-2.0-x" and on[0]["service"] == "SSH"
    assert off[0]["banner"] is None


def test_run_scan_on_loopback(listener, closed_port):
    _, open_port = listener()
    plan = build_plan("127.0.0.1", f"{open_port},{closed_port}")
    results = run(run_scan(plan, concurrency=5, timeout_ms=5000))
    states = {r["port"]: r["state"] for r in results}
    assert states[open_port] == "open"
    assert states[closed_port] == "closed"


def test_run_scan_cancel_is_prompt():
    plan = build_plan("10.0.0.0/28", "1-20")

    async def connect(host, port):
        await asyncio.Event().wait()

    async def main():
        task = asyncio.ensure_future(
            run_scan(plan, concurrency=5, timeout_ms=5000, connect=connect))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)

    run(main())
