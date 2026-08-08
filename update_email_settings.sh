#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ai-advantage-runtime}"
SMTP_SECRET_NAME="${SMTP_SECRET_NAME:-ai-advantage-smtp-password}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_email_settings.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
for command in gcloud curl python3; do
  command -v "$command" >/dev/null 2>&1 || { echo "$command is required." >&2; exit 2; }
done

gcloud run services describe "$SERVICE_NAME" --project "$PROJECT_ID" --region "$REGION" >/dev/null

read -r -p "SMTP host [smtp.gmail.com]: " SMTP_HOST_VALUE
SMTP_HOST_VALUE="${SMTP_HOST_VALUE:-smtp.gmail.com}"
read -r -p "SMTP port [587]: " SMTP_PORT_VALUE
SMTP_PORT_VALUE="${SMTP_PORT_VALUE:-587}"
read -r -p "SMTP username/Gmail address: " SMTP_USERNAME_VALUE
read -r -s -p "SMTP app password (press Enter to reuse the current Secret Manager value): " SMTP_PASSWORD_VALUE
printf '\n'
read -r -p "From address [WorkWise-X <${SMTP_USERNAME_VALUE}>]: " EMAIL_FROM_VALUE
EMAIL_FROM_VALUE="${EMAIL_FROM_VALUE:-WorkWise-X <${SMTP_USERNAME_VALUE}>}"
read -r -p "Require verified email before protected platform actions? [y/N]: " REQUIRE_VALUE

if [[ -z "$SMTP_USERNAME_VALUE" ]]; then
  echo "SMTP username is required." >&2
  exit 2
fi
if ! [[ "$SMTP_PORT_VALUE" =~ ^[0-9]+$ ]] || (( SMTP_PORT_VALUE < 1 || SMTP_PORT_VALUE > 65535 )); then
  echo "SMTP port must be between 1 and 65535." >&2
  exit 2
fi
if [[ "$EMAIL_FROM_VALUE" == *,* ]]; then
  echo "The From value cannot contain a comma in this helper." >&2
  exit 2
fi
if [[ "$SMTP_HOST_VALUE" == "smtp.gmail.com" ]]; then
  SMTP_PASSWORD_VALUE="${SMTP_PASSWORD_VALUE//[[:space:]]/}"
fi

if [[ -n "$SMTP_PASSWORD_VALUE" ]]; then
  if gcloud secrets describe "$SMTP_SECRET_NAME" --project "$PROJECT_ID" >/dev/null 2>&1; then
    printf '%s' "$SMTP_PASSWORD_VALUE" | gcloud secrets versions add "$SMTP_SECRET_NAME" --data-file=- --project "$PROJECT_ID" --quiet
  else
    printf '%s' "$SMTP_PASSWORD_VALUE" | gcloud secrets create "$SMTP_SECRET_NAME" --replication-policy=automatic --data-file=- --project "$PROJECT_ID" --quiet
  fi
  unset SMTP_PASSWORD_VALUE
elif ! gcloud secrets versions list "$SMTP_SECRET_NAME" \
  --project "$PROJECT_ID" \
  --filter='state=ENABLED' \
  --limit=1 \
  --format='value(name)' 2>/dev/null | grep -q .; then
  echo "No SMTP password was supplied and no enabled Secret Manager value exists." >&2
  exit 2
fi

SMTP_SECRET_VERSION="$(gcloud secrets versions list "$SMTP_SECRET_NAME" \
  --project "$PROJECT_ID" \
  --filter='state=ENABLED' \
  --sort-by='~createTime' \
  --limit=1 \
  --format='value(name)')"
SMTP_SECRET_VERSION="$(basename "$SMTP_SECRET_VERSION")"
[[ -n "$SMTP_SECRET_VERSION" ]] || { echo "The SMTP secret has no enabled version." >&2; exit 1; }

SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud secrets add-iam-policy-binding "$SMTP_SECRET_NAME" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" \
  --project "$PROJECT_ID" \
  --quiet >/dev/null

REQUIRE_EMAIL_VERIFICATION=false
case "${REQUIRE_VALUE,,}" in y|yes) REQUIRE_EMAIL_VERIFICATION=true ;; esac

gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars="EMAIL_DELIVERY_MODE=smtp,SMTP_HOST=${SMTP_HOST_VALUE},SMTP_PORT=${SMTP_PORT_VALUE},SMTP_USERNAME=${SMTP_USERNAME_VALUE},EMAIL_FROM=${EMAIL_FROM_VALUE},SMTP_STARTTLS=true,REQUIRE_EMAIL_VERIFICATION=${REQUIRE_EMAIL_VERIFICATION}" \
  --update-secrets="SMTP_PASSWORD=${SMTP_SECRET_NAME}:${SMTP_SECRET_VERSION}" \
  --quiet

SERVICE_URL="$(gcloud run services describe "$SERVICE_NAME" --project "$PROJECT_ID" --region "$REGION" --format='value(status.url)')"
for attempt in $(seq 1 18); do
  HEALTH="$(curl -fsS --max-time 20 "$SERVICE_URL/api/health" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"password_reset_enabled":true'* && "$HEALTH" == *'"email_delivery_mode":"smtp"'* ]]; then
    echo "$HEALTH" | python3 -m json.tool
    echo
    echo "SMTP password recovery is enabled. REQUIRE_EMAIL_VERIFICATION=${REQUIRE_EMAIL_VERIFICATION}."
    echo "Create or use a test account, select Forgot password, and confirm the email and one-time link work."
    exit 0
  fi
  sleep 5
done

echo "Cloud Run was updated, but the SMTP-ready health check did not pass." >&2
exit 1
