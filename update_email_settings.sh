#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
APP_ENGINE_SERVICE="${APP_ENGINE_SERVICE:-default}"
SMTP_SECRET_NAME="${SMTP_SECRET_NAME:-ai-advantage-smtp-password}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_email_settings.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
for command in gcloud python3; do
  command -v "$command" >/dev/null 2>&1 || { echo "$command is required." >&2; exit 2; }
done

eval "$(python3 scripts/app_engine_config.py shell-env --project "$PROJECT_ID" --service "$APP_ENGINE_SERVICE")"
if [[ "${CURRENT_APP_ENGINE_DEPLOYED:-false}" != "true" ]]; then
  echo "No App Engine deployment was found. Run ./deploy.sh $PROJECT_ID first." >&2
  exit 2
fi

read -r -p "SMTP host [${SMTP_HOST:-smtp.gmail.com}]: " SMTP_HOST_VALUE
SMTP_HOST_VALUE="${SMTP_HOST_VALUE:-${SMTP_HOST:-smtp.gmail.com}}"
read -r -p "SMTP port [${SMTP_PORT:-587}]: " SMTP_PORT_VALUE
SMTP_PORT_VALUE="${SMTP_PORT_VALUE:-${SMTP_PORT:-587}}"
read -r -p "SMTP username/Gmail address [${SMTP_USERNAME:-}]: " SMTP_USERNAME_VALUE
SMTP_USERNAME_VALUE="${SMTP_USERNAME_VALUE:-${SMTP_USERNAME:-}}"
read -r -s -p "SMTP app password (press Enter to reuse the current Secret Manager value): " SMTP_PASSWORD_VALUE
printf '\n'
DEFAULT_FROM="${EMAIL_FROM:-WorkWise-X <${SMTP_USERNAME_VALUE}>}"
read -r -p "From address [${DEFAULT_FROM}]: " EMAIL_FROM_VALUE
EMAIL_FROM_VALUE="${EMAIL_FROM_VALUE:-$DEFAULT_FROM}"
read -r -p "Require verified email before protected platform actions? [$( [[ "${REQUIRE_EMAIL_VERIFICATION:-false}" == "true" ]] && echo Y || echo N )/$( [[ "${REQUIRE_EMAIL_VERIFICATION:-false}" == "true" ]] && echo n || echo y )]: " REQUIRE_VALUE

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

REQUIRE_EMAIL_VERIFICATION="${REQUIRE_EMAIL_VERIFICATION:-false}"
case "${REQUIRE_VALUE,,}" in
  y|yes) REQUIRE_EMAIL_VERIFICATION=true ;;
  n|no) REQUIRE_EMAIL_VERIFICATION=false ;;
esac

RUN_RELEASE_CHECKS=false \
EMAIL_DELIVERY_MODE=smtp \
SMTP_HOST="$SMTP_HOST_VALUE" \
SMTP_PORT="$SMTP_PORT_VALUE" \
SMTP_USERNAME="$SMTP_USERNAME_VALUE" \
EMAIL_FROM="$EMAIL_FROM_VALUE" \
REQUIRE_EMAIL_VERIFICATION="$REQUIRE_EMAIL_VERIFICATION" \
./deploy.sh "$PROJECT_ID"
