#!/usr/bin/env bash
# nicksonar test runner — hermetic: everything runs against a local
# HTTP server on 127.0.0.1, no external network is touched.
set -uo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 || { echo "FAIL: python3 not found"; exit 1; }

if ! "$PY" -m py_compile nicksonar; then
  echo "FAIL: nicksonar does not compile"
  exit 1
fi

out="$("$PY" -m unittest discover -s tests -p 'test_*.py' -v 2>&1)"
rc=$?

echo "$out" | tail -n 4
echo

passed="$(echo "$out" | grep -cE '\.\.\. ok$')"
failed="$(echo "$out" | grep -cE '\.\.\. (FAILED|FAIL|ERROR)$')"
echo "tests: $passed passed, $failed failed"

if [[ $rc -eq 0 && "$failed" -eq 0 ]]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL"
exit 1
