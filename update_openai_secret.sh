#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SECRET_NAME="${OPENAI_SECRET_NAME:-ai-advantage-openai-key}"
APP_ENGINE_SERVICE="${APP_ENGINE_SERVICE:-default}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_openai_secret.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
command -v gcloud >/dev/null 2>&1 || { echo "gcloud is required." >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 2; }

eval "$(python3 scripts/app_engine_config.py shell-env --project "$PROJECT_ID" --service "$APP_ENGINE_SERVICE")"
if [[ "${CURRENT_APP_ENGINE_DEPLOYED:-false}" != "true" ]]; then
  echo "No App Engine deployment was found. Run ./deploy.sh $PROJECT_ID first." >&2
  exit 2
fi

read -r -s -p "New OpenAI API key: " KEY
printf '\n'
if [[ -z "$KEY" ]]; then
  echo "No key supplied; nothing changed." >&2
  exit 2
fi
if gcloud secrets describe "$SECRET_NAME" --project "$PROJECT_ID" >/dev/null 2>&1; then
  printf '%s' "$KEY" | gcloud secrets versions add "$SECRET_NAME" \
    --data-file=- --project "$PROJECT_ID" --quiet
else
  printf '%s' "$KEY" | gcloud secrets create "$SECRET_NAME" \
    --replication-policy=automatic --data-file=- --project "$PROJECT_ID" --quiet
fi
unset KEY

RUN_RELEASE_CHECKS=false ./deploy.sh "$PROJECT_ID"
