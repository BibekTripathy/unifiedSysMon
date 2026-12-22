# Recommended improvements

Nothing here has been implemented, except the login page part of U6. The UI points come from running the real app on localhost
(web build, Chromium, 1280 px and 390 px wide) and using every screen with a fake Docker
engine and with process termination disabled. The desktop window itself was not run.

Impact is about users. Effort is relative: **S** touches one or two files, **M** several files or a
new endpoint and screen, **L** a new part of the system with its own storage and tests.

## Do these first

| # | Recommendation | Impact | Effort |
|---|---|---|---|
| U1 | One proper confirmation dialog that names the target and the machine | High | S |
| B1 | Password change, account list and account removal | High | M |
| U2 | Say so when data on screen is stale | High | S |
| U3 | Real connection status in the server switcher | High | M |
| B2 | One background sampler instead of measuring per request | High | M |
| U4 | Keyboard and screen-reader basics | High | M |

## UI/UX

### U1. Destructive actions: confirm consistently, and say what and where · High · S
What the app does today:
- Kill asks "Are you sure you want to kill process 5328?": no process name and no machine.
- Remove container asks, and names the container, but not the machine.
- Stop and Restart container act at once, with no confirmation. "Stop" sits between "Start"
  and "Restart", so stopping `db` is one misclick.
- Removing a saved server is an unlabelled bin icon that acts at once and drops its login.

With several machines in one window, the worst mistake is the right action on the wrong one.
Use one shared dialog component: "Stop container **db** on **home-server**?", with a button that
repeats the verb, focus on Cancel, and Escape to close. It replaces `window.confirm` and
`alert`. Disable the button while the request runs, since nothing prevents a double click now.
Files: `frontend/src/components/ProcessList.jsx:42-50`,
`frontend/src/components/DockerStatus.jsx:44-53`, `frontend/src/pages/Servers.jsx:185-193`.

### U2. Loading and error states: never show old data as current · High · S
- `ProcessList.jsx:93` shows an error only when the list is empty. If the server goes away later,
  the last process list stays on screen with working Kill buttons and no warning.
- `DockerStatus.jsx:78` does the opposite: one failed poll replaces the whole list, including
  any open log panel, with an error.

Use one rule everywhere: keep the last data, dim it, show "Not updated since 14:02, retrying",
and disable actions. A small shared `usePolledData` hook would replace three copies of this
logic.

### U3. Multi-server switching: show the truth · High · M
- The green dot means "a token is stored", not "reachable" (`TargetSwitcher.jsx:41-45`,
  `Servers.jsx:130-138`). A switched-off server still shows "connected".
- The machine name in page headers is 12 px grey text, and the login page looks the same for
  every server.

Check `/api/info` for each saved server when the switcher opens (with a short timeout) and show
reachable, login needed or offline. Give each server a colour used in the header and in the
confirmation dialogs. A later step (L) is an overview page with one card per server.

### U4. Accessibility · High · M
Measured on the running pages:
- Sort headers in Ports and Processes are clickable `<th>` elements with no button inside, so the
  keyboard cannot reach them, and they have no `aria-sort`. Network Scan does this correctly
  (`NetworkScan.jsx`, column buttons): copy it to `Dashboard.jsx:199-216` and
  `ProcessList.jsx:145-150`.
- Login fields are not linked to their labels (`Login.jsx`): add `htmlFor`/`id`, and
  `autoComplete="username"` / `"current-password"` for password managers.
- The back link on Ports has no accessible name (`Dashboard.jsx:136`); six other icon buttons rely
  on `title` alone.
- The switcher uses `role="listbox"` but arrow keys do nothing (`TargetSwitcher.jsx:63-100`).
- Low contrast: container logs in light mode are dark grey on mid grey (`DockerStatus.jsx:180`),
  as are the pale status badges and the "At least 8 characters" hint.
- Error boxes on Ports, Processes and Login are not announced; add `role="alert"`, as Network
  Scan does.

### U5. Remember the theme · Medium · S
The theme resets to light on every reload and ignores the system setting. Save it and start
from `prefers-color-scheme` (`frontend/src/hooks/useTheme.js`).

### U6. Warn before sending a password over plain HTTP · Medium · S
**Done on the login page** as part of the security audit (S22). When the server address is `http://` and not loopback, say that the password
is readable on the network. Still open: the same hint when adding a server (`Servers.jsx`).

### U7. Phone layout · Medium · S
At 390 px the Home page is 476 px wide and Logout is off-screen. The back buttons are hidden
below 640 px, which leaves no way back from Ports or Stats except the browser's
(`Home.jsx:33`, `Dashboard.jsx:136`, `Stats.jsx:48`).

### U8. Search all processes · Medium · S
Search only covers the 50 rows already loaded, so a quiet process is "not found". Send the search
to the server, or load more when searching (`ProcessList.jsx:16,69`, `process_service.py`).

### U9. Small things · Low · S
- The browser tab says "frontend" (`frontend/index.html:7`).
- Three headers differ in size, width and buttons; make one shared header.
- Ship the fonts with the app instead of loading Google Fonts (`index.css:1`): works offline and
  keeps the monitor from contacting a third party.
- The command line table always shows "Unknown" in its User column: it reads `username` or `user`,
  but the mapper sets `process_user` (`portScanner.py`, `monitor.py:66`, `mapper.py:60`).

## Backend

### B1. Account management · High · M
There is no way to change a password, list accounts or remove one (audit S10). Suggested:
`GET /api/users`, `DELETE /api/users/{id}` (never the last one) and `POST /api/password`, which
needs the current password. End all of a user's sessions on a password change: add a table with
a "sessions valid from" time per user and compare it with the token's issue time. `users`
stays unchanged, as `CLAUDE.md` requires. Roles (read-only viewers) would be a good next step (L).

### B2. Polling efficiency: measure once, serve many · High · M
Each open tab makes the server read every process and every sensor on its own timer, down to
once a second. `psutil.cpu_percent(interval=None)` reports usage since the previous call by
*anyone*, so two open tabs also shorten each other's measuring window and make the numbers
jumpy. Run one background sampler (every 2-3 s, only while someone is asking) and answer from
its latest sample. It is also the base for history and alerting.
Files: `backend/modules/system_utils.py:8`, `backend/modules/process_service.py`.
On the frontend, pause polling in hidden tabs, and use "wait, then ask again" like
`NetworkScan.jsx` instead of `setInterval`, which stacks requests on a slow server.

### B3. Metric history (roadmap) · High · L, after B2
Charts live in browser memory and are lost on reload (`useMetricsHistory.js`). Let the sampler
write one row every 10 s to a new SQLite table (time, CPU, memory, disk, network), average rows
older than a day to one per 5 minutes, and delete after 30 days. That is about 17,000 small rows.
Add `GET /api/metrics/history?from=&to=&step=` and let the charts load it first. Turn on SQLite
WAL mode so reads do not block writes.

### B4. Alerting (roadmap) · High · L, after B2
Start with the README's two cases: a watched port closes or changes process
(`modules/comparator.py` already finds this), and a container changes state (Docker's event
stream, rather than polling). Then thresholds such as "disk over 90% for 5 minutes". Require a
condition to hold for some time and send one message when it clears, or alerts will be ignored.
Show alerts in the app first, then a webhook. The webhook address is a request the server makes
for a user, so apply the network scan's address checks (`modules/netscan.py`).

### B5. Audit log · High · S
Nothing records who killed a process, removed a container, logged in, failed to log in or created
an account. Log user, address, action, target and result as one line each.
Files: `backend/main.py` (login, register, kill, container control), `backend/utils/logger.py`.

### B6. Docker errors · Medium · S
Only "not found" and "unavailable" are handled. Other Docker errors, such as removing a container
that is being removed or an image that cannot start, become "Internal server error". Map
`docker.errors.APIError` to its own status and a short message. Also refuse to stop or remove the
container this app runs in, as the kill guard already does for processes.
Files: `backend/main.py` (error mapping), `backend/modules/docker_service.py`.

### B7. Structure · Medium · M
`main.py` holds configuration, authentication, every route, limits and static files. Split it into
`routes/auth.py`, `routes/system.py`, `routes/docker.py`, `routes/netscan.py` and `security.py`,
keeping the names the tests rely on (`main.count_users`, `main.reset_runtime_state`). Settings are
read at import time, so a second configuration can only be tested in a new process; a settings
object built by a function would fix that.

### B8. Logging · Medium · S
- When Docker is absent, every `/api/info` call logs a warning, which fills the log files. Log it
  once per change of state (`docker_service.py`, `get_client`).
- Port scans log "Discovered N listening ports" on every refresh; make it a debug line.
- The logger is still called `PortGuardian`.
- Replace the two bare `except:` clauses (`system_utils.py:37`, `process_service.py:20`).

### B9. Kill the process the user saw · Medium · S
Process ids are reused. Return `create_time` from `/api/processes`, accept it as an optional field
in the kill request, and refuse with 409 if it no longer matches. Old clients keep working.

### B10. Tests · Medium · M
- Nothing tests the React pages. A few Playwright checks (first run, kill confirmation, switching
  servers) would have caught U2 and U7.
- CI never compiles the desktop shell on a pull request, so a Rust error is first seen at release.
  Add `cargo test`.
- The backend suite takes about two minutes, mostly from bcrypt at full cost and real timeouts.
  A lower bcrypt cost for tests only would help, set from the test configuration.

### B11. Dependencies and releases · Medium · S
- Turn on Dependabot for npm, pip, cargo and GitHub Actions, and pin actions to commit hashes,
  which it keeps up to date. The `docker/*` actions matter most: they run with
  `packages: write` (`docker-publish.yml:32,40,49`).
- Pin `pyinstaller` (`release.yml:75,148`) and Starlette, which FastAPI otherwise chooses, so two
  builds of the same tag use the same code.
- Move CI and the image from Node 20, which no longer gets security fixes, to Node 22 or 24.
- Add build provenance (`actions/attest-build-provenance`) so users can verify where a download
  came from.

## Suggested order

1. **Small wins:** U1, U2, U5, U7, B5, B6, B8.
2. **Trust:** B1, U3, U4, B9, B11.
3. **Foundation, then the roadmap:** B2, then B3, then B4. Building alerting before the shared
   sampler would mean writing the polling twice.
