#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

DOMAIN="${1:-workwise-x.com}"
PROJECT_ID="${2:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./set_public_domain.sh workwise-x.com YOUR_PROJECT_ID" >&2
  exit 2
fi
if [[ "$DOMAIN" == *"://"* || "$DOMAIN" == */* || "$DOMAIN" == *" "* ]]; then
  echo "Provide only the hostname, for example: workwise-x.com" >&2
  exit 2
fi

PUBLIC_URL="https://${DOMAIN}"

curl -fsS --max-time 30 "${PUBLIC_URL}/api/health" >/dev/null || {
  echo "${PUBLIC_URL} is not healthy yet." >&2
  echo "Wait until Firebase Hosting shows the domain as Connected, then rerun this script." >&2
  exit 1
}

gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars="PUBLIC_BASE_URL=${PUBLIC_URL},SESSION_COOKIE_NAME=__session,LEGACY_SESSION_COOKIE_NAME=ai_advantage_session,CSRF_COOKIE_NAME=ai_advantage_csrf" \
  --quiet >/dev/null

for attempt in $(seq 1 18); do
  HEALTH="$(curl -fsS --max-time 30 "${PUBLIC_URL}/api/health" 2>/dev/null || true)"
  READY="$(curl -fsS --max-time 20 "${PUBLIC_URL}/readyz" 2>/dev/null || true)"
  PDF_STATUS="$(curl -sS --output /dev/null --write-out '%{http_code}' --max-time 20 "${PUBLIC_URL}/presentation.pdf" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"version":"3.0.4"'* && "$HEALTH" == *'"password_reset_enabled":true'* && "$HEALTH" == *'"public_base_url_configured":true'* && "$READY" == *'"ok":true'* && "$PDF_STATUS" == "200" ]]; then
    python3 scripts/firebase_cookie_smoke.py "$PUBLIC_URL"
    echo "Custom domain is healthy, presentation-ready and Firebase-cookie safe: ${PUBLIC_URL}"
    exit 0
  fi
  sleep 5
done

echo "Cloud Run was updated, but the final custom-domain checks did not pass." >&2
exit 1
