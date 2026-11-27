#!/usr/bin/env bash
# Run the Robot regression suites against the sandbox. Exit code = number of failed tests.
# Env: CORE_PORT (default 18080), ROBOT_EXTRA (extra robot args, e.g. "--include smoke")
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p artifacts/robot
ROBOT="${ROBOT:-.venv/bin/robot}"
# shellcheck disable=SC2086
"$ROBOT" --outputdir artifacts/robot \
  --variable "CORE_URL:http://localhost:${CORE_PORT:-18080}" \
  --nostatusrc ${ROBOT_EXTRA:-} robot/tests
rc=$?
# --nostatusrc keeps robot's own exit code at 0 for test failures so a real crash
# (rc>0 from bad args/missing output) is distinguishable; failures are judged
# from output.xml by tools/rtm_report.py, the single source of truth.
if [ ! -s artifacts/robot/output.xml ]; then
  echo "Robot produced no output.xml (exit $rc)" >&2
  exit 2
fi
exit "$rc"
