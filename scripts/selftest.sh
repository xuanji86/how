#!/bin/sh
# Self-test for day-to-day changes: every checker against the trimmed run
# fixture (tests/fixtures/run-sample), the hook tests, and all unit tests.
# Finishes in seconds and calls no model. The real-model run is the
# pre-release smoke test in README.md; do not run it for routine changes.
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
status=0
for dir in skills/how/scripts hooks tests; do
  echo "== $dir"
  python3 -m unittest discover -s "$dir" -p 'test_*.py' || status=1
done
if [ "$status" -eq 0 ]; then echo "selftest: OK"; else echo "selftest: FAILED"; fi
exit "$status"
