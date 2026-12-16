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
