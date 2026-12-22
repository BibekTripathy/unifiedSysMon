# Plan

Source of truth: the session prompt; rules in `CLAUDE.md`. Each milestone lists subtasks,
file ownership, acceptance criteria, and the exact interfaces the tests use. Implementers
provide these interfaces exactly.

## M0: foundations

### Subtasks and file ownership

| # | Piece | Agent | Owns |
|---|---|---|---|
| T | Baseline tests, harness, `npm test` runner | sonnet (test) | `backend/tests/**`, `backend/pytest.ini`, `backend/requirements-dev.txt`, `frontend/tests/run-all.mjs`, the `test` script in `frontend/package.json` |
| S | Test seams | sonnet | `backend/main.py`, `backend/settings.py`, `backend/modules/docker_service.py`, `backend/modules/process_service.py` |
| C | CI | sonnet | `.github/workflows/ci.yml` (new), `.github/workflows/docker-publish.yml`, `.github/workflows/release.yml` |
| L | One CLI | haiku | `backend/portScanner.py`, delete `backend/portScanner-simple.py` |
| R | Test runner script and README | haiku | `scripts/run_tests.sh` (new), `README.md` |
| P | Pin runtime dependencies (after T and S are merged) | haiku | `backend/requirements.txt` |

### Interfaces the tests use

**Environment, read when `main` is first imported**

- `UNIFIEDSYSMON_DATA_DIR`: data folder (exists today).
- `UNIFIEDSYSMON_LOCAL_TOKEN`: desktop token (exists today; `settings.LOCAL_TOKEN`).
- `UNIFIEDSYSMON_FRONTEND_DIST` (new): path to a built frontend. If set, it replaces the
  default (`../frontend/dist` from source, the bundled path when frozen). When the folder
  exists, `/assets` is mounted from `<dist>/assets` and the catch-all `serve_frontend`
  route is registered, exactly as today.

**Python**

- `main.app`: the FastAPI app.
- `database.get_db`: the session dependency, overridden with
  `main.app.dependency_overrides[database.get_db]`. (`main` imports this same object.)
- `models.Base`, `models.User`: used to create tables on the per-test engine.
- `main.reset_runtime_state() -> None` (new): clears failed logins, the process list
  priming flag, the cached Docker client, and restores the default Docker client factory.
- `main.count_users(db) -> int` (new): number of accounts. `/api/register` and
  `/api/info` use it for the first-account check.
- `modules.docker_service.docker_service.set_docker_client_factory(factory) -> None` (new):
  `factory` is a zero-argument callable returning a Docker client; `None` restores
  `docker.from_env`. `get_client()` calls the factory and then `client.ping()`; if either
  raises, Docker counts as unavailable (`get_client()` returns `None`). Setting a factory
  drops any cached client.
- `main.MAX_LOGIN_FAILURES` (10) and `main.LOGIN_LOCKOUT_SECONDS` (300): public constants.
  The lockout window is measured with `time.monotonic()`, so tests may patch that function.
- Fake processes and sockets: tests patch `psutil.Process`, `psutil.net_connections`,
  `psutil.process_iter`, never module internals.

**HTTP (status codes and named fields only, never message text)**

- `POST /api/register` (form `username`, `password`):
  - no accounts yet: 200, account created.
  - an account exists, no login: 401. With a valid `Authorization: Bearer <jwt>`: 200.
  - password shorter than 8 characters: 400. Username already taken: 400.
- `POST /api/login` (form): 200 with `access_token` and `token_type == "bearer"`; wrong
  password or unknown user: 401. After `MAX_LOGIN_FAILURES` failures from one client
  address within `LOGIN_LOCKOUT_SECONDS` of the first failure, further attempts from that
  address get 429, even with the right password; other addresses are unaffected. Once the
  window has passed, the address may log in again. A successful login clears the count.
- `GET /api/info` (no login): 200, `status == "success"`, `data` has `app`
  (`"unifiedSysMon"`), `version`, `mode`, `auth_required` (bool), `docker_available`
  (bool, follows the Docker client factory) and `registration_open` (true only with no
  accounts).
- Desktop token: with `UNIFIEDSYSMON_LOCAL_TOKEN` set, `Authorization: Bearer <token>` is
  accepted from `127.0.0.1` and `::1` and refused (401) from any other client address
  (`TestClient(app, client=(host, port))`). Protected endpoint used for this:
  `GET /api/docker/containers` with a fake Docker client that is available and has no
  containers (its `containers.list(**kwargs)` returns `[]`), giving 200.
- `serve_frontend`: with a dist folder containing `index.html` and `assets/`, a file inside
  dist is served; any path that resolves outside dist (`..`, `%2e%2e`, encoded slashes)
  returns the `index.html` shell, never the outside file; `GET /api/<unknown>` gives 404.

### Harness

- A session fixture sets `UNIFIEDSYSMON_DATA_DIR`, `UNIFIEDSYSMON_FRONTEND_DIST` and
  `UNIFIEDSYSMON_LOCAL_TOKEN` to temporary values **before** importing `main`.
- Per test: a fresh SQLite file in `tmp_path` with its own engine (dispose it at teardown,
  Windows keeps the file locked otherwise), installed through `dependency_overrides`;
  `reset_runtime_state()` before and after; a default Docker client factory that reports
  Docker unavailable, so no test reaches a real daemon. Fixtures: a logged-in client, a
  fake Docker client, fake processes.
- `frontend/tests/run-all.mjs` runs each `frontend/tests/*.test.mjs` in its own
  `node --import ./tests/register-loader.mjs <file>` process and exits non-zero if any fails
  or if none are found. `npm test` runs it.

### Acceptance criteria

1. The baseline tests above pass on the code after S, and fail on today's code only for
   missing seams.
2. `ci.yml` runs backend pytest on `ubuntu-latest` and `windows-latest` (Python 3.11) and
   frontend `npm ci`, `npm run lint`, `npm test`, `npm run build`; it triggers only on
   `pull_request` and `workflow_call`. `docker-publish.yml` and `release.yml` call it as
   their first job and `needs:` it, keeping their triggers. No `workflow_run`.
3. `backend/portScanner.py` is the one CLI, with `--no-color` giving the old
   `portScanner-simple.py` output; `portScanner-simple.py` is gone.
4. `scripts/run_tests.sh` runs every suite and prints a pass/fail summary, exiting non-zero
   on any failure. README has a "Development and tests" section.
5. `backend/requirements.txt` pins every runtime package to the latest version that passes
   M0 on Python 3.11.
6. CI is green on the pull request.

## M1: bug fixes

Status of the findings (reproduced read-only on `d6d24ad`, 2026-12-16): 1, 2, 3, 4, 6, 7, 10,
12, 13 reproduced by running the code (13 is 3N+1 calls, since `c.image` is read twice);
5, 8, 9, 11, 14 confirmed by reading the code. Items 5 and 9 are exempt from test-first.

### Subtasks and file ownership

| # | Piece | Agent | Owns |
|---|---|---|---|
| T | M1 tests | sonnet (test) | `backend/tests/m1/**` (new, with its own `conftest.py`), `frontend/tests/m1-*.test.mjs` (new) |
| A | Scanner, mapper, comparator, monitor, CLI (items 1, 2, 3, 4) | sonnet | `backend/modules/scanner.py`, `backend/modules/mapper.py`, `backend/modules/comparator.py`, `backend/modules/monitor.py`, `backend/portScanner.py` |
| B | API errors, bounds, kill guard, register race, login limiter, Docker list, `sampled_at` (items 6, 7, 8, 10, 11, 13, 14 backend) | sonnet | `backend/main.py`, `backend/modules/process_service.py`, `backend/modules/docker_service.py`, `backend/modules/login_limiter.py` (new) |
| K | Signing key file (item 12) | sonnet | `backend/settings.py` |
| F | Frontend (items 1, 6, 9, 14 frontend) | sonnet | `frontend/src/**` |
| D | Docker deployment (item 5) | sonnet | `docker-compose.yml`, `Dockerfile`, `README.md` |

The frontend runner only reads `frontend/tests/*.test.mjs`, so M1's frontend tests are new
files named `m1-*.test.mjs` in that folder rather than a subfolder.

### Interfaces the tests use

Fakes: psutil is faked by patching `psutil.net_connections`, `psutil.Process`,
`psutil.process_iter` (public functions). A fake connection has `fd, family, type, laddr,
raddr, status, pid`; `laddr` is `(ip, port)` as a namedtuple with fields `ip` and `port`
(indexable, like psutil's), `raddr` is `()` when there is no remote address. UDP sockets
have `type == socket.SOCK_DGRAM` and `status == psutil.CONN_NONE`. Docker is faked through
`docker_service.set_docker_client_factory`. Time-based behaviour uses `time.monotonic()`.

**1. Scope** — `modules.scanner.classify_address(ip: str) -> tuple[str, bool]` returns
`(scope, exposed)`:
- `"loopback"`, `False` for 127.0.0.0/8, `::1`, and IPv4-mapped loopback (`::ffff:127.x.x.x`).
- `"all_interfaces"`, `True` for `0.0.0.0`, `::` (and `::ffff:0.0.0.0`).
- `"address"`, `True` for any other address, including link-local with a zone
  (`fe80::1%eth0`) and strings that do not parse.
Every scan entry (from `scan_listening_ports()` and `/api/scan`) has `scope` (one of the
three) and `exposed` (bool). Existing fields (`protocol`, `port`, `ip`, `pid`,
`process_name`) keep their names.

**2. UDP** — `scan_listening_ports()` returns TCP sockets with `status == CONN_LISTEN`
and UDP sockets that have a local address and `raddr == ()`, with `protocol` `"TCP"` or
`"UDP"`. Connected UDP sockets (non-empty `raddr`) and TCP sockets in other states are left
out.

**3. No waiting, one lookup per PID** — during one `GET /api/scan` (scanner plus mapper):
`psutil.Process(pid)` is constructed at most once per distinct PID; `cpu_percent` is never
called with an `interval` above 0 (or not called at all); `time.sleep` is never called.
`cpu_percent` may be missing or `null` in scan entries; `memory_mb`, `process_name`,
`process_user`, `exe_path`, `cmdline`, `status` stay.

**4. Comparison** — `modules.comparator.compare_scans(baseline, current) -> (added,
removed, changed)` keys entries by `(protocol, ip, port)`. Each `changed` item has
`protocol`, `ip`, `port`, `old_process`, `new_process`.
`modules.monitor.describe_changes(added, removed, changed) -> list[str]`: one plain-text
line per event (no rich markup, no timestamp); every line contains `<ip>:<port>/<protocol>`
for its entry (IPv6 addresses in brackets: `[::]:22/TCP`).

**6. Errors** (status codes only; the response never contains the exception text):

| Endpoint | Condition | Status |
|---|---|---|
| any route | unexpected exception (e.g. a psutil call raising `RuntimeError`) | 500 |
| `GET /api/scan` | `psutil.AccessDenied` or `PermissionError` | 403 |
| `POST /api/processes/{pid}/kill` | no such process (`psutil.NoSuchProcess`) | 404 |
| | `psutil.AccessDenied` while terminating | 403 |
| | success (`psutil.Process(pid).terminate()` called once) | 200, `status == "success"` |
| `GET /api/docker/containers` | Docker unavailable (factory raises) | 503 |
| `POST /api/docker/containers/{id}/control` (JSON `{"action": ...}`) | action not one of `start`, `stop`, `restart`, `remove` | 422 |
| | Docker unavailable | 503 |
| | `containers.get` raises `docker.errors.NotFound` | 404 |
| | success (the matching container method called once) | 200 |
| `GET /api/docker/containers/{id}/logs` | Docker unavailable | 503 |
| | not found | 404 |
| | success | 200, `logs` is a string |

**7. Bounds** — `GET /api/processes?limit=` accepts 1–500 (default 50), else 422.
`GET /api/docker/containers/{id}/logs?tail=` accepts 1–5000 (default 100), else 422.

**8. Kill guard** — `POST /api/processes/{pid}/kill` returns 403 and never calls
`terminate` for PID 0, PID 1, `os.getpid()`, and every PID in
`psutil.Process(os.getpid()).parents()`. Tests fake `psutil.Process` for every PID
(including `os.getpid()`), so no real process is signalled.

**10. Registration race** — two concurrent `POST /api/register` on a fresh database, with
`main.count_users` patched to wait on a `threading.Barrier(2)` (short timeout,
`BrokenBarrierError` caught) before counting: exactly one account exists afterwards, and the
two statuses are 200 and 401.

**11. Login limiter** — `modules.login_limiter.LoginLimiter(max_entries=10_000,
max_failures=10, lockout_seconds=300, clock=time.monotonic)` with:
- `seconds_blocked(address) -> int`: seconds left, 0 when the address may try.
- `record_failure(address) -> None`, `record_success(address) -> None`.
- `len(limiter)`: number of stored entries, never more than `max_entries + 1` (the `+ 1`
  is the shared overflow entry).
Behaviour matches today's lockout (count from the first failure; blocked once
`max_failures` failures fall within `lockout_seconds` of the first; expired entries are
forgotten; success clears the address). When the table is full, a new address evicts an
expired entry first, then the oldest entry that is not locked out; if every entry is locked
out, the new address is counted in one shared overflow entry (so it can be locked out too).
A flood of new addresses never clears an existing lockout. All methods are safe to call
from many threads at once. `main.login_limiter` is the instance `/api/login` uses, and
`reset_runtime_state()` clears it.

**12. Signing key** — `settings.load_or_create_secret_key(data_dir) -> str` (`data_dir`
is a `pathlib.Path`; the file is `data_dir / "secret.key"`):
- existing non-empty file: its stripped content is returned, the file is not rewritten.
- no file: created with `os.open(..., O_CREAT | O_EXCL | O_WRONLY, 0o600)`, so on POSIX
  its mode is 0600 even with umask 0 and without any `chmod` call.
- the file exists but is empty: re-read until it has content, for up to 2 seconds.
- two threads calling at once on an empty folder both return the same key.
`UNIFIEDSYSMON_SECRET_KEY` still takes priority (unchanged).

**13. Docker list** — `docker_service.list_containers()` makes exactly one Docker API
call, `client.containers.list(all=True, sparse=True)`, and never reads `container.image`
or calls `reload`/`inspect`. From sparse data (`attrs` with `Id`, `Names` like `["/web"]`,
`Image`, `State` like `"running"`, `Status` like `"Up 2 hours"`; `container.name` is
`None`) each item is `{"id": Id[:12], "name": "web", "status": State, "image": Image,
"state": {"Running": State == "running", "Status": State}}` — `state` keeps the object shape
older frontends read (`state.Running`). `GET /api/docker/containers` returns these in `data`.

**14. Metrics time** — `GET /api/metrics` returns `data.sampled_at`, the server's
`time.time()` when the sample was taken (float seconds). Existing fields unchanged.

**Frontend pure functions** (ES modules, tested with node):
- `frontend/src/services/errorDetail.js`: `formatErrorDetail(detail, fallback) -> string`.
  A non-empty string is returned as is; a list of validation errors (`{loc, msg}`) becomes
  `"<field>: <msg>"` per item (field = last element of `loc`), joined with `"; "`; an object
  with `msg` gives `msg`; anything else (null, empty, unknown shape) gives `fallback`.
- `frontend/src/services/rates.js`: `networkRate(prev, curr) -> number` (bytes per second).
  Samples look like `{ network: { bytes_sent, bytes_recv }, sampled_at?, received_at? }`.
  Elapsed time is `curr.sampled_at - prev.sampled_at` (seconds) when both are numbers,
  otherwise `(curr.received_at - prev.received_at) / 1000` (milliseconds, stamped by the
  client — for servers before this change). If elapsed time is unknown or not positive, the
  rate is 0. Byte deltas below zero (counter reset) count as 0.
- `frontend/src/services/scope.js`: `describeScope(scope) -> { label, tone }` with tone
  `"safe"` for `loopback` and the old `localhost`, `"danger"` for `all_interfaces` and the
  old `external`, `"warning"` for `address`, `"neutral"` for anything else (label = the
  value given, or `"unknown"` when missing); and `scopeRank(scope) -> number` for sorting,
  most exposed first: `all_interfaces`/`external` < `address` < `loopback`/`localhost` <
  unknown.

### Acceptance criteria

1. Every M1 test (except items 5 and 9, exempt) fails on the M0 code for the reason its
   item states, and passes after the implementation; M0 tests still pass.
2. Item 1: the dashboard badge, colours and sorting use `describeScope`/`scopeRank`; the
   CLI and live monitor show the new scopes (all_interfaces in red).
3. Item 4: the live monitor's messages come from `describe_changes` and include the address.
4. Item 5: `docker-compose.yml` and the README snippet use host networking (no `ports:`),
   report host disks through a read-only host mount or document the limitation, use or
   remove the `/proc` and `/sys` mounts, and the README says why each privilege is needed.
   `docker compose config` passes. Manual check for Bibek: on his server, `ss -tulpn`
   matches the UI.
5. Item 6: `api.js` uses `formatErrorDetail` in both error paths; unexpected errors are
   logged with the traceback (`logger.exception`).
6. Item 9: removing a container asks for confirmation naming the container (manual check).
7. Item 13: `print` calls in `docker_service.py` are replaced by the logger.
8. Item 14: `SystemMetrics.jsx` uses `networkRate` for the tile and the chart, stamping
   `received_at` on each sample.
9. Compatibility (CLAUDE.md 1.6): no existing response field is renamed or changes shape,
   except that `scope` now carries the new values (the prompt's item 1).

## M2: concurrent network scanner

A TCP connect scanner for hosts on the network (source: the session prompt, section 4).

### Subtasks and file ownership

| # | Piece | Agent | Owns |
|---|---|---|---|
| T | M2 tests | sonnet (test) | `backend/tests/m2/**` (new, own `conftest.py`), `frontend/tests/m2-*.test.mjs` (new) |
| E | Engine: parsing, target checks, probes, presets | sonnet | `backend/modules/netscan.py` (new), `backend/config/port_presets.yaml` (new) |
| J | Jobs, API routes, lifespan | sonnet | `backend/modules/netscan_jobs.py` (new), `backend/main.py` |
| P | Bundle the whole `backend/config/` folder | haiku | `desktop/scripts/build-sidecar.mjs`, `.github/workflows/release.yml` |
| C | CLI `netscan` subcommand | sonnet | `backend/portScanner.py` |
| F | "Network scan" page | sonnet | `frontend/src/**` |
| B | Benchmark and docs (after E, J, C) | sonnet | `scripts/bench_netscan.py` (new), `docs/benchmark.md` (new), `README.md` |

### Interfaces the tests use

**Engine** (`backend/modules/netscan.py`)

- Errors: `NetscanError(ValueError)` with subclasses `InvalidTarget`, `InvalidPorts`,
  `ScanTooLarge` (the API answers 422) and `TargetNotAllowed` (the API answers 403).
- Limits (module constants): `MAX_HOSTS = 256`, `MAX_PROBES = 65_536`,
  `MIN_CONCURRENCY = 1`, `MAX_CONCURRENCY = 500`, `DEFAULT_CONCURRENCY = 200`,
  `MIN_TIMEOUT_MS = 50`, `MAX_TIMEOUT_MS = 5000`, `DEFAULT_TIMEOUT_MS = 800`,
  `GLOBAL_CONNECTION_LIMIT = 512`, `BANNER_BYTES = 256`.
- `parse_ports(spec: str) -> list[int]`: `"22,80,443,8000-8100"` (spaces allowed) or a
  preset name (`"top100"`); returns sorted unique ports in 1–65535. Empty, malformed,
  reversed ranges (`"90-80"`), out-of-range numbers or an unknown preset raise
  `InvalidPorts`.
- `load_presets() -> dict[str, list[int]]`: read from `backend/config/port_presets.yaml`
  (found from source and when frozen, like `criticalPorts.yaml`); `top100` has exactly 100
  distinct ports.
- `is_allowed_address(ip: str, allow_public: bool) -> bool`, judged with **explicit network
  lists** (never `is_private`/`is_global`):
  - always refused, even with `allow_public`: link-local `169.254.0.0/16` and `fe80::/10`;
    unspecified (`0.0.0.0/8`, `::`), multicast (`224.0.0.0/4`, `ff00::/8`) and
    `255.255.255.255`.
  - allowed by default: `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`,
    `100.64.0.0/10`, `::1`, `fc00::/7`.
  - IPv4-mapped (`::ffff:0:0/96`), NAT64 (`64:ff9b::/96`, last 32 bits) and 6to4
    (`2002::/16`, bits 16–47) addresses are judged by the embedded IPv4 address (so
    `::ffff:169.254.169.254` is always refused, `::ffff:192.168.1.5` is allowed).
    Teredo (`2001::/32`) counts as public.
  - everything else is public: allowed only with `allow_public`.
- `build_plan(targets: str, ports: str, *, resolver=None, allow_public=False) -> ScanPlan`:
  - `targets`: one or more entries separated by commas and/or whitespace; each is an IP,
    a CIDR (IPv4 or IPv6) or a hostname. `resolver(hostname) -> list[str]` (IP strings);
    the default uses `socket.getaddrinfo`. The resolver is called **once** per hostname,
    every address it returns is checked, and only those addresses are probed (never the
    hostname again).
  - a CIDR contributes its usable hosts (`ip_network(..., strict=False).hosts()`; a /24 is
    254 hosts); the size is checked before listing, so `10.0.0.0/8` fails fast.
  - duplicates are removed; host order is stable (first seen).
  - more than `MAX_HOSTS` hosts or more than `MAX_PROBES` probes (hosts × ports) raises
    `ScanTooLarge`; an unparsable entry or a hostname that does not resolve raises
    `InvalidTarget`; any address that is not allowed raises `TargetNotAllowed`.
  - `ScanPlan` has `hosts: list[str]`, `ports: list[int]`, and `total` (= hosts × ports).
- `guess_service(port: int, banner: str | None) -> str | None`: banner hints first
  (`"SSH-"` → `"SSH"`, `"HTTP/"` → `"HTTP"`, `"220"` with `FTP` → `"FTP"`, `"220"` with
  `SMTP` → `"SMTP"`), then `criticalPorts.yaml` by port, else `None`.
- `async probe(host, port, *, timeout_ms, banner=False, connect=None) -> dict`:
  `connect(host, port)` is an async callable returning `(reader, writer)`; the default is
  `asyncio.open_connection`. Wrapped in `asyncio.wait_for`. Result
  `{"host", "port", "state", "latency_ms", "banner", "service"}`:
  - `"open"` on success (latency in ms as a number), `"closed"` on
    `ConnectionRefusedError` (latency a number), `"filtered"` on timeout (latency `None`),
    `"error"` on any other `OSError`, including `EMFILE` (latency `None`); never raises for
    these.
  - with `banner=True` and an open port: read up to `BANNER_BYTES` bytes with a short
    timeout (at most 1 s and at most `timeout_ms`), keep printable ASCII only, strip; `None`
    if nothing printable arrived. `banner` is `None` otherwise.
  - the writer is always closed.
- `async run_scan(plan, *, concurrency, timeout_ms, banner=False, connect=None,
  on_result=None, global_limit=None) -> list[dict]`: probes every host × port with at most
  `concurrency` probes in flight (an `asyncio.Semaphore`), and also inside `global_limit`
  (a shared semaphore) when given; calls `on_result(result)` for each finished probe;
  returns all results. Cancelling the task stops it promptly.

**Jobs** (`backend/modules/netscan_jobs.py`): `job_manager`, one instance, owns a background
thread that runs its own asyncio event loop; the thread starts on the first job.
- `set_connect(fn | None)`, `set_resolver(fn | None)`: test seams (`None` restores the
  default). `main.reset_runtime_state()` cancels every job, clears the registry and restores
  both defaults.
- `shutdown()`: cancels running jobs and stops the thread; called from a FastAPI lifespan
  handler in `main.py` (new) and by `reset_runtime_state()`.
- At most `MAX_RUNNING_JOBS = 2` running jobs per instance; the registry keeps the newest
  `MAX_KEPT_JOBS = 20` jobs (oldest finished dropped first). All probes of all jobs share
  one `GLOBAL_CONNECTION_LIMIT` semaphore.
- Jobs are keyed by owner `user.id` (desktop `LocalUser` is id 0).

**HTTP** (login required on every route: 401 without one)

- `POST /api/netscan`, JSON `{"targets": str, "ports": str = "top100", "concurrency": int =
  200, "timeout_ms": int = 800, "banner": bool = false}`:
  - 202 `{"status": "success", "data": {"id": str, "state": "running", "progress":
    {"done": 0, "total": N}}}`.
  - 422 for invalid targets or ports, `ScanTooLarge`, concurrency outside 1–500, timeout
    outside 50–5000; 403 for `TargetNotAllowed`; 429 when two jobs are already running.
  - public targets are allowed only when `UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC=1` (read through
    `settings.env("NETSCAN_ALLOW_PUBLIC")` at request time); link-local never.
- `GET /api/netscan/{id}` (optional `?include=all`): 200 `{"status": "success", "data":
  {"id", "state", "targets", "ports", "concurrency", "timeout_ms", "banner", "progress":
  {"done", "total"}, "counts": {"open", "closed", "filtered", "error"}, "results": [...],
  "started_at", "finished_at"}}`. `state` is `"running"`, `"completed"`, `"cancelled"` or
  `"failed"`. `results` holds the open probes so far; with `include=all`, every finished
  probe. 404 for an unknown id or another user's job.
- `DELETE /api/netscan/{id}`: cancels; 200 with the same `data` (state becomes
  `"cancelled"` shortly after). 404 for unknown or another user's job.
- `GET /api/netscan`: the caller's jobs, newest first, without `results`.

**Frontend pure functions** (`frontend/src/services/netscan.js`, tested with node):
- `progressPercent(progress) -> number`: 0–100, rounded down; 0 when `total` is 0 or the
  value is missing.
- `sortResults(results, key, direction) -> array`: a new sorted array; `host` sorts by
  address numerically (IPv4 before IPv6, `10.0.0.9` before `10.0.0.10`), `port` and
  `latency_ms` numerically with `null` last, others as strings; `direction` `"asc"` or
  `"desc"`.

### Test notes

- `open`: a loopback listener on an ephemeral port. `closed`: a port bound and then closed,
  probed with `timeout_ms=5000`, because Windows retries a refused loopback connection for
  about 2 seconds and the 800 ms default would report it as `filtered`. (The README notes
  that short timeouts on Windows can show closed ports as filtered.)
- `filtered`, timeouts and `EMFILE` through the injected connect function; no test waits
  for a real timeout.
- Banner: a local server that sends `SSH-2.0-test\r\n` (banner `"SSH-2.0-test"`, service
  `"SSH"`).
- Target validation with a fake resolver; resolve-once checks the resolver call count and
  that only checked addresses are probed.
- Jobs API: through `job_manager.set_connect` with a connect function that blocks until
  cancelled (for the two-job cap and cancel) or returns at once.

### Acceptance criteria

1. Every M2 test fails on the M1 code for the missing feature and passes after; M0 and M1
   tests still pass.
2. Scans never block other requests; the lifespan handler stops jobs on shutdown.
3. PyInstaller bundles the whole `backend/config/` folder in `build-sidecar.mjs` and both
   steps of `release.yml`, and the frozen lookup finds `port_presets.yaml` (checked with a
   one-file build).
4. The "Network scan" page: targets, preset or custom ports, concurrency, timeout, banner
   toggle, progress bar, sortable results, cancel; polls with `request()`; older servers
   (404 on `/api/netscan`) get a clear message.
5. `portScanner.py netscan <targets> [--ports ...] [--concurrency N] [--timeout-ms N]
   [--banner] [--all]` prints a results table.
6. `scripts/bench_netscan.py` compares concurrency 1, 50, 200, 500 on loopback and with
   simulated latency (labelled as simulated), takes an optional target address, and prints
   a table; `docs/benchmark.md` has measured numbers with the machine described; README
   has the feature, its limits and a short benchmark table.

## Audit 2, batch 1: first run

Source: `AUDIT_REPORT_2.md` (quick wins 1–3 and 14, section 8 batch 1). Frontend only; no
backend or API change.

### Subtasks and file ownership

| # | Piece | Agent | Owns |
|---|---|---|---|
| T | Tests | sonnet (test) | `frontend/tests/first-run.test.mjs` (new) |
| I | Implementation | sonnet | `frontend/src/services/firstRun.js` (new), `frontend/src/services/runtime.js`, `frontend/src/services/connections.js`, `frontend/src/pages/Login.jsx`, `frontend/src/pages/Home.jsx`, `frontend/src/pages/Servers.jsx`, `frontend/src/App.jsx` |

### Interfaces the tests use

**`frontend/src/services/firstRun.js` (new, no imports from React or the DOM)**

- `MIN_PASSWORD_LENGTH = 8` (same as the backend's `main.MIN_PASSWORD_LENGTH`).
- `SLOW_START_MS = 10000`.
- `SETUP_CODE_HINT`: a string that contains `console` and `docker logs system-monitor`.
- `DESKTOP_LOG_HINT`: a string that contains `unifiedSysMon` (where the desktop logs are).
- `hasInjectedToken(target) -> boolean`: true when `target.token` is a non-empty string
  (only the desktop's own machine has one). False for `null`/`undefined`.
- `initialLoginMode(info, target) -> 'register' | 'login'`: `'register'` only when
  `info.registration_open === true` and `!hasInjectedToken(target)`; `'login'` otherwise,
  including when `info` is `null`/`undefined` or lacks the field (older servers).
- `canOfferRegistration(registrationOpen, target) -> boolean`: `registrationOpen` is
  `true`, `false` or `null` (still loading). True only when `registrationOpen === true` and
  `!hasInjectedToken(target)`.
- `canLogOut(target) -> boolean`: false for `null`/`undefined` and when
  `hasInjectedToken(target)`; true otherwise.
- `bootMessage(elapsedMs) -> string`: `'Starting monitor…'` when `elapsedMs < SLOW_START_MS`,
  otherwise `'Still starting. The first launch can take up to a minute.'`
- `async registerAndLogIn(api, targetUrl, { username, password, setupCode }) -> data`:
  calls `api.login(targetUrl, username, password, { register: true, setupCode })`, then
  `api.login(targetUrl, username, password, { register: false })`, and returns the second
  call's result. If the first call throws, the error propagates and the second call is not
  made. If the second call throws, it throws an `Error` with the same `message` and a
  property `accountCreated === true`.

**`frontend/src/services/runtime.js`**

- `getLocalBackend()` keeps its behaviour (`{url, token}` or `null`).
- `getLocalBackendError() -> string | null` (new): the reason the last `getLocalBackend()`
  call failed in the desktop app (the rejected value if it is a string, else its
  `message`), or `null` after a successful call.

**`frontend/src/services/connections.js`**

- In the desktop app (`window.__TAURI__.core.invoke('local_backend')` present), the local
  target gets a new field `error`: the `getLocalBackendError()` text when the backend did
  not come up (`available: false`), `null` when it did.
- Calling `initConnections()` again re-asks the shell (this is the "Try again" button): a
  later successful `invoke` makes the local target `available: true`, `error: null`, with
  the new `url` and `token`.

### Acceptance criteria

1. A fresh server (`registration_open: true`) opens Login in register mode, titled
   "Create the first account"; a server with accounts opens in login mode.
2. Registering logs in straight away and goes to `/home`. If that login fails, the form
   switches to login mode with the notice "Account created. Log in below."
3. Register mode shows `SETUP_CODE_HINT` under the setup-code field and enforces
   `MIN_PASSWORD_LENGTH` with `minLength` and a short hint.
4. The desktop's own machine never offers registration (link hidden) and Home hides Logout
   for it.
5. The boot screen switches to the slow-start text after `SLOW_START_MS`.
6. When the desktop backend did not start, Servers shows the reason, `DESKTOP_LOG_HINT`
   and a "Try again" button that calls `initConnections()`.
7. `frontend/tests/first-run.test.mjs` fails on the old code and passes after; every
   existing frontend test, `npm run lint` and `npm run build` still pass.

### Test notes

Plain node like the other frontend tests (`node --import ./tests/register-loader.mjs`):
stub `globalThis.localStorage`, set `globalThis.window = globalThis`, and fake the shell
with `globalThis.__TAURI__ = { core: { invoke } }` before importing `connections.js`. The
fake `api` for `registerAndLogIn` records its calls. No React rendering.

---

## Audit 2, batch 2: empty and error states

Source: `AUDIT_REPORT_2.md` (section 8, batch 2; details in sections 2 and 3). Branch
`fix/error-states` from `origin/dev`, pull request into `dev`.

### File ownership

| Owner | Files |
|---|---|
| Test agent | `frontend/tests/error-states.test.mjs` (new), `backend/tests/audit2/__init__.py`, `backend/tests/audit2/test_process_list_nulls.py` (new) |
| Implementation agent | `frontend/src/services/displayText.js` (new), `frontend/src/components/DockerStatus.jsx`, `frontend/src/components/ProcessList.jsx`, `frontend/src/pages/Stats.jsx`, `frontend/src/pages/Dashboard.jsx`, `frontend/src/pages/NetworkScan.jsx`, `backend/modules/process_service.py`, `backend/modules/netscan_jobs.py` |

Not touched: `frontend/src/services/scope.js` and `frontend/src/services/errorDetail.js`
(frozen tests pin `describeScope()` and `formatErrorDetail()`), the `users` table, every
existing response field.

### Interfaces

**`frontend/src/services/displayText.js`** (new). Plain functions and constants, no React,
no imports from other app files, so plain node can import it.

- `scopeDisplayLabel(scope) → string`
  - `'loopback'`, `'localhost'` → `'This machine only'`
  - `'address'` → `'One network address'`
  - `'all_interfaces'`, `'external'` → `'All network interfaces (exposed)'`
  - `null`, `undefined`, `''` → `'Unknown'`
  - any other string → returned unchanged (a newer server's value still shows).
- `SCOPE_DISPLAY_LABELS`: the object behind the mapping above (keys are the five raw
  values).
- `dockerTabState(info) → 'available' | 'unavailable' | 'unknown'`
  - `info.docker_available === true` → `'available'`, `=== false` → `'unavailable'`
  - `info` missing, or the field missing (servers before it existed) → `'unknown'`.
- `DOCKER_UNAVAILABLE_TITLE`: `'Docker is not available on this server'`.
- `DOCKER_UNAVAILABLE_HINT`: one or two plain sentences. It says the default setup does not
  give the app access to Docker, and that `docker-compose.privileged.yml` turns it on. It must
  contain the text `docker-compose.privileged.yml`.
- `DOCKER_NO_CONTAINERS`: `'Docker is running but has no containers.'`
- `isDockerUnavailableError(err) → boolean`: true when `err.status === 503`. That is the
  status `/api/docker/*` answers with when Docker is not reachable. Anything else is false,
  including `null` and a plain string.
- `hasHiddenOwners(ports) → boolean`: true when any row has `process_name` of
  `'access_denied'` or `'unknown'`, or a user of `'access_denied'` or `'unknown'`. The user is
  `process_user`, falling back to the older `username` field. False for an empty array,
  `null` or `undefined`.
- `HIDDEN_OWNERS_HINT`:
  `'Some processes belong to other users. Run as administrator to see them.'`
- `noOpenPortsMessage(job) → string`
  - When `job.host_count` is a number N: `` `No open ports found on ${N} hosts.` ``, with
    `host` (singular) when N is 1.
  - Otherwise (older servers): `` `No open ports found (${T} ports checked).` ``. T is the sum
    of `job.counts` (`open + closed + filtered + error`, missing keys count as 0, a missing
    `counts` counts as 0).
- `FRIENDLY_ADVICE`: object keyed by status number (403, 404, 429, 502, 503), each one plain
  sentence of advice.
  - 403: `"You don't have permission to do this on that server."`
  - 404: `'It no longer exists on the server. Refresh and try again.'`
  - 429: `'Too many requests. Wait a minute and try again.'`
  - 502: `'The server got a bad answer from a service behind it. Try again shortly.'`
  - 503: `'That service is not available on the server right now.'`
- `friendlyError(err, action) → string`. `action` is a short phrase such as
  `'load processes'`.
  - `err.status` in `FRIENDLY_ADVICE`: `` `Could not ${action}. ${FRIENDLY_ADVICE[status]}` ``,
    followed by `` ` Details: ${message}` `` when the error has a non-empty message.
  - Any other status, or none: `` `Could not ${action}: ${message}` ``, or
    `` `Could not ${action}.` `` when there is no message.
  - `message` is `err.message` for an Error (or an object with `message`). It is the string
    itself when `err` is a string.
- `normalizeProcess(p) → object`: a copy of `p` with `name` and `username` defaulted to `''`,
  and `cpu_percent` and `memory_percent` defaulted to `0`, when they are `null` or
  `undefined`. `status` is defaulted to `''` the same way. Other fields are kept as they are,
  `p` itself is not changed, and real values (including `0`) are kept.
- `processLimitNote(limit) → string`: `` `Top ${limit} by CPU` ``.

**Backend**

- `GET /api/processes`: rows whose `cpu_percent` is `None` no longer raise. The sort treats
  `None` as 0 (`x.get('cpu_percent') or 0`), so they sort last. Row values are returned
  unchanged (`None` stays `null` in JSON) and the response shape is unchanged.
- Network-scan job objects (`POST /api/netscan`, `GET /api/netscan/{id}`,
  `GET /api/netscan`) gain one new field, `host_count`: the number of hosts in the scan plan
  (`len(plan.hosts)`). Every existing field keeps its name and shape.

### Frontend use (not unit-tested; checked by review, lint and build)

- `DockerStatus.jsx`: on an `isDockerUnavailableError` show a neutral (slate, not red) note
  with `DOCKER_UNAVAILABLE_TITLE` and `DOCKER_UNAVAILABLE_HINT`. Other load errors use
  `friendlyError(e, 'load containers')` (still red). The empty list shows
  `DOCKER_NO_CONTAINERS`. Action and log errors use `friendlyError`.
- `Stats.jsx`: read `infoAPI.getInfo()` for the active target, again when `signature`
  changes. When `dockerTabState` is `'unavailable'`, the Docker tab is greyed out and its
  `title` is `DOCKER_UNAVAILABLE_TITLE`. It stays clickable and shows the note. `'unknown'`
  (older server or failed info call) looks the same as today.
- `Dashboard.jsx`: the scope badge text is `scopeDisplayLabel(port.scope)`. The tone and
  sorting still come from `describeScope` and `scopeRank`. When `hasHiddenOwners(data)`,
  one line with `HIDDEN_OWNERS_HINT` sits above the table. Scan errors use
  `friendlyError(err, 'scan ports')` unless they are an `AuthError`.
- `NetworkScan.jsx`: a finished scan (not running) with no rows shows
  `noOpenPortsMessage(job)`, but only when "show all" is off. With "show all" on, the old
  text stays. The "No open ports found yet." text while running is unchanged.
- `ProcessList.jsx`: every fetched row goes through `normalizeProcess`. Search and sort
  never throw on missing fields. A small note `processLimitNote(limit)` shows near the
  heading, with the limit actually requested (10 compact, 50 full). Load and kill errors use
  `friendlyError` (`'load processes'`, `'stop the process'`).
- `AuthError` handling stays as it is everywhere.

### Tests

- `frontend/tests/error-states.test.mjs` imports `../src/services/displayText.js` and
  covers every export above, including the null, undefined, missing-field and older-server
  cases.
- `backend/tests/audit2/__init__.py` (empty) and `test_process_list_nulls.py` use the root
  `conftest.py` fixtures (`logged_in_client`; the autouse fixture already calls
  `main.reset_runtime_state()`). They do not call `time.sleep` for real (monkeypatch
  `time.sleep`).
  - Fake `psutil.process_iter` returns objects with an `.info` dict and a
    `cpu_percent(interval=None)` method. Some rows have `cpu_percent`, `memory_percent`,
    `name` or `username` set to `None`.
  - `GET /api/processes` returns 200, the `None` rows come after the numeric ones in
    descending CPU order, and the `None` values come back as `null`.
  - A loopback network scan (pattern from `backend/tests/m2`, with a connect function that
    returns at once through `job_manager.set_connect`) of `127.0.0.1` reports
    `host_count == 1`.

### Acceptance criteria

1. The new tests fail on `origin/dev` and pass after; every existing backend and frontend
   test still passes.
2. With Docker unreachable, the Docker tab shows a neutral explanation that names
   `docker-compose.privileged.yml`, not "Failed to connect to Docker". The tab is greyed
   out when `/api/info` says `docker_available: false`, and unchanged when the field is
   missing.
3. Scope badges read in plain words, while `describeScope()` and its test are untouched.
4. Hidden-owner rows produce one hint above the ports table.
5. A finished network scan with no open ports says how many hosts were checked (or how many
   ports, on older servers).
6. Errors in the touched pages say what failed and what to try for 403, 404, 429, 502 and
   503. `formatErrorDetail()` is unchanged.
7. A process with `None` fields can't blank the Processes tab or make `/api/processes` fail.
8. `npm test`, `npm run lint`, `npm run build` and `python -m pytest` pass. The 1.2 and 1.4
   checks print nothing.

---

## Security audit 3: fixes

Source: `SECURITY_AUDIT.md`. One commit per fix, containing the fix and its new test file.
Tests are written first from this section, by an agent that does not implement.

### Interfaces the tests use

**Backend** (new folder `backend/tests/security/`, one file per fix, plus `__init__.py`)

- **S1** `test_static_paths.py`: no request text reaches the file system. For
  `/%5C%5Cevil%5Cshare%5Ca`, `/%2F%2Fevil/share/a` and `/C:%5CWindows%5Cwin.ini` the answer is
  200 with the index shell, and `os.path.realpath`, `os.path.isfile` and `os.stat` (patched to
  record, then call the original) never see a path containing `evil` or `win.ini`. Files that
  exist in the build when the app is imported are still served.
- **S2** `test_proxy_headers.py`: `server.main([...])` calls `uvicorn.run` (patched to record)
  with `proxy_headers=False`.
- **S3** `test_parallel_logins.py`: `LoginLimiter.begin_attempt(address) -> int` returns the
  seconds left if blocked; otherwise it counts one attempt and returns 0, in one locked step.
  `record_success(address)` clears the count. After `max_failures` calls the next one is
  blocked. With many simultaneous wrong logins from one address, at most
  `main.MAX_LOGIN_FAILURES` get 401 and the rest 429.
- **S4** `test_body_limit.py`: `main.MAX_BODY_BYTES == 1024 * 1024`. A body over it gets 413
  `{"detail": "Request body too large"}`, with or without a `Content-Length`, without a login,
  and without reading the rest of the body. A normal request is unaffected.
- **S5** `test_logout.py`: `POST /api/logout` needs a login and answers 200
  `{"msg": "Logged out"}`; that token then gets 401 everywhere, including re-encoded variants
  of it whose signature still verifies. Another session of the same user keeps working, even
  when both logins happened in the same second. The desktop token gets 200 and keeps working.
  Tokens issued before this change (no `jti`) work and can be logged out. Table:
  `revoked_tokens`, model `models.RevokedToken`; rows whose token has expired are removed at
  the next logout. `users` is unchanged.
- **S6** `test_long_passwords.py`: `auth.MAX_PASSWORD_BYTES == 72`. `auth.verify_password`
  compares the first 72 bytes and never raises for long input. Login with a long wrong
  password is 401 and counts toward the lockout. Registering with more than 72 bytes (UTF-8,
  not characters) is 400. `main.bootstrap_accounts` with a longer admin password logs an error,
  creates nothing and does not raise.
- **S7** `test_weak_secret_key.py`: `settings.is_weak_secret_key(key) -> bool`, true under 32
  bytes. `main.warn_if_secret_key_is_weak()` logs one error naming `UNIFIEDSYSMON_SECRET_KEY`
  (never the key) when `settings.SECRET_KEY` is weak and nothing otherwise; startup calls it.
- **S9** `test_cli_output.py`: `modules.display.safe_text(value) -> str` turns any value into
  text, removes control characters (C0, DEL, C1) and escapes rich markup.
  `portScanner.render_table` (basic and detailed), `portScanner.print_diff_report` and
  `modules.monitor.generate_table` print a process named `[/x]` literally and never emit ESC
  from data; `describe_changes` lines contain no control characters.
- **S11** `test_ipv6_lockout.py`: `modules.login_limiter.client_key(address) -> str`. IPv4 and
  non-addresses unchanged; IPv4-mapped IPv6 becomes the IPv4 address; other IPv6 (zone removed)
  becomes its /64. Guesses from different addresses in one /64 share a lockout; a different /64
  does not.
- **S12** `test_username_timing.py`: a login for an unknown user calls `auth.verify_password`
  exactly once, like one for a known user. No timing assertions.
- **S13** `test_security_headers.py`: every response has `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; `/api/...` also
  `Cache-Control: no-store` (errors included). Frontend pages have a
  `Content-Security-Policy` with `default-src 'self'`, `script-src 'self'`,
  `object-src 'none'`, `frame-ancestors 'none'`, a `connect-src` allowing `http:` and `https:`
  (the browser UI calls other servers), Google Fonts allowed for style and font, and no
  `unsafe-inline` or `unsafe-eval`. `/docs` and `/redoc` have no CSP.
- **S14** `test_desktop_browser_access.py`: `main.configure_browser_access(app, desktop)` adds
  the middleware to any FastAPI app. `desktop=True`: no `Access-Control-Allow-Origin`, and a
  `Host` other than `127.0.0.1`, `localhost` or `[::1]` (any port) gets 400. `desktop=False`:
  CORS as before and any `Host` accepted.
- **S18** `test_non_ascii_token.py`: `Authorization: Bearer` with non-ASCII bytes gets 401.

**Frontend** `frontend/tests/sign-out.test.mjs` (S5): `services/session.js` exports
`async signOut(id)`. It forgets the token at once, then sends `POST <target url>/api/logout`
with the old token. It never throws (server gone, or an older server answering 404 or 405), and
does nothing for a target with no token or with the desktop's injected token.

**Desktop** `desktop/src-tauri/src/http_guard_paths_tests.rs` (S15): `check_target` accepts only
`/api/<name>` and `/api/<name>/...` for `info`, `login`, `logout`, `register`, `scan`, `metrics`,
`processes`, `docker`, `netscan`. `/api/v1/secrets`, `/api/`, `/api/information` and
`/api/info/../v1` are refused.

No automated test: S8 (workflows, checked with actionlint), S16 (lock files, checked by
rerunning the audits and suites), S17 (`.dockerignore`; no Docker daemon here).

### Follow-up after the independent review

An operating system name does not have to be valid UTF-8. Python then holds the bad bytes as
"lone surrogates" (`b"bad\xff"` becomes `"bad\udcff"`), which cannot be printed or sent. New
test files only; one commit per fix.

- **S26** (new) `backend/tests/security/test_invalid_names_api.py`: with such text in a process
  name, user, exe path, command line or mount point, `/api/processes`, `/api/scan` and
  `/api/metrics` answer 200 with a body that is valid UTF-8, each bad character replaced by `?`
  and everything else (shape, other text such as `é` and `日本`) unchanged. Fixed in one place,
  where the API turns its answers into JSON.
- **S9 follow-up** `test_invalid_names_cli.py`: `safe_text` and `strip_controls` also replace bad
  characters with `?`; `render_table`, `print_diff_report` and `generate_table` print such a name
  to a strict UTF-8 stream without raising.
- **S13 follow-up** `test_docs_paths_csp.py`: only the documentation pages themselves
  (`/docs`, `/redoc`) go without a CSP; `/docsx`, `/docs/x` and `/redoc/x` have it.
- **S11/S3 follow-up** `test_limiter_overflow.py`: when the table is full and a new address is
  counted in the shared overflow entry, `begin_attempt` followed by `record_success` leaves that
  entry as it was, so successful logins never lock anyone out. Failures there still add up to a
  lockout, and a success gives back only its own attempt, not other people's failures.
- **S15 follow-up** `desktop/src-tauri/src/http_guard_encoded_tests.rs`: `check_target` refuses a
  path containing `%2f` or `%5c` in any letter case, anywhere, for example
  `/api/info/..%2F..%2Fadmin`. Query strings are not affected.

### Decisions approved by Bibek after the audit

- **S19** The desktop token works in desktop mode only. `get_current_user` checks
  `settings.IS_DESKTOP` on every request. In server mode the token gets 401 even from loopback.
  `main.warn_if_local_token_is_ignored()` logs one warning that names
  `UNIFIEDSYSMON_LOCAL_TOKEN` (never its value) when the token is set in server mode, and nothing
  otherwise; startup calls it. New tests: `backend/tests/security/test_local_token_mode.py`.
  The frozen tests that describe the desktop token now say they run in desktop mode, with
  `monkeypatch.setattr(settings, "IS_DESKTOP", True)`; their assertions do not change. Logged in
  `docs/test-failures.md`.
- **S21** `/docs`, `/redoc` and `/openapi.json` are off outside development.
  `settings.DOCS_ENABLED` is false only when `UNIFIEDSYSMON_DOCS` is `0`. `server.py`, which
  starts the desktop sidecar, the Docker image and the headless binary, sets it to `0` unless it
  is already set, so `UNIFIEDSYSMON_DOCS=1` brings the pages back and `uvicorn main:app` keeps
  them. When off, those paths are ordinary frontend routes: they answer with the app's page and
  its CSP. New tests: `backend/tests/security/test_docs_setting.py` (separate processes, because
  the app is built at import; one goes through `server.main` with `uvicorn.run` replaced).
- **S22, warning only** The login page warns before a password is sent over plain HTTP.
  `frontend/src/services/plainHttp.js` exports `sendsPasswordInClear(url)`: true for an `http:`
  address whose host is not loopback (`localhost`, `127.0.0.0/8`, `[::1]`), false for `https:`,
  loopback, and anything empty or not a URL. The page passes the target's address, or its own
  origin when the target has none. It only informs: logging in still works. New tests:
  `frontend/tests/plain-http.test.mjs`. The default bind address stays `0.0.0.0`.
