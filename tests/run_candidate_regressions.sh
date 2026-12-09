#!/usr/bin/env bash
# Called inside an isolated Linux network namespace with loopback enabled.
set -euo pipefail
candidate=.candidate-venv/bin/python
for test in tests/test_*.py tests/http_smoke_m1.py; do
  echo "RUN: $test"
  "$candidate" "$test"
done
