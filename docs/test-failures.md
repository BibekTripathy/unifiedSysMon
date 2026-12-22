# Test failure log

Every failing test is logged here **before** any code changes (CLAUDE.md, rule 1.5).

Each entry has: date, milestone, test id, the command, the relevant error output (trimmed),
the root cause (investigated, not guessed), the planned fix, and a `Result:` line added
after the full suite has been rerun.

<!-- Template
## YYYY-MM-DD · Mx · tests/path::test_name

- **Command:** `...`
- **Error:**
  ```
  ...
  ```
- **Root cause:** ...
- **Planned fix:** ...
- **Result:** ...
-->

## 2026-12-16 · M2 · tests/m2/test_m2_plan.py::test_resolve_once_per_hostname

- **Command:** `cd backend && python -m pytest tests/m2/test_m2_plan.py -k resolve_once`
- **Error:** `assert ['a.local', 'a.local', 'b.local'] == ['a.local', 'b.local']`
- **Root cause:** `build_plan` called the resolver again for a hostname repeated in `targets` ("a.local b.local a.local"); the plan requires one call per hostname.
- **Planned fix:** remember resolved names within one `build_plan` call and reuse the answer.
- **Result:** Full backend suite (excluding test_m2_api.py, piece J) passes: 330 passed.

## 2026-12-20 · setup-code · tests/test_auth.py::test_first_account_can_register_without_login, conftest.py `logged_in_client`, tests/m1/test_m1_register_race.py

- **Command:** `cd backend && python -m pytest`
- **Error:** none yet. These frozen tests are changed on purpose, not because they failed.
- **Root cause:** Bibek decided in chat: "make setup code compulsory, change the test if needed, i dont want any race condition, and make code the only method for first account setup,admin should be creatable from the env". The first account on a fresh server now needs a one-time setup code (or an admin created from the environment), so a first registration without a code is no longer valid.
- **Change:** `tests/conftest.py` sets `UNIFIEDSYSMON_SETUP_CODE` (`SETUP_CODE = "TEST-ABCD"`), clears the other setup/admin variables, and `logged_in_client` sends `setup_code`. In `tests/test_auth.py` the `register()` helper sends the code by default and `test_first_account_can_register_without_login` is replaced by `test_first_account_needs_setup_code`; `test_register_gated_after_first_account` now sends the code on the second registration and still expects 401. `tests/m1/test_m1_register_race.py` sends the code in both posts and keeps `[200, 401]` and one account. New tests live in `tests/setup/` and `frontend/tests/setup-code.test.mjs`.
- **Result:** implemented; full backend suite: 415 passed, 1 warning.

## 2026-12-20 · setup-code · tests/setup/test_setup_code_strength.py (test_weak_env_code_is_replaced_by_generated_code, test_strong_env_codes_are_kept_unchanged, test_register_refused_when_configured_code_is_empty)

- **Command:** `cd backend && python -m pytest tests/setup/test_setup_code_strength.py`
- **Error:** `AttributeError: module 'settings' has no attribute 'choose_setup_code'`; and for `SETUP_CODE` of `"--"`, `""`, `" - "` a registration with an empty or `"--"` code returns 200 instead of 403.
- **Root cause:** a weak `UNIFIEDSYSMON_SETUP_CODE` such as `"--"` normalises to `""`, and a submitted empty code also normalises to `""`, so `compare_digest("", "")` passes and anyone can create the first account. `settings` accepted any non-empty env value and had no strength rule (`choose_setup_code` is missing).
- **Planned fix:** add `settings.normalise_setup_code` and `settings.choose_setup_code` (env code kept only if at least 8 characters remain after normalising, otherwise a generated one, with a flag so startup logs that it was ignored); `register_user` also refuses when either normalised code is empty.
- **Result:** full backend suite: 426 passed, 1 warning.

## 2026-12-20 · charts · frontend/tests/card-layout.test.mjs ("processes wider" block, line ~92)

- **Command:** `cd frontend && npm test`
- **Error:** none: the test passes, but only because the implementation departs from the plan.
  The spec (`resizeCard`) wraps either card once its new width exceeds `row - MIN_CARD_WIDTH`.
  The test calls `resizeCard(DEFAULT_LAYOUT, 'processes', 100, 0, 1200)`: the processes card
  starts at 788 px, so 888 px is past the 856 px limit and the spec says "wrap", while the test
  asserts `wrapped === false`.
- **Root cause:** the test's container width (1200) puts the default processes card within
  100 px of the wrap limit; the assertion contradicts the plan it was written from.
- **Current state:** the implementation uses `row - MIN_CARD_WIDTH` for the metrics card and
  `row` for the processes card, so the test passes. Side effect: when dragging the processes card
  wider, the metrics card stops at 320 px and nothing changes for the next ~320 px of drag
  until the processes card wraps (a dead zone). The test is not changed (rule 1.4); asked Bibek.
- **Planned fix:** Bibek's decision: either change the test (e.g. a smaller `dx`) and use the
  symmetric rule from the plan, or keep the current behaviour.
- **Result:** Bibek chose to change the test and use the symmetric rule (round 2, 2026-12-20). `card-layout.test.mjs` now uses a smaller `dx` for the "processes wider" check and asserts the same wrap rule for both cards.

## 2026-12-20 · charts (round 2) · frontend/tests/card-layout.test.mjs (authorised change)

- **Command:** `cd frontend && npm test`
- **Error:** none: this is an owner-approved change to a frozen test, not a failure.
- **Root cause:** Bibek (owner) decided in chat that each Overview card keeps its own height
  (only widths are linked), and answered "Yes, change both" to the question whether the frozen
  card-layout tests may be changed for per-card heights and to use one wrap rule for both cards.
- **Planned fix:** the layout shape becomes `{ metricsShare, metricsHeight, processesHeight, wrapped, top }`;
  `resizeCard` changes only the resized card's height; the wrap rule is symmetric
  (`newWidth > row - MIN_CARD_WIDTH`); `loadLayout` migrates a saved single `height` to both cards.
  The test file was updated to match before the implementation; new pure helpers are covered by the
  new file `frontend/tests/chart-views.test.mjs`.
- **Result:** `card-layout.test.mjs` and `chart-views.test.mjs` pass after b51807e (per-card heights, symmetric wrap) and a5837f6 (chart helpers); full frontend suite 8/8 files passed (merge b78c90e, rechecked at aa81e70).

## 2026-12-20 · charts (heatmap removed) · frontend/tests/chart-views.test.mjs (authorised change)

- **Command:** `cd frontend && npm test`
- **Error:** none: this is an owner-approved change to a frozen test, not a failure.
- **Root cause:** Bibek (owner) decided in chat: "remove heatmap, i feel its unnecessary and not user friendly".
- **Planned fix:** removed the `deriveCores`, `bucketCores` and `heatLevel` checks and their imports;
  `CHART_TYPES` is now `['area', 'line', 'bars', 'donuts']`; the `saveChartType(s, 'heatmap', ...)`
  round-trip now uses `'donuts'`. Added: a stored `'heatmap'` loads as `'area'`, and `saveChartType`
  ignores `'heatmap'` (writes nothing). The rest (constants, load/save edge cases, `donutDash`) is unchanged.
  The implementation (`heatmap.js`, `deriveCores`, the heatmap chart type) is removed afterwards.
- **Result:** heatmap code removed (`heatmap.js`, `CoreHeatmap.jsx`, `useElementSize.js`, `deriveCores`, the Heatmap button); full frontend suite 8/8 files passed.

## 2026-12-20 · audit-fixes-2 (netscan item 1 follow-up) · backend/tests/scanlimits/test_literal_host_limit.py

- **Command:** `cd backend && python -m pytest tests/scanlimits/test_literal_host_limit.py -q`
- **Error:** 3 failed, 2 passed. `test_literals_over_limit_fail_before_lookup_with_slow_name_last` and `..._slow_name_first` raise `LookupTimeout` after about 5 s instead of `ScanTooLarge`; `test_resolver_not_called_when_literals_exceed_limit` calls the resolver for `a.example.test` before raising `ScanTooLarge`.
- **Root cause:** `build_plan` expands every IP literal and CIDR in its first pass but only checks the total against `MAX_HOSTS` in the final assembly loop, after the hostname lookups. Literals over the limit therefore wait for DNS first.
- **Planned fix:** in the first pass keep a running set of distinct literal addresses and raise `ScanTooLarge` as soon as it exceeds `MAX_HOSTS`, before any lookup. Also clamp `lookup_deadline` to `MAX_LOOKUP_DEADLINE_SECONDS` inside `build_plan` so a direct call with `inf` cannot raise `OverflowError`.
- **Result:** all 5 tests in `test_literal_host_limit.py` pass after the fix; full backend suite 505 passed.

## 2026-12-22 · security audit (S19) · desktop token tests (authorised change)

- **Tests:** in `backend/tests/test_auth.py`, `backend/tests/security/test_non_ascii_token.py` and
  `backend/tests/security/test_logout.py`, the tests that use the desktop token.
- **Command:** `cd backend && python -m pytest`
- **Error:** none: this is an owner-approved change to frozen tests, not a failure.
- **Root cause:** these tests run in server mode and expect the desktop token to be accepted there.
  The audit (S19) recommended refusing it in server mode. Bibek (owner) was told that a frozen test
  expects the old behaviour and needs approval, and answered that the recommendations are fine and
  to go ahead. The question named `test_auth.py:164`; the other two files describe the same
  behaviour.
- **Planned fix:** each of these tests sets desktop mode first; every assertion stays as it was.
- **Result:** all three files pass after 484cd63; full backend suite 745 passed.

## 2026-12-22 · security audit (S21) · test harness fault found before hand-over

- **Tests:** `backend/tests/security/test_docs_setting.py::test_server_py_turns_the_docs_off[server]`
  and `[desktop]`.
- **Command:** `cd backend && python -m pytest tests/security/test_docs_setting.py` in a scratch copy of
  the backend with a throwaway implementation, run to check that the new tests can pass.
- **Error:** both failed: the documentation pages were still served after `server.main`.
- **Root cause:** a fault in the test. Its child script ran `import settings` at the top, before
  `server.main` had set the environment, so `settings` was already loaded with the wrong values.
- **Planned fix:** import `settings` inside `look()`, after the app has been started. The branch was
  not pushed or handed over, so the test author redid the commit; no assertion changes.
- **Result:** all 7 tests in the file pass after fc8267d; full backend suite 745 passed.
