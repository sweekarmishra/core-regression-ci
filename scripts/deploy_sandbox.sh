#!/usr/bin/env bash
# Start the core sandbox and wait for it to become healthy.
# Env: IMAGE_TAG, CORE_PORT (default 18080), COMPOSE_PROJECT_NAME, MOCK_INJECT_FAULT
set -euo pipefail
cd "$(dirname "$0")/.."
export CORE_PORT="${CORE_PORT:-18080}"
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-core-ci-local}"
export IMAGE_TAG="${IMAGE_TAG:-dev}"

docker compose up -d --build --wait --wait-timeout 90
echo "Core sandbox up: project=${COMPOSE_PROJECT_NAME} image_tag=${IMAGE_TAG} port=${CORE_PORT}"
