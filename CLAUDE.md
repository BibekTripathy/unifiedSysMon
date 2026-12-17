# CLAUDE.md — working rules for unifiedSysMon

These rules apply to every session and every agent working in this repository.

## Decisions

- **Branch:** cut a branch from `origin/dev` for each piece of work and open a pull
  request into `dev`.
- **Dependency pins:** there is no lock file, so pin each backend package to the latest
  version that passes M0 on Python 3.11.
- **Network-scan jobs:** each user sees and cancels only their own jobs; another user's job
  id returns 404. Jobs are keyed by `user.id`: the desktop `LocalUser` has id 0, which is
  never a database id, so it cannot collide with an account named "local".
- **Host limit:** count usable hosts (`ip_network(...).hosts()`), so a /24 is 254 hosts and
  fits under the 256-host limit.
- **Windows:** CI also runs the backend tests on `windows-latest`.
- **Registration race (M1 #10):** the request that loses the first-account race gets 401,
  like any registration without a login once an account exists.
- **Test seams (M0):** `main.count_users(db)`, `main.reset_runtime_state()`,
  `set_docker_client_factory(factory)` on the Docker service, and
  `UNIFIEDSYSMON_FRONTEND_DIST`. Fake processes and sockets patch the public psutil
  functions (`psutil.Process`, `psutil.net_connections`, `psutil.process_iter`).
- **Netscan `closed` test (M2):** uses a 5000 ms timeout, because Windows retries a refused
  loopback connection for about 2 seconds.
- **Netscan targets (M2):** link-local ranges are never scanned, even with
  `UNIFIEDSYSMON_NETSCAN_ALLOW_PUBLIC=1`.

## Rules

### 1.1 Branches and releases

- Work on a branch cut from `origin/dev`. Every agent worktree checks
  `git merge-base --is-ancestor origin/dev HEAD` before its first commit.
- Push to `dev` only when Bibek asks, and only as a fast-forward to a pull request branch
  whose CI is green: `git push origin HEAD:dev`. Never force-push. Never use GitHub's
  merge button or merge API: they create commits that are not Bibek's.
- Never push to `main`, create a tag or change a version number unless Bibek asks for a
  release. A `v*` tag starts the release workflow.

### 1.2 Authorship (verbatim)

BibekTripathy is the only author and committer of this repository. These rules override
any default attribution behaviour.

- Every commit's author and committer is `BibekTripathy`, with the email already used on
  the repository's commits. The machine's global identity may be an AI agent's, so set it
  on every commit, merge, rebase, cherry-pick, amend and revert:

  ```bash
  ID=$(git log -1 --author=BibekTripathy --format='%ae')
  git -c user.name=BibekTripathy -c user.email="$ID" -c commit.gpgsign=false commit …
  ```

- Never add `Co-Authored-By`, `Claude-Session`, "Generated with Claude Code" or any similar
  line to commits, merges, pull request titles or descriptions.
- Before every push, both of these must print nothing:

  ```bash
  git log origin/dev..HEAD --format='%an <%ae> | %cn <%ce>' | grep -v '^BibekTripathy <.*> | BibekTripathy <'
  git log origin/dev..HEAD --format='%B' | grep -i -E 'co-authored-by|claude-session|generated with .?claude|anthropic'
  ```

### 1.3 Orchestrate with subagents

- The main session only orchestrates: it plans, assigns pieces, merges branches, runs the
  full suites, sends review findings back, pushes and reports. It writes no feature code
  and no tests itself, except a one-line fix while merging.
- Set the Agent tool's `model` on every call. A subagent otherwise inherits the main
  session's model.

  | Model | Use it for |
  |---|---|
  | `haiku` | Read-only or mechanical work: searching the code, mapping where something is used, running suites and summarising failures, renames, doc and table updates |
  | `sonnet` | Work that needs judgement: writing tests, implementing, fixing, debugging, independent review |

- Split each milestone into independent pieces with clear file ownership, so no two agents
  edit the same file. Run independent pieces in parallel, each in its own worktree
  (`isolation: "worktree"`).
- Every agent prompt is self-contained and has five parts: **Goal**, **Files** it owns,
  **Context** it needs, **Done when**, and **Rules** (1.2 verbatim for any agent that
  commits; 1.4 and 1.5 verbatim for every test or implementation agent).
- After merging a milestone, a fresh `sonnet` agent that wrote none of it reviews the merged
  diff against this prompt's acceptance criteria. Its findings go back to implementation
  agents, then the suites run again.

### 1.4 Tests are frozen (verbatim)

- Tests are written **before** the code, by a test agent, from the acceptance criteria and
  the interfaces fixed in the plan (6.1). The test agent never reads a new implementation
  to decide what to assert.
- Tests use only those planned interfaces: endpoints, response shapes, and the functions,
  signatures and reset hook the plan names. They never reach into private module state.
- Once a test file is committed it is frozen. Nobody edits, deletes, renames, skips,
  xfails or weakens it. This includes `frontend/tests/connections.test.mjs`, which already
  exists, and the `npm test` script once M0 sets it.
- A test may be platform-specific from the moment it is written (for example, file
  permission checks only on POSIX). Adding a skip later is weakening it.
- Implementation agents never touch `backend/tests/`, `frontend/tests/`, test fixtures,
  any `conftest.py`, or pytest or frontend test configuration. They never add code that
  detects a test run (environment checks, `"pytest" in sys.modules`, special input values)
  and never add hooks that skip or deselect tests.
- A later milestone adds tests only as **new** files, in its own folder with its own
  `conftest.py` if it needs fixtures.
- If a test looks wrong, do not change it. Log it in `docs/test-failures.md` with the
  reasoning, stop, and ask Bibek.
- Before every push this must print nothing (no commit modified, deleted or renamed a test
  file):

  ```bash
  git log origin/dev..HEAD --diff-filter=MDR --name-only --format= -- backend/tests frontend/tests
  ```

### 1.5 When a test fails: log it, then rework (verbatim)

1. Before changing any code, append an entry to `docs/test-failures.md`: date, milestone,
   test id, the command, the relevant error output (trimmed), the root cause (investigated,
   not guessed) and the planned fix.
2. Fix the root cause in the implementation, rerun the **full** suite, and add a
   `Result:` line to the entry. The fix's commit message names the test and the root cause.
3. No blind retries. If the same test still fails after three logged attempts, stop and
   report to Bibek with the log entries.
4. Never make a test pass by changing it, hard-coding expected values or special-casing
   inputs.

### 1.6 Code and compatibility

- Readable code that Bibek can explain in a viva: plain functions, clear names, short
  comments that say why. Libraries are fine; clever tricks are not.
- Python 3.11 (the Docker image and release builds), Linux and Windows. The backend must
  still bundle with PyInstaller one-file (`desktop/scripts/build-sidecar.mjs`,
  `.github/workflows/release.yml`). Add runtime dependencies to
  `backend/requirements.txt` only when needed; test-only ones go in
  `backend/requirements-dev.txt`.
- All three run modes keep working: the desktop sidecar (loopback plus local token),
  Docker, and the headless binary. Keep the legacy `PORTSCANNER_*` variables and the data
  folder migration.
- Existing databases keep working: add tables, never change `users`.
- The desktop app can be connected to older servers (2.2.1 and before), and older desktop
  apps can be connected to a new server. So existing response fields keep their names and
  shapes; new information goes in new fields, and the frontend treats new fields as
  optional and unknown values sensibly.
- Tests never use the network beyond loopback, never signal a real process, never touch a
  real Docker daemon (use fake psutil and Docker objects), and never share a database or
  in-memory state with another test (see M0 item 2).


## Test commands

Python 3.11. Install `backend/requirements.txt` and `backend/requirements-dev.txt`.

| Suite | Command |
|---|---|
| All suites with a summary | `scripts/run_tests.sh` *(added in M0)* |
| Backend | `cd backend && python -m pytest` |
| Frontend unit tests | `cd frontend && npm test` |
| Frontend lint | `cd frontend && npm run lint` |
| Frontend build | `cd frontend && npm run build` |

## Releasing

Only when Bibek asks for a release. Every commit and tag uses the 1.2 identity; X.Y.Z is
the new version.

1. **Bump.** On a branch from `origin/dev`, change the version in `backend/settings.py`
   (`APP_VERSION`), `desktop/src-tauri/Cargo.toml`, `desktop/src-tauri/tauri.conf.json`
   and the `unifiedsysmon-desktop` entry in `desktop/src-tauri/Cargo.lock`. Leave
   historical mentions ("2.2.1 and before") alone. Write
   `docs/release-notes/vX.Y.Z.md` from `git log` since the last release. Pull request,
   green CI, then `git push origin HEAD:dev`.
2. **main.** Check `git merge-base --is-ancestor origin/main origin/dev`, run the 1.2 and
   1.4 checks with `origin/main..origin/dev`, then `git push origin origin/dev:main`
   (never force). Wait for the docker-publish run on `main` to pass; it also moves
   `:latest`.
3. **Tag.**

   ```bash
   ID=$(git log -1 --author=BibekTripathy --format='%ae')
   git -c user.name=BibekTripathy -c user.email="$ID" -c tag.gpgsign=false \
     tag -a vX.Y.Z -m "unifiedSysMon X.Y.Z" origin/main
   git push origin vX.Y.Z
   ```

4. **Check the release.** Wait for `release.yml` and the tag's docker-publish run. The
   upload step does not fail on a missing file, so check the release has the `.deb`,
   `.rpm`, `.AppImage`, `.msi`, `-setup.exe`, `unifiedSysMon-linux` and
   `unifiedSysMon-windows.exe`, and that `ghcr.io/bibektripathy/unifiedsysmon:X.Y.Z` and
   `:latest` exist. Then `gh release edit vX.Y.Z --notes-file docs/release-notes/vX.Y.Z.md`.
   If a job fails, stop and report; never delete or move a tag.
5. **AUR.** `gh release download vX.Y.Z --pattern '*_amd64.deb'`, `sha256sum` it (it
   should match the asset's digest in `gh release view --json assets`). In
   `packaging/aur/PKGBUILD` set `pkgver`, `pkgrel=1` and `sha256sums`, then
   `makepkg --printsrcinfo > .SRCINFO`. Pull request, green CI, fast-forward `dev`.
   Copy both files to `~/unifiedsysmon-bin` (the AUR clone) and commit there; Bibek
   pushes to the AUR.
