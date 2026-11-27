#!/usr/bin/env bash
# Simulate "a new core image was built": call this from your image-build job or registry webhook.
# Usage: scripts/fire_webhook.sh <image-tag>
set -euo pipefail
tag="${1:?usage: fire_webhook.sh <image-tag>}"
JENKINS_URL="${JENKINS_URL:-http://localhost:8080}"
TOKEN="${JENKINS_HOOK_TOKEN:-core-regression}"
curl -fsS -X POST -H 'Content-Type: application/json' \
  -d "{\"image_tag\":\"${tag}\"}" \
  "${JENKINS_URL}/generic-webhook-trigger/invoke?token=${TOKEN}"
echo
