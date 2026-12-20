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
