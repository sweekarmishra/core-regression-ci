#!/usr/bin/env bash
# Save the core container log to artifacts/core.log (call BEFORE teardown).
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-core-ci-local}"
mkdir -p artifacts
docker compose logs --no-color --no-log-prefix core > artifacts/core.log
wc -l artifacts/core.log
