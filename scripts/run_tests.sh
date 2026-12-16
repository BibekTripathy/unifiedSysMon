#!/usr/bin/env bash
# Runs every test suite in the repo and prints a summary table.
#
#   scripts/run_tests.sh                          run all suites
#   scripts/run_tests.sh backend frontend-lint    run only the named suites
#   PYTHON=/path/to/python scripts/run_tests.sh   pick the interpreter for the backend
#
# Suites: backend (pytest), frontend-tests (npm test), frontend-lint (npm run lint),
# frontend-build (npm run build). Every selected suite runs even if an earlier one
# fails. Exits 1 if any suite failed, 2 on an unknown suite name.
# frontend/node_modules is installed with `npm ci` only when it is missing.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
ALL_SUITES=(backend frontend-tests frontend-lint frontend-build)

if [ "$#" -eq 0 ]; then
    SUITES=("${ALL_SUITES[@]}")
else
    SUITES=("$@")
fi

for s in "${SUITES[@]}"; do
    case " ${ALL_SUITES[*]} " in
        *" $s "*) ;;
        *)
            echo "unknown suite: $s" >&2
            echo "usage: $(basename "$0") [suite ...]" >&2
            echo "suites: ${ALL_SUITES[*]}" >&2
            exit 2
            ;;
    esac
done

run_suite() {
    case "$1" in
        backend)        (cd "$ROOT/backend" && "$PYTHON" -m pytest) ;;
        frontend-tests) (cd "$ROOT/frontend" && npm test) ;;
        frontend-lint)  (cd "$ROOT/frontend" && npm run lint) ;;
        frontend-build) (cd "$ROOT/frontend" && npm run build) ;;
    esac
}

needs_frontend=0
for s in "${SUITES[@]}"; do
    case "$s" in frontend-*) needs_frontend=1 ;; esac
done
if [ "$needs_frontend" -eq 1 ] && [ ! -d "$ROOT/frontend/node_modules" ]; then
    echo "==> frontend/node_modules is missing, running npm ci"
    (cd "$ROOT/frontend" && npm ci) || echo "npm ci failed; frontend suites will likely fail"
fi

names=()
results=()
secs=()
overall=0

for s in "${SUITES[@]}"; do
    echo
    echo "==> $s"
    start=$SECONDS
    run_suite "$s"
    code=$?
    names+=("$s")
    secs+=("$((SECONDS - start))")
    if [ "$code" -eq 0 ]; then
        results+=(PASS)
    else
        results+=(FAIL)
        overall=1
    fi
done

echo
echo "==> Summary"
printf '%-16s %-6s %8s\n' SUITE RESULT SECONDS
printf '%-16s %-6s %8s\n' ---------------- ------ --------
for i in "${!names[@]}"; do
    printf '%-16s %-6s %8s\n' "${names[$i]}" "${results[$i]}" "${secs[$i]}"
done

if [ "$overall" -eq 0 ]; then
    echo "All suites passed."
else
    echo "One or more suites failed."
fi
exit "$overall"
