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
