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
