#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"
PUBLIC_DOMAIN="${PUBLIC_DOMAIN:-workwise-x.com}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./deploy_firebase_hosting.sh YOUR_GOOGLE_CLOUD_PROJECT_ID" >&2
  exit 2
fi
if [[ "$PUBLIC_DOMAIN" == *"://"* || "$PUBLIC_DOMAIN" == */* || "$PUBLIC_DOMAIN" == *" "* ]]; then
  echo "PUBLIC_DOMAIN must be a hostname, for example workwise-x.com." >&2
  exit 2
fi
for command in gcloud python3 curl; do
  command -v "$command" >/dev/null 2>&1 || { echo "Required command not found: $command" >&2; exit 2; }
done

if command -v firebase >/dev/null 2>&1; then
  FIREBASE=(firebase)
elif command -v npx >/dev/null 2>&1; then
  FIREBASE=(npx --yes firebase-tools@latest)
else
  echo "Firebase CLI is missing. Install firebase-tools or use Cloud Shell." >&2
  exit 2
fi

echo "Preparing Firebase Hosting for $PROJECT_ID..."
gcloud config set project "$PROJECT_ID" >/dev/null
gcloud run services describe "$SERVICE_NAME" --project="$PROJECT_ID" --region="$REGION" >/dev/null

python3 - "$SERVICE_NAME" "$REGION" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

service, region = sys.argv[1:]
config_path = Path("firebase.json")
config = json.loads(config_path.read_text(encoding="utf-8"))
run = config["hosting"]["rewrites"][0]["run"]
run["serviceId"] = service
run["region"] = region
config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
PY

if "${FIREBASE[@]}" projects:list --json 2>/dev/null | \
  PROJECT_ID="$PROJECT_ID" python3 -c '
import json, os, sys
try:
    payload = json.load(sys.stdin)
except Exception:
    raise SystemExit(1)
needle = os.environ["PROJECT_ID"]
def found(value):
    if isinstance(value, dict):
        return value.get("projectId") == needle or any(found(item) for item in value.values())
    if isinstance(value, list):
        return any(found(item) for item in value)
    return False
raise SystemExit(0 if found(payload) else 1)
'; then
  echo "Firebase is already enabled for $PROJECT_ID."
else
  echo "Adding Firebase resources to the existing Google Cloud project..."
  "${FIREBASE[@]}" projects:addfirebase "$PROJECT_ID" --non-interactive
fi

echo "Deploying the all-path Cloud Run rewrite to Firebase Hosting..."
"${FIREBASE[@]}" deploy --only hosting --project "$PROJECT_ID" --non-interactive

FIREBASE_URL="https://${PROJECT_ID}.web.app"
echo "Updating account and public-passport links to use $FIREBASE_URL until the custom domain is connected..."
gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars="PUBLIC_BASE_URL=${FIREBASE_URL},SESSION_COOKIE_NAME=__session,LEGACY_SESSION_COOKIE_NAME=ai_advantage_session,CSRF_COOKIE_NAME=ai_advantage_csrf" \
  --quiet >/dev/null

echo "Waiting for the Hosting rewrite and latest Cloud Run revision..."
for attempt in $(seq 1 24); do
  HEALTH="$(curl -fsS --max-time 20 "${FIREBASE_URL}/api/health" 2>/dev/null || true)"
  READY="$(curl -fsS --max-time 20 "${FIREBASE_URL}/readyz" 2>/dev/null || true)"
  PDF_STATUS="$(curl -sS --output /dev/null --write-out '%{http_code}' --max-time 20 "${FIREBASE_URL}/presentation.pdf" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"version":"3.0.4"'* && "$HEALTH" == *'"password_reset_enabled":true'* && "$HEALTH" == *'"presentation_pdf":true'* && "$READY" == *'"ok":true'* && "$PDF_STATUS" == "200" ]]; then
    break
  fi
  if [[ "$attempt" == "24" ]]; then
    echo "Firebase URL did not become healthy: ${FIREBASE_URL}" >&2
    exit 1
  fi
  sleep 5
done

python3 scripts/firebase_cookie_smoke.py "$FIREBASE_URL"

echo
echo "Firebase Hosting deployment complete: $FIREBASE_URL"
CUSTOM_URL="https://${PUBLIC_DOMAIN}"
if curl -fsS --max-time 20 "${CUSTOM_URL}/api/health" >/dev/null 2>&1; then
  echo "The custom domain is already responding; setting it as the canonical public origin..."
  ./set_public_domain.sh "$PUBLIC_DOMAIN" "$PROJECT_ID"
else
  echo "Add ${PUBLIC_DOMAIN} in Firebase Console > Hosting > Add custom domain."
  echo "Copy the exact Firebase DNS records into GoDaddy and wait for Connected status."
  echo "Then run: ./set_public_domain.sh ${PUBLIC_DOMAIN} ${PROJECT_ID}"
fi
