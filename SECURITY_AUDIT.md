# Security audit

Audited 2026-12-22 at `f3748d3` (`origin/dev`, 16 commits ahead of `main`). Line numbers
refer to that commit.

**Method.** Every source file was read. Each suspicion was then tried in-process with
FastAPI's `TestClient`, wrapped in the same uvicorn middleware `server.py` uses, with fake
processes and no Docker. No real process was signalled and nothing outside this machine was
contacted, apart from package registries and the public RustSec advisory list.

- **Confirmed**: reproduced, or follows directly from code or configuration that was read.
- **Suspected**: plausible, but part of the chain could not be tested here.

Every account on a server has full control (there are no roles), so "attacker with a login"
findings are rated low: that person can already kill processes and control containers.

## Summary

| ID | Severity | Status | Finding | Outcome |
|---|---|---|---|---|
| S1 | High (Windows) | Suspected | Unauthenticated request makes the server open a network path | Fixed in `505e552` |
| S2 | Medium | Confirmed | Login lockout bypassed with `X-Forwarded-For` | Fixed in `c44dd29` |
| S3 | Medium | Confirmed | Login lockout bypassed with parallel guesses | Fixed in `dfc27a5`, `b8f71f8` |
| S4 | Medium | Confirmed | Unauthenticated requests are read into memory without a limit | Fixed in `8b327a7` |
| S5 | Medium | Confirmed | Logging out does not end the session; no way to revoke a token | Fixed in `5fa3732` |
| S6 | Medium | Confirmed | Passwords over 72 bytes crash login, skip the lockout and reveal usernames | Fixed in `1ef3659` |
| S7 | Medium | Confirmed | Weak signing keys accepted silently; compose files suggest `change-me` | Warning added in `b9b6ed8`; refusing needs a decision |
| S8 | Medium | Confirmed | Release builds run third-party code with a token that can write to the repo | Fixed in `c8b874b` |
| S9 | Medium | Confirmed | A process name can hide every port from the CLI | Fixed in `25cf394`, `22354c4` |
| S10 | Medium | Confirmed | No password change and no way to remove an account | Needs a decision |
| S11 | Low | Confirmed | Lockout bypassed by rotating IPv6 addresses | Fixed in `c6c490d` |
| S12 | Low | Confirmed | Response time reveals which usernames exist | Fixed in `24e996e` |
| S13 | Low | Confirmed | No CSP, framing or other security headers | Fixed in `413f84f`, `5e3f658` |
| S14 | Low | Confirmed | Any website can read the desktop backend's `/api/info` | Fixed in `0749e43` |
| S15 | Low | Confirmed | The Rust proxy reaches any host's `/api/...` | Narrowed in `32f507a`, `e46e1af` |
| S16 | Low | Confirmed | Known-vulnerable npm and Rust packages | Fixed in `f10c534` |
| S17 | Low | Confirmed | Local image builds can copy databases and keys into the image | Fixed in `65e3179` |
| S18 | Low | Confirmed | A non-ASCII bearer token causes a 500 | Fixed in `dd7190c` |
| S19 | Medium | Confirmed | The no-login desktop token also works in server mode | Fixed in `484cd63` |
| S20 | Low | Confirmed | CORS allows every origin in server mode | Needs a decision |
| S21 | Low | Confirmed | `/docs` runs CDN scripts on the origin that stores tokens | Fixed in `fc8267d` |
| S22 | Medium | Confirmed | Passwords and tokens travel over plain HTTP | Warning added in `618ec39`; default address needs a decision |
| S23 | Low | Confirmed | A user with a login can reset the lockout counter | Not fixing |
| S24 | Low | Suspected | Another local user could take the desktop's port first | Not fixed |
| S25 | Low | Confirmed | Smaller items and accepted risks | See below |
| S26 | Medium | Confirmed | A process name that is not valid UTF-8 blanks the process and port screens | Fixed in `da6ded1` |

S26 and the second commits listed above came from an independent review of the first round
of fixes.

---

## High

### S1. Unauthenticated request makes a Windows server open a network path
- **Where:** `backend/main.py:579-590` (`serve_frontend`)
- **Status:** Suspected. Confirmed: the request path reaches `os.path.realpath` before the
  "is it inside the folder" check, and Windows path rules turn it into a network path
  (`ntpath.join(r"C:\app\dist", r"\\evil\share\a")` is `\\evil\share\a`). Not tested: that a
  real Windows machine then connects.
- **Exploit:** `GET /%5C%5Cevil%5Cshare%5Ca`, no login. Windows opens `\\evil\share\a` to
  resolve it, connects to the attacker's file server and offers the service account's NTLM
  hash, which can be cracked offline or relayed. The file is never returned, but the
  connection has already happened. A website the user visits could send the same request to a
  desktop backend whose port it guessed.
- **Fix:** list the built files once at startup and look the requested name up in that list,
  so request text never reaches a file system call.

## Medium

### S2. Login lockout bypassed with `X-Forwarded-For`
- **Where:** `backend/server.py:124`, `backend/main.py:598`; used at `main.py:350`
- **Exploit:** uvicorn trusts `X-Forwarded-For` from `127.0.0.1` by default, although the
  README says it is "deliberately not trusted". Anyone whose connection arrives from loopback
  can pick a new address per guess: 25 wrong passwords with 25 header values gave 25 × 401
  and no lockout. It is remote when a reverse proxy on the same host passes the client's
  header through unchanged (plain nginx `proxy_pass` does).
- **Fix:** `proxy_headers=False`, matching the README.

### S3. Login lockout bypassed with parallel guesses
- **Where:** `backend/main.py:351-363`
- **Exploit:** the check runs before bcrypt and the failure is counted after it, about 240 ms
  later. 30 simultaneous guesses from one address were all evaluated (limit: 10).
- **Fix:** check and count in one locked step before bcrypt; clear the count on success.

### S4. Unauthenticated requests are read into memory without a limit
- **Where:** `backend/main.py:509` and every endpoint with a body
- **Exploit:** FastAPI reads the whole body before it checks the login. A 2 MB
  unauthenticated `POST /api/netscan` was read in full (33 of 33 chunks) before the 401, and
  nothing caps the size, so a few multi-gigabyte requests can exhaust memory.
- **Fix:** refuse bodies over 1 MiB with 413 before reading them. The largest real request is
  about 5 KB.

### S5. Logging out does not end the session
- **Where:** `backend/main.py:146-183`, `backend/auth.py:48`, `backend/settings.py:181`,
  `frontend/src/pages/Home.jsx:57`, `frontend/src/pages/Servers.jsx:169`
- **Exploit:** tokens last 7 days and "Logout" only deletes the browser's copy. A copied token
  still worked after logout. The only remedy is replacing the signing key, which logs
  everyone out.
- **Fix:** a new `POST /api/logout` records the token in a new `revoked_tokens` table (the
  `users` table is untouched), and the UI calls it. Existing sessions stay valid.

### S6. Passwords over 72 bytes crash login
- **Where:** `backend/auth.py:33,37`; reached from `main.py:229,303,362`
- **Exploit:** bcrypt 5 raises an error above 72 bytes. Logging in as an existing user with an
  80-byte password gives 500, as an unknown user 401, so usernames can be tested. The crash
  happens before the failure is counted, so there is no lockout (12 tries, 12 × 500). Two side
  effects: accounts created with a long password under older bcrypt cannot log in, and a long
  `UNIFIEDSYSMON_ADMIN_PASSWORD` stops the server from starting.
- **Fix:** compare only the first 72 bytes when verifying (what older bcrypt did, so old
  accounts work again) and refuse longer passwords when creating an account.

### S7. Weak signing keys are accepted silently
- **Where:** `backend/settings.py:173-179`, `docker-compose.yml:43`,
  `docker-compose.privileged.yml:32`
- **Exploit:** the sample line is `# UNIFIEDSYSMON_SECRET_KEY: "change-me"`. Anyone who only
  uncomments it has a public key, and a login token for any username can be forged offline.
- **Fix:** log an error at startup for keys under 32 bytes and replace the sample.
  **Decision:** refusing such keys is safer but logs those users out.

### S8. Release builds run third-party code with a write token
- **Where:** `.github/workflows/release.yml:14-15,37,59,61,72,86,93,133,171`
- **Exploit:** the whole workflow has `contents: write`, and checkout leaves that token on
  disk. The same jobs run `npm install`, `pip install`, cargo builds and three actions from
  individual maintainers, referenced by movable tags. One compromised package could push code
  or replace release files. `npm install` can also pick versions the lock file does not list.
  Releases carry no checksums.
- **Fix:** build with a read-only token, `npm ci` and no stored credentials; publish from a
  separate small job that runs no third-party code and adds `SHA256SUMS`.

### S9. A process name can hide every port from the CLI
- **Where:** `backend/portScanner.py:72,80,89,111,118,125`, `backend/modules/monitor.py:61`
- **Exploit:** names are printed as `rich` markup. A process called `[/x]` raises
  `MarkupError`, so `portScanner.py --scan` prints an error instead of the table. Any local
  user can hide a listener from an administrator this way. Names can also contain terminal
  escape sequences.
- **Fix:** strip control characters and escape markup before printing.

### S10. No password change and no way to remove an account
- **Where:** `backend/main.py` (no such endpoints)
- **Exploit:** a leaked password works until someone edits the SQLite file by hand, and any
  account can create further ones that cannot be removed.
- **Fix:** endpoints and a screen for both. **Decision:** this is a feature with design
  choices, so it is described in `IMPROVEMENTS.md`, not built.

### S19. The no-login desktop token also works in server mode
- **Where:** `backend/main.py:165-167`
- **Exploit:** the check looks at whether `UNIFIEDSYSMON_LOCAL_TOKEN` is set, not at the mode.
  With it set in server mode, a loopback request carrying it got 200 without an account.
  Behind a proxy on the same host every request is loopback. It requires the operator to set
  the variable, and the token itself is still needed. No other route into the no-login path
  was found: an unknown mode falls back to server rules, and an empty token disables it.
- **Wider since S2 was fixed:** `X-Forwarded-For` used to make a proxied client look remote, which
  could block it here. Now every request through a proxy on the same host counts as loopback, so
  a remote client that has the token can use it there.
- **Fix:** require `settings.IS_DESKTOP`, and log a warning when the token is set in server mode.
  Bibek approved changing the frozen tests that expected the old behaviour
  (see `docs/test-failures.md`).

### S22. Passwords and tokens travel over plain HTTP
- **Where:** `backend/settings.py:228` (headless default `0.0.0.0`),
  `frontend/src/services/connections.js:70` (`http://` assumed)
- **Exploit:** anyone on the same network path can read the password and the 7-day token.
- **Fix:** the login page warns before a password is sent over `http://` to another computer.
  **Decision:** binding the headless binary to `127.0.0.1` by default is safer still, but breaks
  existing setups, so it was not done.

### S26. A process name that is not valid UTF-8 blanks the process and port screens
- **Where:** `backend/main.py:53-58` (default JSON answers); names come from
  `backend/modules/process_service.py:28` and `backend/modules/mapper.py:59-62`
- **Exploit:** Linux allows any bytes in a process name. A process called `bad\xff` made
  `/api/processes` and `/api/scan` answer 500, so any local user could hide everything from an
  administrator. The command line tables failed the same way (S9).
- **Fix:** replace invalid characters with `?` where the API builds its JSON answers.

## Low

### S11. Lockout bypassed by rotating IPv6 addresses
- **Where:** `backend/main.py:350`. One IPv6 customer normally owns 2^64 addresses. 15 guesses
  from 15 addresses in one /64 gave no lockout. Only matters when listening on IPv6 (not the
  default).
- **Fix:** count per /64 network for IPv6.

### S12. Response time reveals which usernames exist
- **Where:** `backend/main.py:362`. Median 238 ms for a known user, 5 ms for an unknown one,
  because bcrypt is skipped.
- **Fix:** check unknown users against a dummy hash.

### S13. No security headers
- **Where:** `backend/main.py:113-119`. The UI can be framed by another site (tricking a click
  on "Kill"), and there is no CSP as a second barrier for the token in `localStorage`.
- **Fix:** CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, and `no-store` for the API.

### S14. Any website can read the desktop backend's `/api/info`
- **Where:** `backend/main.py:113-119`. A page that finds the random port can read the
  hostname, OS version and app version, through CORS or DNS rebinding. Nothing else is
  exposed: every other endpoint needs the launch token.
- **Fix:** in desktop mode send no CORS headers and accept only loopback `Host` values. The
  desktop UI calls through Rust, so it is unaffected.

### S15. The Rust proxy reaches any host's `/api/...`
- **Where:** `desktop/src-tauri/src/http_guard.rs:13-35`. Hosts cannot be allowlisted because
  users add their own, so a compromised page could call other products' APIs on the LAN
  (Kubernetes and Grafana also use `/api/`). It cannot be used without first running script
  in the page, which the CSP blocks.
- **Fix:** allow only this app's endpoint names and refuse encoded slashes. Reaching another host's `/api/info` and
  similar remains possible by design.

### S16. Known-vulnerable packages
- **Where:** `frontend/package-lock.json`, `desktop/src-tauri/Cargo.lock`
- vite 8.2.2 (critical, development server only), source-map-js (build only), react-router
  (high, server rendering only, which this app does not use); Rust `serde_json`, `url`,
  `cookie`. None is known to be reachable in the shipped app. The Python packages have no
  known vulnerabilities.
- **Fix:** update the lock files within the current version ranges.

### S17. Local image builds can copy databases and keys into the image
- **Where:** `Dockerfile:5,6,25`, no `.dockerignore`. `COPY backend/` includes an old
  `backend/portscanner.db`, which `settings.py:113-118` then imports as real accounts. CI
  builds start from a clean checkout, so published images are not affected.
  `npm ci || npm install` also falls back to unlocked versions.
- **Fix:** add `.dockerignore`; use `npm ci` only.

### S18. A non-ASCII bearer token causes a 500
- **Where:** `backend/main.py:166`. `compare_digest` raises on non-ASCII text. Not a bypass.
- **Fix:** compare bytes.

### S20. CORS allows every origin in server mode
- **Where:** `backend/main.py:113-119`. Tokens are sent in a header, not a cookie, so this does
  not allow CSRF, but any site can read `/api/info` on a server the visitor can reach.
- **Decision:** the browser UI needs cross-origin calls to switch between servers, so
  restricting this needs a new setting that lists allowed origins.

### S21. `/docs` runs CDN scripts on the origin that stores tokens
- **Where:** `backend/main.py:53-58`. `/docs`, `/redoc` and `/openapi.json` need no login and
  load scripts from `cdn.jsdelivr.net`. A compromised CDN file could read the token in
  `localStorage`.
- **Fix:** `server.py`, which starts the desktop app, Docker image and headless binary, turns them
  off. `UNIFIEDSYSMON_DOCS=1` turns them on, and `uvicorn main:app` still has them.

### S23. A user with a login can reset the lockout counter
- **Where:** `backend/main.py:370`. Nine wrong guesses for `admin` followed by one login as
  yourself starts the count again. Not fixed: that person already has full control, and
  tracking failures per username would complicate the limiter.

### S24. Another local user could take the desktop's port first
- **Where:** `desktop/src-tauri/src/main.rs:57-62`, `backend/server.py:117-124`. The port is
  picked, released and bound later, and "ready" is printed before binding. A program that
  grabbed the port in between would receive the launch token and could show false data, but
  the real backend would have failed to start, so the token would open nothing.

### S25. Smaller items and accepted risks
- **Privileged compose file** (`docker-compose.privileged.yml`): root, `privileged`, host PID
  namespace and the Docker socket are equivalent to root on the host, and `:ro` does not limit
  API calls. This is opt-in, loopback-only by default and documented.
- **Command lines** (`backend/modules/mapper.py:62`): `/api/scan` returns full command lines,
  which can contain secrets, to anyone logged in. The UI does not show them.
- **Stale process ids** (`backend/main.py:451`): a PID can be reused between listing and
  killing.
- **`/api/info`** pings Docker on every unauthenticated call.
- **Google Fonts** (`frontend/src/index.css:1`): the UI contacts Google on every load.
- **Actions pinned by tag**, base images by tag, and Node 20 (past end of life) in CI and the
  image. See `IMPROVEMENTS.md`.
- **`desktop/src-tauri/capabilities/default.json`** grants `core:default`; the UI only needs
  the app's own commands.

## Checked and found sound

- **Endpoints:** every endpoint that reads system data or acts returned 401 without a login,
  including kill, container actions and logs. There are no WebSockets.
- **Registration:** the first account needs the setup code (or environment admin), later ones
  need a login, and the check and insert are one locked step.
- **JWT:** the algorithm is fixed, expiry is enforced and the key is generated per install.
- **File permissions:** key, database and logs are 0600 in a 0700 folder on Linux. On Windows
  they rely on the folder's inherited permissions, which was not tested.
- **Launch token:** 128 random bits, passed in the environment rather than on the command
  line, accepted from loopback only.
- **Injection:** no shell commands anywhere; Docker calls go through the SDK, which encodes
  ids; SQL goes through the ORM; the process id and container action are validated.
- **Path traversal** out of the frontend folder is blocked (see S1 for the Windows variant).
- **XSS:** React escapes all process names, container names, logs and banners, and nothing
  uses `dangerouslySetInnerHTML`.
- **Network scan:** addresses are checked after DNS and the checked address is the one
  scanned, so DNS rebinding does not work.
- **Tauri:** no shell access is granted to the page, production CSP has no inline or remote
  scripts, and the proxy does not follow redirects.
- **CI:** pull requests run with a read-only token; `pull_request_target` is not used.
- **Git history:** no committed keys, databases or `.env` files.
