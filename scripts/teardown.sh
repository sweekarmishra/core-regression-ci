#!/usr/bin/env bash
# Remove the sandbox. Idempotent - safe to call when nothing is running.
set -uo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-core-ci-local}"
docker compose down --volumes --remove-orphans || true
