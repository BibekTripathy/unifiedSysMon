# Network scan benchmark

`scripts/bench_netscan.py` compares the scanner at concurrency 1, 50, 200 and 500.

## How to run

From the repository root, with the backend dependencies installed:

```bash
python scripts/bench_netscan.py                        # loopback + simulated latency
python scripts/bench_netscan.py --target 192.168.1.10  # your own host instead of loopback
python scripts/bench_netscan.py --no-simulated --reps 5
python scripts/bench_netscan.py --latency-ms 50 --sim-c1-probes 60
```

Options: `--target`, `--ports` (default `1-2000`), `--reps` (best of N, default 3),
`--timeout-ms` (800), `--latency-ms` (20), `--sim-ports`, `--sim-c1-probes` (100),
`--no-real`, `--no-simulated`. `--target` goes through the same address policy as the
scanner (public addresses need `UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC=1`). Only scan
machines you are allowed to scan.

Two modes:

- **loopback**: real TCP connects to `127.0.0.1`. Five listeners opened by the script
  are the open ports; everything else is refused. They are closed afterwards.
- **simulated**: **no network is used.** The script injects a fake `connect()` that
  sleeps for `--latency-ms` and then "opens" every 20th port or refuses it. It stands in
  for a real LAN or WAN where each probe spends most of its time waiting. Concurrency 1
  uses only 100 probes because 2000 probes at 20 ms would take 40 s; the table shows
  the probe counts, and speedup compares probes per second, not total seconds.

## Machine

A cloud container, not dedicated hardware, so expect noise.

| | |
| --- | --- |
| CPU | Intel Xeon Processor @ 2.10 GHz, 4 CPUs |
| RAM | 16 GB (`MemTotal` 16,473,156 kB) |
| OS | Linux 6.18.44-fc-v2641 (container) |
| File descriptor limit | `ulimit -n` 20000 |
| Python | 3.11 (the project venv) |

## Measured results

One run of `python scripts/bench_netscan.py` on that machine (best of 3 repetitions per
row, timeout 800 ms, simulated latency 20 ms). These numbers were measured after
`run_scan` switched to a fixed pool of `concurrency` workers, so memory and task count
no longer grow with the number of probes.

| mode | concurrency | probes | open | seconds | probes/s | speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| loopback | 1 | 2005 | 5 | 0.184 | 10,925 | 1.0x |
| loopback | 50 | 2005 | 5 | 0.147 | 13,625 | 1.2x |
| loopback | 200 | 2005 | 5 | 0.209 | 9,611 | 0.9x |
| loopback | 500 | 2005 | 5 | 0.205 | 9,766 | 0.9x |
| simulated (20 ms) | 1 | 100 | 5 | 2.039 | 49 | 1.0x |
| simulated (20 ms) | 50 | 2000 | 100 | 0.870 | 2,298 | 46.9x |
| simulated (20 ms) | 200 | 2000 | 100 | 0.232 | 8,605 | 175.5x |
| simulated (20 ms) | 500 | 2000 | 100 | 0.118 | 16,930 | 345.2x |

Only this one run was done. No run against any address other than loopback was made.
The loopback rows differ by less than the run-to-run noise, so do not read 1.2x as a
real gain.

## Interpretation

- **Loopback gains almost nothing.** A connect to `127.0.0.1` finishes in microseconds
  inside the kernel, so the scan is limited by the CPU time of the Python event loop
  (about 10,000 probes per second here), not by waiting. Extra concurrency has nothing
  to overlap.
- **Latency is where concurrency pays.** With a 20 ms wait per probe, concurrency 1
  manages about 1 / 0.02 = 50 probes per second (measured 49). With N probes in flight
  the ceiling is about N / 0.02, until the event loop's own cost takes over. That is
  why 50 gives about 47x, 200 about 176x and 500 about 345x rather than 500x: at high
  concurrency the loop, not the wait, becomes the limit. The simulated numbers
  illustrate the effect; they are not a prediction for any real network.
- **Global connection limit.** Every running job shares one limit of 512 probes in
  flight (`GLOBAL_CONNECTION_LIMIT`), so two jobs at concurrency 500 do not open 1000
  sockets.
- **File descriptors.** Each in-flight probe holds one socket. A per-process limit
  below the concurrency (for example the common Linux default of 1024 shared with
  everything else) makes connects fail with "too many open files"; those probes are
  reported as `error`. Raise it with `ulimit -n` if you see that.
- **Windows.** Windows retries a refused connection for about 2 seconds, so a refused
  port costs much more than on Linux and short timeouts can report closed ports as
  `filtered`. Use a timeout of about 3000 ms or more if you need the distinction.
  These numbers were measured on Linux only; none were measured on Windows.

## Home network

One run of `python scripts/bench_netscan.py --target 100.95.21.34 --no-simulated`
on 2026-12-17, from Bibek's laptop to his home server (ArchLenovoServer), using its
Tailscale address. Best of 3 repetitions per row, ports `1-2000`, timeout 800 ms.

| | |
| --- | --- |
| Scanner | Lenovo LOQ laptop (ArchLOQ): AMD Ryzen 7 7435HS, 16 threads, 24 GB RAM |
| OS | Arch Linux, kernel 7.3.8-zen1-1-zen |
| Wi-Fi | Realtek RTL8852BE, 5 GHz (5180 MHz), 80 MHz, 866.7 Mbit/s link rate, signal -45 dBm |
| File descriptor limit | `ulimit -n` 524288 |
| Python | 3.14 venv (3.11 is not installed on this laptop) |
| Target | ArchLenovoServer, also on Wi-Fi, reached at its Tailscale address `100.95.21.34` |
| Path | Tailscale direct (not relayed), but through the server's public endpoint `103.67.188.185:41641`. The laptop was on `10.222.218.0/24`, so the probes did not take a local LAN path |
| Round trip | `ping` 65 / 74 / 87 ms (min / avg / max, 10 packets); `tailscale ping` 87 ms |

| mode | concurrency | probes | open | seconds | probes/s | speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| real | 1 | 2000 | 4 | 114.053 | 18 | 1.0x |
| real | 50 | 2000 | 4 | 2.757 | 726 | 41.4x |
| real | 200 | 2000 | 4 | 0.773 | 2,588 | 147.6x |
| real | 500 | 2000 | 4 | 0.327 | 6,121 | 349.0x |

- At concurrency 1, each probe takes about 57 ms (114 s / 2000 probes), which is close to the
  round trip. Every closed port costs one round trip to get its reset, so the scan is
  limited by waiting, as the simulated rows above predicted.
- The speedups (41x, 148x, 349x) follow the same shape as the simulated 20 ms run
  (47x, 176x, 345x): concurrency pays off on a real link with latency, and the gain
  flattens at high concurrency.
- Because this run crossed the internet through Tailscale, it is a slower link than a
  true same-LAN scan. On one Wi-Fi network, the round trip and the concurrency 1 time
  should both be much lower. Only this one run was made.
