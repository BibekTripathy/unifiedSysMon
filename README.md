# Unified System Monitor & Port Scanner

Monitor CPU, memory, disk, network, processes, Docker containers and listening ports —
on the machine in front of you, or on any server you have deployed it to, from the same
window.

It ships three ways, all from one codebase:

| How you run it | What it is | Login |
| --- | --- | --- |
| **Desktop app** (Linux, Windows) | A native window that starts its own backend on loopback | None — you are already at the machine |
| **Docker container** | The web UI and API on a server, reachable at `http://127.0.0.1:8000` on the server by default; other machines need an opt-in (see [Reaching it from other machines](#reaching-it-from-other-machines)) | Username + password (JWT) |
| **Headless binary** | A single file that serves the same web UI, for a box without Docker | Username + password (JWT) |

The desktop app can also **add servers by address** and switch between them from the
header, so one window covers your laptop and your boxes.

## 🚀 Features

- **System metrics** — real-time CPU (total and per core), RAM, disk and network I/O.
- **Process explorer** — every process with per-process CPU and memory, sortable by
  PID, name, user, CPU or memory, and killable from the UI.
- **Docker management** — list running and stopped containers, start/stop/restart/remove
  them, and tail their logs.
- **Port scanner** — listening TCP/UDP ports mapped to the owning process, user,
  executable and a best-guess service name.
- **Network scan** — a concurrent TCP connect scan of hosts and subnets, from the UI or
  the CLI (see below).
- **Multi-machine** — a target switcher in the header. Your own machine is always there;
  add servers with their IP and they are remembered, each with its own login.
- **Modern UI** — responsive, light/dark, React + Vite + Tailwind.
- **Secure backend** — FastAPI with bcrypt password hashing and JWT sessions. The signing
  key is generated per install, never hardcoded.

## 🔎 Network scan

> **Experimental:** the network scanner is for experimental purposes only. Please use it only on your own networks.

Find open TCP ports on other machines. It is a connect scan: for every host and port it
tries to open a connection, so it needs no special privileges.

- **Targets**: IPs, CIDRs (`192.168.1.0/24`) or hostnames, separated by commas or spaces.
- **Ports**: a preset such as `top100` (the default), a list or ranges: `22,80,8000-8100`.
- **Banner grab**: optionally read the first bytes of an open port to name the service.
- **Background jobs**: a scan runs on the server and you watch its progress; you can
  cancel it. Each user sees and cancels only their own jobs.
- **Where**: the **Network scan** page in the web UI and desktop app, or the CLI.

```bash
cd backend
python portScanner.py netscan 192.168.1.0/24 --ports 22,80,443,8000-8100
python portScanner.py netscan 10.0.0.5 --banner --concurrency 100 --timeout-ms 1500 --all
```

CLI options: `--ports` (default `top100`), `--concurrency` (default 200),
`--timeout-ms` (default 800), `--banner`, `--all` (also show closed and filtered
probes) and `--no-color`.

**Limits**

- At most 256 usable hosts per scan (a /24 is 254) and 65,536 probes (hosts x ports).
- At most 256 target entries (hostnames, addresses or CIDRs), `targets` up to 4096
  characters and `ports` up to 1024 characters (422 beyond that).
- Concurrency 1-500, timeout 50-5000 ms.
- Running scans are limited to 2 per user and 8 per server (the last 20 kept); jobs are per user.
  The limits are set with `UNIFIEDSYSMON_NETSCAN_MAX_JOBS_PER_USER` and `UNIFIEDSYSMON_NETSCAN_MAX_JOBS`.
- Private, loopback, carrier-grade NAT and IPv6 unique-local addresses are scanned by
  default. Public addresses only when the server runs with
  `UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC=1`.
- Link-local addresses (including the cloud metadata address 169.254.169.254),
  multicast, unspecified and broadcast addresses are never scanned, even with that flag.
- A hostname is resolved once and every address it returns is checked and scanned. All
  lookups of one request share a 10 second deadline (`UNIFIEDSYSMON_NETSCAN_LOOKUP_DEADLINE`);
  if it passes, the request is refused with 422 and no scan starts.
- On Windows a refused connection is retried for about 2 seconds, so short timeouts can
  show closed ports as "filtered".

**API** (all need a login; a job id belonging to someone else answers 404):

| Request | Does |
| --- | --- |
| `POST /api/netscan` | start a scan (`targets`, `ports`, `concurrency`, `timeout_ms`, `banner`); 202, 403 for a refused address, 422 for bad input or too large, 429 when you already run your limit of scans or the server runs its limit |
| `GET /api/netscan` | list your scans |
| `GET /api/netscan/{id}` | progress and open ports; `?include=all` adds every probe |
| `DELETE /api/netscan/{id}` | cancel a running scan |

**Speed.** Measured in a 4-CPU cloud container (details in
[`docs/benchmark.md`](docs/benchmark.md); the simulated rows use a fake 20 ms delay and
no network):

| Mode | Concurrency 1 | 50 | 200 | 500 |
| --- | ---: | ---: | ---: | ---: |
| Loopback, probes/s | 10,925 | 13,625 | 9,611 | 9,766 |
| Simulated 20 ms, probes/s | 49 | 2,298 | 8,605 | 16,930 |

Concurrency barely matters on loopback, where connecting is instant, and matters a lot
when each probe waits. Reproduce with `python scripts/bench_netscan.py`.

## 💻 Desktop app

Grab the installer for your platform from the
[latest release](https://github.com/BibekTripathy/unifiedSysMon/releases):

- **Linux** — `.deb`, `.rpm` or `.AppImage`
- **Windows** — `.msi` or the `.exe` installer

### Arch Linux

Arch has no `.deb`, so the repository ships a PKGBUILD that unpacks the released
one. From a clone:

```bash
paru -U ./packaging/aur/PKGBUILD      # or: cd packaging/aur && makepkg -si
```

It pulls the `.deb` for the current `pkgver` from the GitHub release and needs
only `webkit2gtk-4.1`, `gtk3` and `libsoup3` — no Rust, Node or Python
toolchain. Uninstall with `paru -R unifiedsysmon-bin`.

The app is a [Tauri](https://tauri.app) shell that starts the Python backend as a
bundled sidecar on a random loopback port, with a token generated at launch. Nothing
listens on your network, and there is no login screen for your own machine. Closing
the window stops the backend.

Your database, generated signing key and logs live in:

- Linux: `~/.local/share/unifiedSysMon/`
- Windows: `%APPDATA%\unifiedSysMon\`

> Some readings need privileges. Process names and executables for ports owned by
> other users show as `access_denied` unless the app is run with elevated rights, and
> Docker management needs your user to be able to reach the Docker socket.

## 🐳 Deploy on a server

Use the `docker-compose.yml` from this repository:

```bash
docker compose up -d
```

By default it is reachable only from that machine: open `http://127.0.0.1:8000` there
(use `127.0.0.1`, not `localhost`, which can resolve to the IPv6 address `::1` where
only IPv4 `127.0.0.1` is published). To use it from other devices, or from the desktop
app on another machine (**Servers → Add a server**), make the one-line change in
[Reaching it from other machines](#reaching-it-from-other-machines). To change the port,
set `UNIFIEDSYSMON_PORT` in `environment:` and the `ports:` mapping to match, keeping the
`127.0.0.1:` prefix (for example `"127.0.0.1:9000:9000"`). Creating the first account
needs a one-time **setup code**: the server prints it in its logs when it starts with no
accounts (`docker logs system-monitor`), and the login screen asks for it. Alternatively
set `UNIFIEDSYSMON_ADMIN_USERNAME` and `UNIFIEDSYSMON_ADMIN_PASSWORD` (at least 8
characters) and the admin is created at startup. Both are ignored once any account exists.

A setup code set in `UNIFIEDSYSMON_SETUP_CODE` must have at least 8 letters or digits
(spaces and dashes don't count); otherwise a random one is used and printed. If you ever run
several worker processes, set `UNIFIEDSYSMON_SETUP_CODE` so all of them accept the same code.

Wrong setup codes count toward the same per-address lockout as wrong passwords (10 tries,
5 minutes). Behind a reverse proxy or NAT where all clients share one address, someone
else's bad guesses can lock you out briefly. Restarting the server, or setting the admin with
`UNIFIEDSYSMON_ADMIN_USERNAME` and `UNIFIEDSYSMON_ADMIN_PASSWORD`, avoids it.

Ten failed logins from one address lock that address out for five minutes (an IPv6
/64 network counts as one address). The
address is the one on the socket: `X-Forwarded-For` is deliberately not trusted, so
behind a reverse proxy every client counts as the proxy and the lockout applies to
everyone at once. Rate-limit at the proxy instead if that matters to you.
Logins are counted while their password is being checked, so more than ten at the same
moment from one address can get a "try again" answer even when the passwords are right.

> Treat the port as admin-only: it can kill processes and control containers. Put it
> behind a VPN or a reverse proxy with TLS rather than exposing it to the internet.
> Over plain HTTP to another computer, the login page warns that the password can be read.

#### Docker: default vs privileged

| | Default `docker-compose.yml` | `docker-compose.privileged.yml` |
|---|---|---|
| Runs as | normal user (uid 10001), all capabilities dropped | root |
| Sees | the container itself only | the host's processes, listening ports and network counters |
| Kill other users' processes | no | yes |
| Docker tab | no | yes |
| Risk | low | effective root on the host |

Start the default with `docker compose up -d`. Start the privileged setup, only on
trusted machines, with:

```bash
docker compose down
docker compose -f docker-compose.privileged.yml up -d
```

#### Reaching it from other machines

Both files listen on this machine only by default. To reach the app from other devices,
make one change and restart:

- `docker-compose.yml`: change `- "127.0.0.1:8000:8000"` to `- "8000:8000"`.
- `docker-compose.privileged.yml`: change `UNIFIEDSYSMON_HOST: "127.0.0.1"` to `"0.0.0.0"`.

> Only do this behind the app's login, and ideally behind a reverse proxy with TLS or a
> tunnel/VPN. The app can kill processes (and with the privileged file, control the host),
> so never expose it directly to the internet.

The default setup includes a one-shot `fix-data-permissions` service that gives the data
volume to the app user, so volumes created by older (root) versions, or used by the
privileged file, keep working. With plain `docker run`, fix an old volume once:

```bash
docker run --rm --user 0:0 -v <volume>:/data <image> chown -R 10001:10001 /data
```

#### Why the privileged file needs these

This applies to `docker-compose.privileged.yml`. The monitor reads the kernel's view of
whatever it runs inside, so the container has to share the host's views to report on the host:

- **`network_mode: host`**: sockets and interface counters come from the network
  namespace of the reading process. Without it you would see the container's own ports
  and traffic, not the host's. This is also why `ports:` is gone in that file.
- **`pid: host`**: the host's process table, instead of the container's two processes.
- **`privileged: true`**: reading other users' process details (executable, open sockets)
  and killing their processes needs capabilities such as `SYS_PTRACE` and `KILL` that
  Docker drops by default. `privileged` is kept rather than a narrower `cap_add` because
  the exact set has not been verified across hosts (security profiles such as AppArmor
  can also interfere).
- **Docker socket**: lets the UI list and control containers. Mounting it `:ro` does not
  limit what the API can do, and access to it is root-equivalent on the host.

Together these give the container effectively root on the host. Only run it on machines
where that is acceptable.

**Limitations.** Host networking works on Linux hosts. On Docker Desktop (macOS and
Windows) the container runs in a VM, so you see the VM, not your real machine. In both
modes, disk usage is read from inside the container, so it shows the container's
filesystems (the data volume and the overlay root, which reflects the host disk holding
Docker's data), not every disk or mount on the host.

**Manual check.** With the privileged file, run `ss -tulpn` on the host. Its listening
ports should match the port list in the UI. With the default file, the UI shows the
container's ports, not the host's.

### Headless binary

For a server without Docker, download `unifiedSysMon-linux` (or `unifiedSysMon-windows.exe`)
from the release and run it:

```bash
./unifiedSysMon-linux                 # http://0.0.0.0:8000
./unifiedSysMon-linux --port 9000     # a different port
./unifiedSysMon-linux --open          # and open a browser at it
./unifiedSysMon-linux --help          # all flags
```

### Configuration

Both the container and the binary read:

| Variable | Default | Meaning |
| --- | --- | --- |
| `UNIFIEDSYSMON_SECRET_KEY` | generated into the data dir | JWT signing key; use at least 32 random bytes (`openssl rand -hex 32`), a shorter one is logged as an error |
| `UNIFIEDSYSMON_DATA_DIR` | per-user app data dir | database, key and logs |
| `UNIFIEDSYSMON_HOST` | `0.0.0.0` | interface to bind; the privileged compose file sets `127.0.0.1` |
| `UNIFIEDSYSMON_PORT` | `8000` | port to bind |
| `UNIFIEDSYSMON_SETUP_CODE` | generated at each start | code needed to create the first account; printed in the server log |
| `UNIFIEDSYSMON_ADMIN_USERNAME` / `UNIFIEDSYSMON_ADMIN_PASSWORD` | unset | create this admin at startup when there are no accounts (password at least 8 characters and at most 72 bytes) |
| `UNIFIEDSYSMON_DOCS` | off | set to `1` to turn on the API documentation pages (`/docs`, `/redoc`, `/openapi.json`) in the desktop app, Docker image and headless binary, where they are off |
| `UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC` | unset | set to `1` to let the network scan probe public addresses |
| `UNIFIEDSYSMON_NETSCAN_MAX_JOBS_PER_USER` | `2` | most network scans one user can have running (whole number, at least 1) |
| `UNIFIEDSYSMON_NETSCAN_MAX_JOBS` | `8` | most network scans running on the server at once (whole number, at least 1) |
| `UNIFIEDSYSMON_NETSCAN_LOOKUP_DEADLINE` | `10` | seconds all hostname lookups of one scan request may take before it is refused with 422 (above 0, at most 300; anything else uses 10) |

The app was called portScanner before 2.2.0. The old `PORTSCANNER_*` names are still
read, and an existing `portScanner` data folder is moved to the new location on first
start, so accounts and the signing key carry over.

## 🛠️ Development

```bash
# Backend  (http://localhost:8000)
cd backend && pip install -r requirements.txt && uvicorn main:app --reload --no-proxy-headers

# Frontend (http://localhost:5173, talks to :8000)
cd frontend && npm install && npm run dev

# Desktop app, against the Vite dev server with hot reload
cd desktop && npm install
npm run sidecar     # freeze the backend into src-tauri/binaries/ (needs pyinstaller)
npm run dev

# Desktop installers for the current platform
cd desktop && npm run sidecar && npm run build
```

Linux needs Tauri's prerequisites for the desktop build (`webkit2gtk-4.1`, `gtk3`,
`librsvg`, `patchelf`); see [tauri.app/start/prerequisites](https://tauri.app/start/prerequisites/).

### How it fits together

```
frontend/            React UI. One build serves all three shells.
  services/
    connections.js   the target list (this machine + saved servers) and active target
    transport.js     HTTP, through Rust in the desktop app, fetch in the browser
    api.js           endpoints, always aimed at the active target
backend/
  server.py          entrypoint for the binary and the sidecar (CLI flags)
  main.py            FastAPI app, also importable as `main:app`
  settings.py        data dir, signing key, desktop-vs-server rules
desktop/
  src-tauri/         the Tauri shell: spawns the sidecar, proxies HTTP
  scripts/           PyInstaller sidecar build
```

In the desktop app the UI's HTTP requests are made from Rust, not the webview. A
webview is a secure context, so it would refuse plain-HTTP calls to a server on your
LAN as mixed content — which is exactly what monitoring a remote machine needs.

## 🧪 Development and tests

Python 3.11 for the backend, Node for the frontend:

```bash
python3.11 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
cd frontend && npm ci && cd ..
```

Run every suite with:

```bash
scripts/run_tests.sh
PYTHON=.venv/bin/python scripts/run_tests.sh     # use another interpreter for the backend
scripts/run_tests.sh backend frontend-lint       # or only some suites
```

It runs each suite even if an earlier one fails, prints a PASS/FAIL table with the
time per suite, and exits non-zero if anything failed. The script needs bash: on Windows run it from Git Bash
or WSL, or run the commands in the table directly.

| Suite | Runs |
| --- | --- |
| `backend` | `cd backend && python -m pytest` |
| `frontend-tests` | `cd frontend && npm test` |
| `frontend-lint` | `cd frontend && npm run lint` |
| `frontend-build` | `cd frontend && npm run build` |

CI (`.github/workflows/ci.yml`) runs the same checks on every pull request, with the
backend suite on Ubuntu and Windows. Docker publishing and releases wait for CI to pass.

The rules for changing code and tests are in [`CLAUDE.md`](CLAUDE.md), including the
rule that committed tests are frozen. Failing tests are logged in
[`docs/test-failures.md`](docs/test-failures.md).

## 🗺️ Roadmap

- Historical metrics rather than only live readings
- Alerting when a watched port or container changes state
- A mobile client reusing the same API
