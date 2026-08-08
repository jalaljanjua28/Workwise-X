#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SECRET_NAME="${OPENAI_SECRET_NAME:-ai-advantage-openai-key}"
SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ai-advantage-runtime}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_openai_secret.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
for command in gcloud; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required command not found: $command" >&2
    exit 2
  fi
done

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

SECRET_VERSION="$(gcloud secrets versions list "$SECRET_NAME" \
  --project "$PROJECT_ID" \
  --filter='state=ENABLED' \
  --sort-by='~createTime' \
  --limit=1 \
  --format='value(name)')"
SECRET_VERSION="$(basename "$SECRET_VERSION")"
if [[ -z "$SECRET_VERSION" ]]; then
  echo "No enabled secret version was found." >&2
  exit 1
fi

SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "$SA_EMAIL" --project "$PROJECT_ID" >/dev/null 2>&1; then
  echo "Runtime service account not found: $SA_EMAIL" >&2
  echo "Run ./deploy.sh $PROJECT_ID first, or set RUNTIME_SA_NAME to the deployed account name." >&2
  exit 2
fi

gcloud secrets add-iam-policy-binding "$SECRET_NAME" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" \
  --project "$PROJECT_ID" \
  --quiet >/dev/null

gcloud run services update "$SERVICE_NAME" \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --update-secrets="OPENAI_API_KEY=${SECRET_NAME}:${SECRET_VERSION}" \
  --update-env-vars="AI_ENABLED=true,REALTIME_ENABLED=true" \
  --quiet

echo "OpenAI secret version ${SECRET_VERSION} is pinned to a new Cloud Run revision."
