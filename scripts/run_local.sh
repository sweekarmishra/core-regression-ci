#!/usr/bin/env bash
# Run the whole pipeline on this machine without Jenkins (same scripts, same order).
# Usage: scripts/run_local.sh [image-tag]     e.g. MOCK_INJECT_FAULT=1 scripts/run_local.sh bad
set -uo pipefail
cd "$(dirname "$0")/.."
export IMAGE_TAG="${1:-dev}"
export COMPOSE_PROJECT_NAME="core-ci-local"
export BUILD_NUMBER="${BUILD_NUMBER:-local}"
rm -rf artifacts && mkdir -p artifacts
trap 'scripts/teardown.sh' EXIT

scripts/bootstrap.sh              || exit 2
scripts/deploy_sandbox.sh         || exit 2
scripts/run_regression.sh;          reg_rc=$?
scripts/collect_logs.sh           || true
.venv/bin/python -m tools.log_parser artifacts/core.log --out artifacts/findings.json; log_rc=$?
.venv/bin/python -m tools.rtm_report \
  --robot-output artifacts/robot/output.xml --requirements config/requirements.yaml \
  --findings artifacts/findings.json --html artifacts/dashboard.html --json artifacts/rtm.json \
  --build "$BUILD_NUMBER" --image-tag "$IMAGE_TAG"; rtm_rc=$?
echo "regression=$reg_rc logparse=$log_rc signoff=$rtm_rc  ->  artifacts/dashboard.html"
exit "$rtm_rc"
