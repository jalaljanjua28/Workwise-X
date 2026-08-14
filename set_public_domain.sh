#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

DOMAIN="${1:-workwise-x.com}"
PROJECT_ID="${2:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
APP_ENGINE_SERVICE="${APP_ENGINE_SERVICE:-default}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./set_public_domain.sh workwise-x.com YOUR_PROJECT_ID" >&2
  exit 2
fi
if [[ "$DOMAIN" == *"://"* || "$DOMAIN" == */* || "$DOMAIN" == *" "* ]]; then
  echo "Provide only the hostname, for example: workwise-x.com" >&2
  exit 2
fi

command -v curl >/dev/null 2>&1 || { echo "curl is required." >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 2; }

eval "$(python3 scripts/app_engine_config.py shell-env --project "$PROJECT_ID" --service "$APP_ENGINE_SERVICE")"
if [[ "${CURRENT_APP_ENGINE_DEPLOYED:-false}" != "true" ]]; then
  echo "No App Engine deployment was found. Run ./deploy.sh $PROJECT_ID first." >&2
  exit 2
fi

PUBLIC_URL="https://${DOMAIN}"

curl -fsS --max-time 30 "${PUBLIC_URL}/api/health" >/dev/null || {
  echo "${PUBLIC_URL} is not healthy yet." >&2
  echo "Wait until the App Engine custom domain is mapped and serving traffic, then rerun this script." >&2
  exit 1
}

RUN_RELEASE_CHECKS=false \
PUBLIC_BASE_URL="$PUBLIC_URL" \
./deploy.sh "$PROJECT_ID"

for attempt in $(seq 1 18); do
  HEALTH="$(curl -fsS --max-time 30 "${PUBLIC_URL}/api/health" 2>/dev/null || true)"
  READY="$(curl -fsS --max-time 20 "${PUBLIC_URL}/readyz" 2>/dev/null || true)"
  PDF_STATUS="$(curl -sS --output /dev/null --write-out '%{http_code}' --max-time 20 "${PUBLIC_URL}/presentation.pdf" 2>/dev/null || true)"
  ROBOTS_STATUS="$(curl -sS --output /dev/null --write-out '%{http_code}' --max-time 20 "${PUBLIC_URL}/robots.txt" 2>/dev/null || true)"
  SITEMAP_STATUS="$(curl -sS --output /dev/null --write-out '%{http_code}' --max-time 20 "${PUBLIC_URL}/sitemap.xml" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"version":"3.0.4"'* && "$HEALTH" == *'"password_reset_enabled":true'* && "$HEALTH" == *'"public_base_url_configured":true'* && "$READY" == *'"ok":true'* && "$PDF_STATUS" == "200" && "$ROBOTS_STATUS" == "200" && "$SITEMAP_STATUS" == "200" ]]; then
    echo "Custom domain is healthy, presentation-ready and mapped to App Engine: ${PUBLIC_URL}"
    exit 0
  fi
  sleep 5
done

echo "App Engine was updated, but the final custom-domain checks did not pass." >&2
exit 1
