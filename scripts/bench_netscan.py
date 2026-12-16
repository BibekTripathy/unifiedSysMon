#!/usr/bin/env python3
"""Compare scan speed at concurrency 1, 50, 200 and 500.

Run from the repository root:

    python scripts/bench_netscan.py                       # loopback + simulated latency
    python scripts/bench_netscan.py --target 192.168.1.10 # your own host instead of loopback

Two modes:
  loopback   real TCP connects to 127.0.0.1 (a few listeners opened here are the open ports)
  simulated  NO network: a fake connect() sleeps for --latency-ms, then "opens" or refuses
             the port. It shows what concurrency buys on a real network, where each probe waits.
"""
import argparse
import asyncio
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

import settings  # noqa: E402
from modules import netscan  # noqa: E402

LEVELS = (1, 50, 200, 500)


class _FakeReader:
    async def read(self, n=-1):
        return b""


class _FakeWriter:
    def close(self):
        pass

    async def wait_closed(self):
        pass


def make_simulated_connect(latency_s, open_every=20):
    """A connect() that waits, then opens every `open_every`-th port and refuses the rest."""
    async def connect(host, port):
        await asyncio.sleep(latency_s)
        if port % open_every == 0:
            return _FakeReader(), _FakeWriter()
        raise ConnectionRefusedError()
    return connect


def open_listeners(count):
    """Open `count` loopback listeners on free ports so some probes find an open port."""
    socks = []
    for _ in range(count):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(128)
        socks.append(s)
    return socks


def time_scan(plan, concurrency, timeout_ms, connect, reps):
    """Best (shortest) time of `reps` runs, plus how many probes were open."""
    best, opened = None, 0
    for _ in range(reps):
        start = time.perf_counter()
        results = asyncio.run(netscan.run_scan(
            plan, concurrency=concurrency, timeout_ms=timeout_ms, connect=connect))
        elapsed = time.perf_counter() - start
        opened = sum(1 for r in results if r["state"] == "open")
        if best is None or elapsed < best:
            best = elapsed
    return best, opened


def print_table(rows):
    header = ("mode", "concurrency", "probes", "open", "seconds", "probes/s", "speedup")
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    for r in [header] + rows:
        print("  ".join(str(c).rjust(w) if i else str(c).ljust(w)
                        for i, (c, w) in enumerate(zip(r, widths))))


def run_mode(label, make_plan, connect, args):
    """One table block. `make_plan(concurrency)` lets simulated c=1 use fewer probes."""
    rows, base_rate = [], None
    for c in LEVELS:
        plan = make_plan(c)
        secs, opened = time_scan(plan, c, args.timeout_ms, connect, args.reps)
        rate = plan.total / secs
        if base_rate is None:
            base_rate = rate
        rows.append((label, c, plan.total, opened, f"{secs:.3f}", f"{rate:,.0f}",
                     f"{rate / base_rate:.1f}x"))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--target", default="127.0.0.1", help="address to scan in loopback mode")
    p.add_argument("--ports", default="1-2000", help="port range for the real scan")
    p.add_argument("--reps", type=int, default=3, help="repetitions per row; the best is kept")
    p.add_argument("--timeout-ms", type=int, default=800)
    p.add_argument("--latency-ms", type=float, default=20, help="simulated round trip")
    p.add_argument("--sim-ports", default="1-2000", help="ports for simulated concurrency 50+")
    p.add_argument("--sim-c1-probes", type=int, default=100,
                   help="probes for simulated concurrency 1 (kept small: it is slow)")
    p.add_argument("--no-real", action="store_true", help="skip the real network scan")
    p.add_argument("--no-simulated", action="store_true", help="skip the simulated scan")
    args = p.parse_args()

    allow_public = settings.env("NETSCAN_ALLOW_PUBLIC") == "1"
    rows = []

    if not args.no_real:
        real_plan = netscan.build_plan(args.target, args.ports, allow_public=allow_public)
        listeners = open_listeners(5) if args.target == "127.0.0.1" else []
        try:
            if listeners:
                # Make the listener ports part of the scan so the open path is exercised.
                extra = ",".join(str(s.getsockname()[1]) for s in listeners)
                real_plan = netscan.build_plan(args.target, f"{args.ports},{extra}",
                                               allow_public=allow_public)
            print(f"real scan of {args.target}, {real_plan.total} probes, timeout {args.timeout_ms} ms")
            label = "loopback" if args.target == "127.0.0.1" else "real"
            rows += run_mode(label, lambda c: real_plan, None, args)
        finally:
            for s in listeners:
                s.close()

    if not args.no_simulated:
        sim_plan = netscan.build_plan("127.0.0.1", args.sim_ports)
        small = netscan.build_plan("127.0.0.1", f"1-{args.sim_c1_probes}")
        print(f"SIMULATED latency {args.latency_ms:g} ms per probe (no network is used)")
        connect = make_simulated_connect(args.latency_ms / 1000)
        rows += run_mode("simulated", lambda c: small if c == 1 else sim_plan, connect, args)

    print()
    print_table(rows)
    print("\nspeedup = probes/s relative to concurrency 1 of the same mode.")


if __name__ == "__main__":
    main()
