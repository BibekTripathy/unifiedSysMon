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
