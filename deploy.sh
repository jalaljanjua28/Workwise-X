#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

APP_ENGINE_SERVICE="${APP_ENGINE_SERVICE:-default}"
REGION="${REGION:-northamerica-northeast2}"
FIRESTORE_LOCATION="${FIRESTORE_LOCATION:-northamerica-northeast2}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ai-advantage-runtime}"
SESSION_SECRET_NAME="${SESSION_SECRET_NAME:-ai-advantage-session-secret}"
OPENAI_SECRET_NAME="${OPENAI_SECRET_NAME:-ai-advantage-openai-key}"
CRON_SECRET_NAME="${CRON_SECRET_NAME:-ai-advantage-cron-secret}"
SMTP_SECRET_NAME="${SMTP_SECRET_NAME:-ai-advantage-smtp-password}"
SCHEDULER_JOB_NAME="${SCHEDULER_JOB_NAME:-ai-advantage-intelligence-expiry}"
SCHEDULER_LOCATION="${SCHEDULER_LOCATION:-northamerica-northeast1}"
SCHEDULER_SCHEDULE="${SCHEDULER_SCHEDULE:-17 4 * * *}"
SCHEDULER_TIME_ZONE="${SCHEDULER_TIME_ZONE:-America/Toronto}"
ENABLE_SCHEDULER="${ENABLE_SCHEDULER:-true}"

OPENAI_MODEL="${OPENAI_MODEL:-gpt-5.6-luna}"
OPENAI_TIMEOUT_SECONDS="${OPENAI_TIMEOUT_SECONDS:-48}"
OPENAI_MAX_RETRIES="${OPENAI_MAX_RETRIES:-0}"
REALTIME_MODEL="${REALTIME_MODEL:-gpt-realtime-2.1-mini}"
REALTIME_VOICE="${REALTIME_VOICE:-marin}"
MAX_INSTANCES="${MAX_INSTANCES:-3}"
MONTHLY_ASSESSMENT_QUOTA="${MONTHLY_ASSESSMENT_QUOTA:-20}"
MONTHLY_CONSULT_QUOTA="${MONTHLY_CONSULT_QUOTA:-250}"
MONTHLY_REALTIME_SESSION_QUOTA="${MONTHLY_REALTIME_SESSION_QUOTA:-40}"
DAILY_GLOBAL_AI_OPERATION_LIMIT="${DAILY_GLOBAL_AI_OPERATION_LIMIT:-2000}"
MINIMUM_ORG_AGGREGATE_MEMBERS="${MINIMUM_ORG_AGGREGATE_MEMBERS:-3}"
PUBLIC_PASSPORT_ENABLED="${PUBLIC_PASSPORT_ENABLED:-true}"
EMAIL_DELIVERY_MODE="${EMAIL_DELIVERY_MODE:-smtp}"
REQUIRE_EMAIL_VERIFICATION="${REQUIRE_EMAIL_VERIFICATION:-false}"
SMTP_HOST_VALUE="${SMTP_HOST:-smtp.gmail.com}"
SMTP_PORT_VALUE="${SMTP_PORT:-587}"
SMTP_USERNAME_VALUE="${SMTP_USERNAME:-}"
SMTP_PASSWORD_VALUE="${SMTP_PASSWORD:-}"
SMTP_STARTTLS_VALUE="${SMTP_STARTTLS:-true}"
EMAIL_FROM_VALUE="${EMAIL_FROM:-}"
PUBLIC_BASE_URL_VALUE="${PUBLIC_BASE_URL:-}"
ROTATE_SMTP_PASSWORD="${ROTATE_SMTP_PASSWORD:-false}"
ADMIN_EMAILS_VALUE="${ADMIN_EMAILS:-}"

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-}}"
if [[ -z "$PROJECT_ID" ]]; then
  PROJECT_ID="$(gcloud config get-value project 2>/dev/null || true)"
fi
if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./deploy.sh YOUR_GOOGLE_CLOUD_PROJECT_ID" >&2
  exit 2
fi

for command in gcloud python3 curl; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required command not found: $command" >&2
    exit 2
  fi
done

if [[ "${RUN_RELEASE_CHECKS:-true}" == "true" ]]; then
  echo "Running WorkWise-X release checks before changing Google Cloud resources..."
  python3 -m compileall -q app
  python3 scripts/verify_package.py
fi

require_non_negative_integer() {
  local name="$1"
  local value="$2"
  [[ "$value" =~ ^[0-9]+$ ]] || {
    echo "$name must be a non-negative integer." >&2
    exit 2
  }
}

require_positive_integer() {
  local name="$1"
  local value="$2"
  require_non_negative_integer "$name" "$value"
  (( value >= 1 )) || {
    echo "$name must be at least 1." >&2
    exit 2
  }
}

require_boolean() {
  local name="$1"
  local value="$2"
  [[ "$value" == "true" || "$value" == "false" ]] || {
    echo "$name must be true or false." >&2
    exit 2
  }
}

require_positive_integer "MAX_INSTANCES" "$MAX_INSTANCES"
require_non_negative_integer "MONTHLY_ASSESSMENT_QUOTA" "$MONTHLY_ASSESSMENT_QUOTA"
require_non_negative_integer "MONTHLY_CONSULT_QUOTA" "$MONTHLY_CONSULT_QUOTA"
require_non_negative_integer "MONTHLY_REALTIME_SESSION_QUOTA" "$MONTHLY_REALTIME_SESSION_QUOTA"
require_non_negative_integer "DAILY_GLOBAL_AI_OPERATION_LIMIT" "$DAILY_GLOBAL_AI_OPERATION_LIMIT"
require_non_negative_integer "MINIMUM_ORG_AGGREGATE_MEMBERS" "$MINIMUM_ORG_AGGREGATE_MEMBERS"
(( MINIMUM_ORG_AGGREGATE_MEMBERS >= 2 )) || {
  echo "MINIMUM_ORG_AGGREGATE_MEMBERS must be at least 2." >&2
  exit 2
}
require_boolean "ENABLE_SCHEDULER" "$ENABLE_SCHEDULER"
require_boolean "PUBLIC_PASSPORT_ENABLED" "$PUBLIC_PASSPORT_ENABLED"
require_boolean "REQUIRE_EMAIL_VERIFICATION" "$REQUIRE_EMAIL_VERIFICATION"
require_boolean "SMTP_STARTTLS" "$SMTP_STARTTLS_VALUE"
require_boolean "ROTATE_SMTP_PASSWORD" "$ROTATE_SMTP_PASSWORD"
[[ "$EMAIL_DELIVERY_MODE" == "disabled" || "$EMAIL_DELIVERY_MODE" == "smtp" ]] || {
  echo "Public deployment supports EMAIL_DELIVERY_MODE=smtp or disabled. Console links are intentionally disabled in production." >&2
  exit 2
}
if [[ "$REQUIRE_EMAIL_VERIFICATION" == "true" && "$EMAIL_DELIVERY_MODE" != "smtp" ]]; then
  echo "REQUIRE_EMAIL_VERIFICATION=true requires EMAIL_DELIVERY_MODE=smtp." >&2
  exit 2
fi
if ! [[ "$SMTP_PORT_VALUE" =~ ^[0-9]+$ ]] || (( SMTP_PORT_VALUE < 1 || SMTP_PORT_VALUE > 65535 )); then
  echo "SMTP_PORT must be an integer between 1 and 65535." >&2
  exit 2
fi

ACTIVE_ACCOUNT="$(gcloud auth list --filter=status:ACTIVE --format='value(account)' | head -n 1)"
if [[ -z "$ACTIVE_ACCOUNT" ]]; then
  echo "No active gcloud account. Run: gcloud auth login" >&2
  exit 2
fi
if [[ "$ACTIVE_ACCOUNT" == *.gserviceaccount.com ]]; then
  ACTIVE_MEMBER="serviceAccount:${ACTIVE_ACCOUNT}"
else
  ACTIVE_MEMBER="user:${ACTIVE_ACCOUNT}"
fi

if [[ -z "$ADMIN_EMAILS_VALUE" && -t 0 ]]; then
  echo
  read -r -p "Platform administrator email (optional; press Enter to configure later): " ADMIN_EMAILS_VALUE
fi
ADMIN_EMAILS_VALUE="${ADMIN_EMAILS_VALUE//,/;}"

latest_enabled_secret_version() {
  local secret_name="$1"
  local version
  version="$(gcloud secrets versions list "$secret_name" \
    --project "$PROJECT_ID" \
    --filter='state=ENABLED' \
    --sort-by='~createTime' \
    --limit=1 \
    --format='value(name)' 2>/dev/null || true)"
  if [[ -n "$version" ]]; then
    basename "$version"
  fi
  return 0
}

ensure_service_account() {
  local name="$1"
  local display_name="$2"
  local email="${name}@${PROJECT_ID}.iam.gserviceaccount.com"
  if ! gcloud iam service-accounts describe "$email" --project "$PROJECT_ID" >/dev/null 2>&1; then
    gcloud iam service-accounts create "$name" \
      --display-name="$display_name" \
      --project "$PROJECT_ID" \
      --quiet
  fi
}

ensure_generated_secret() {
  local secret_name="$1"
  if ! gcloud secrets describe "$secret_name" --project "$PROJECT_ID" >/dev/null 2>&1; then
    python3 -c 'import secrets; print(secrets.token_urlsafe(64))' | \
      gcloud secrets create "$secret_name" \
        --replication-policy=automatic \
        --data-file=- \
        --project "$PROJECT_ID" \
        --quiet
  fi
  local version
  version="$(latest_enabled_secret_version "$secret_name")"
  if [[ -z "$version" ]]; then
    echo "Secret $secret_name has no enabled version." >&2
    exit 1
  fi
  printf '%s' "$version"
}

access_secret_value() {
  local secret_name="$1"
  local version="$2"
  local value
  if ! value="$(gcloud secrets versions access "$version" --secret="$secret_name" --project="$PROJECT_ID" 2>/dev/null)"; then
    gcloud secrets add-iam-policy-binding "$secret_name" \
      --member="$ACTIVE_MEMBER" \
      --role="roles/secretmanager.secretAccessor" \
      --project "$PROJECT_ID" \
      --quiet >/dev/null
    value="$(gcloud secrets versions access "$version" --secret="$secret_name" --project="$PROJECT_ID")"
  fi
  printf '%s' "$value"
}

echo "Deploying WorkWise-X V3.0.4"
echo "Project:        $PROJECT_ID"
echo "Region:         $REGION"
echo "Firestore:      $FIRESTORE_LOCATION"
echo "Service:        $APP_ENGINE_SERVICE"
echo "Max instances:  $MAX_INSTANCES"
echo "Scheduler:      $SCHEDULER_LOCATION"
echo "Active account: $ACTIVE_ACCOUNT"

gcloud config set project "$PROJECT_ID" >/dev/null

echo "Enabling required Google Cloud APIs..."
gcloud services enable \
  appengine.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  iam.googleapis.com \
  logging.googleapis.com \
  cloudscheduler.googleapis.com \
  --project "$PROJECT_ID" --quiet

if ! gcloud app describe --project "$PROJECT_ID" >/dev/null 2>&1; then
  echo "Creating the App Engine application in $REGION..."
  gcloud app create --project "$PROJECT_ID" --region "$REGION" --quiet
fi

DEFAULT_HOSTNAME="$(gcloud app describe --project "$PROJECT_ID" --format='value(defaultHostname)')"
SERVICE_URL="https://${DEFAULT_HOSTNAME}"
if [[ -z "$PUBLIC_BASE_URL_VALUE" ]]; then
  PUBLIC_BASE_URL_VALUE="$SERVICE_URL"
fi

ensure_service_account "$RUNTIME_SA_NAME" "WorkWise-X runtime"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

echo "Granting least-privilege runtime roles..."
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/datastore.user" \
  --condition=None \
  --quiet >/dev/null

gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA_EMAIL" \
  --member="$ACTIVE_MEMBER" \
  --role="roles/iam.serviceAccountUser" \
  --project "$PROJECT_ID" \
  --quiet >/dev/null

if ! gcloud firestore databases describe --database='(default)' --project "$PROJECT_ID" >/dev/null 2>&1; then
  echo "Creating the default Firestore Native database in $FIRESTORE_LOCATION..."
  gcloud firestore databases create \
    --database='(default)' \
    --location="$FIRESTORE_LOCATION" \
    --type=firestore-native \
    --project "$PROJECT_ID" \
    --quiet
else
  DATABASE_TYPE="$(gcloud firestore databases describe --database='(default)' --project "$PROJECT_ID" --format='value(type)')"
  DATABASE_LOCATION="$(gcloud firestore databases describe --database='(default)' --project "$PROJECT_ID" --format='value(locationId)')"
  if [[ "$DATABASE_TYPE" != "FIRESTORE_NATIVE" ]]; then
    echo "The default database exists but is not Firestore Native (type: $DATABASE_TYPE)." >&2
    echo "Use a project with a Firestore Native default database or migrate before deployment." >&2
    exit 1
  fi
  echo "Using the existing Firestore Native database in ${DATABASE_LOCATION:-its configured location}."
fi

SESSION_SECRET_VERSION="$(ensure_generated_secret "$SESSION_SECRET_NAME")"
CRON_SECRET_VERSION="$(ensure_generated_secret "$CRON_SECRET_NAME")"

SMTP_SECRET_VERSION=""
if [[ "$EMAIL_DELIVERY_MODE" == "smtp" ]]; then
  if [[ -z "$SMTP_USERNAME_VALUE" && -t 0 ]]; then
    echo
    read -r -p "Gmail/SMTP account used to send password-reset email: " SMTP_USERNAME_VALUE
  fi
  if [[ -z "$SMTP_USERNAME_VALUE" ]]; then
    echo "SMTP_USERNAME is required when EMAIL_DELIVERY_MODE=smtp." >&2
    echo "For Gmail, use the full Gmail address and a Google App Password." >&2
    exit 2
  fi
  if [[ -z "$EMAIL_FROM_VALUE" ]]; then
    EMAIL_FROM_VALUE="WorkWise-X <${SMTP_USERNAME_VALUE}>"
  fi
  if [[ "$EMAIL_FROM_VALUE" == *,* ]]; then
    echo "EMAIL_FROM cannot contain a comma in this deployment helper." >&2
    exit 2
  fi

  EXISTING_SMTP_SECRET_VERSION="$(latest_enabled_secret_version "$SMTP_SECRET_NAME")"
  if [[ -z "$SMTP_PASSWORD_VALUE" && ( -z "$EXISTING_SMTP_SECRET_VERSION" || "$ROTATE_SMTP_PASSWORD" == "true" ) && -t 0 ]]; then
    read -r -s -p "SMTP app password (Gmail: 16-character Google App Password): " SMTP_PASSWORD_VALUE
    printf '\n'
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
    unset SMTP_PASSWORD_VALUE SMTP_PASSWORD || true
  elif [[ -z "$EXISTING_SMTP_SECRET_VERSION" ]]; then
    echo "No SMTP password was supplied and Secret Manager has no enabled $SMTP_SECRET_NAME version." >&2
    exit 2
  fi
  SMTP_SECRET_VERSION="$(latest_enabled_secret_version "$SMTP_SECRET_NAME")"
  [[ -n "$SMTP_SECRET_VERSION" ]] || { echo "The SMTP secret has no enabled version." >&2; exit 1; }
fi

HAS_OPENAI_SECRET=false
OPENAI_SECRET_VERSION=""
if gcloud secrets describe "$OPENAI_SECRET_NAME" --project "$PROJECT_ID" >/dev/null 2>&1; then
  OPENAI_SECRET_VERSION="$(latest_enabled_secret_version "$OPENAI_SECRET_NAME")"
  if [[ -n "$OPENAI_SECRET_VERSION" ]]; then
    HAS_OPENAI_SECRET=true
    echo "Using existing OpenAI key from Secret Manager version $OPENAI_SECRET_VERSION."
  fi
fi

if [[ "$HAS_OPENAI_SECRET" != "true" ]]; then
  OPENAI_VALUE="${OPENAI_API_KEY:-}"
  if [[ -z "$OPENAI_VALUE" && -t 0 ]]; then
    echo
    read -r -s -p "OpenAI API key (leave blank for built-in, no-API planning mode): " OPENAI_VALUE
    echo
  fi
  if [[ -n "$OPENAI_VALUE" ]]; then
    if gcloud secrets describe "$OPENAI_SECRET_NAME" --project "$PROJECT_ID" >/dev/null 2>&1; then
      printf '%s' "$OPENAI_VALUE" | gcloud secrets versions add "$OPENAI_SECRET_NAME" --data-file=- --project "$PROJECT_ID" --quiet
    else
      printf '%s' "$OPENAI_VALUE" | gcloud secrets create "$OPENAI_SECRET_NAME" --replication-policy=automatic --data-file=- --project "$PROJECT_ID" --quiet
    fi
    unset OPENAI_VALUE OPENAI_API_KEY || true
    OPENAI_SECRET_VERSION="$(latest_enabled_secret_version "$OPENAI_SECRET_NAME")"
    [[ -z "$OPENAI_SECRET_VERSION" ]] && { echo "The OpenAI secret has no enabled version." >&2; exit 1; }
    HAS_OPENAI_SECRET=true
  else
    echo "No OpenAI key supplied. All deterministic reports and platform modules remain available; live model analysis and realtime voice are disabled."
  fi
fi

if [[ -z "$EMAIL_FROM_VALUE" ]]; then
  EMAIL_FROM_VALUE="WorkWise-X <no-reply@example.com>"
fi

SESSION_SECRET_VALUE="$(access_secret_value "$SESSION_SECRET_NAME" "$SESSION_SECRET_VERSION")"
CRON_SECRET_VALUE="$(access_secret_value "$CRON_SECRET_NAME" "$CRON_SECRET_VERSION")"
SMTP_PASSWORD_SECRET_VALUE=""
if [[ "$EMAIL_DELIVERY_MODE" == "smtp" ]]; then
  SMTP_PASSWORD_SECRET_VALUE="$(access_secret_value "$SMTP_SECRET_NAME" "$SMTP_SECRET_VERSION")"
fi
OPENAI_SECRET_VALUE=""
if [[ "$HAS_OPENAI_SECRET" == "true" ]]; then
  OPENAI_SECRET_VALUE="$(access_secret_value "$OPENAI_SECRET_NAME" "$OPENAI_SECRET_VERSION")"
fi

ENV_JSON_FILE="$(mktemp)"
APP_YAML_FILE="$(mktemp --suffix=.yaml)"
cleanup() {
  rm -f "$ENV_JSON_FILE" "$APP_YAML_FILE"
}
trap cleanup EXIT

export PROJECT_ID
export PUBLIC_BASE_URL_VALUE
export SESSION_SECRET_VALUE
export CRON_SECRET_VALUE
export SMTP_PASSWORD_SECRET_VALUE
export OPENAI_SECRET_VALUE
export HAS_OPENAI_SECRET
export ADMIN_EMAILS_VALUE
export EMAIL_DELIVERY_MODE
export EMAIL_FROM_VALUE
export SMTP_HOST_VALUE
export SMTP_PORT_VALUE
export SMTP_USERNAME_VALUE
export SMTP_STARTTLS_VALUE
export REQUIRE_EMAIL_VERIFICATION
export MONTHLY_ASSESSMENT_QUOTA
export MONTHLY_CONSULT_QUOTA
export MONTHLY_REALTIME_SESSION_QUOTA
export DAILY_GLOBAL_AI_OPERATION_LIMIT
export MINIMUM_ORG_AGGREGATE_MEMBERS
export PUBLIC_PASSPORT_ENABLED
export OPENAI_MODEL
export OPENAI_TIMEOUT_SECONDS
export OPENAI_MAX_RETRIES
export REALTIME_MODEL
export REALTIME_VOICE

python3 - "$ENV_JSON_FILE" <<'PY'
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

payload = {
    "ENVIRONMENT": "production",
    "STORAGE_BACKEND": "firestore",
    "GOOGLE_CLOUD_PROJECT": os.environ["PROJECT_ID"],
    "SESSION_COOKIE_NAME": "__session",
    "LEGACY_SESSION_COOKIE_NAME": "ai_advantage_session",
    "CSRF_COOKIE_NAME": "ai_advantage_csrf",
    "SESSION_SECRET": os.environ["SESSION_SECRET_VALUE"],
    "CRON_SECRET": os.environ["CRON_SECRET_VALUE"],
    "AI_ENABLED": "true" if os.environ["HAS_OPENAI_SECRET"] == "true" else "false",
    "REALTIME_ENABLED": "true" if os.environ["HAS_OPENAI_SECRET"] == "true" else "false",
    "OPENAI_MODEL": os.environ["OPENAI_MODEL"],
    "OPENAI_REASONING_EFFORT": "low",
    "OPENAI_TIMEOUT_SECONDS": os.environ["OPENAI_TIMEOUT_SECONDS"],
    "OPENAI_MAX_RETRIES": os.environ["OPENAI_MAX_RETRIES"],
    "REALTIME_MODEL": os.environ["REALTIME_MODEL"],
    "REALTIME_VOICE": os.environ["REALTIME_VOICE"],
    "ENABLE_API_DOCS": "false",
    "LOG_LEVEL": "INFO",
    "ADMIN_EMAILS": os.environ["ADMIN_EMAILS_VALUE"],
    "EMAIL_DELIVERY_MODE": os.environ["EMAIL_DELIVERY_MODE"],
    "EMAIL_FROM": os.environ["EMAIL_FROM_VALUE"],
    "SMTP_HOST": os.environ["SMTP_HOST_VALUE"],
    "SMTP_PORT": os.environ["SMTP_PORT_VALUE"],
    "SMTP_USERNAME": os.environ["SMTP_USERNAME_VALUE"],
    "SMTP_STARTTLS": os.environ["SMTP_STARTTLS_VALUE"],
    "REQUIRE_EMAIL_VERIFICATION": os.environ["REQUIRE_EMAIL_VERIFICATION"],
    "MONTHLY_ASSESSMENT_QUOTA": os.environ["MONTHLY_ASSESSMENT_QUOTA"],
    "MONTHLY_CONSULT_QUOTA": os.environ["MONTHLY_CONSULT_QUOTA"],
    "MONTHLY_REALTIME_SESSION_QUOTA": os.environ["MONTHLY_REALTIME_SESSION_QUOTA"],
    "DAILY_GLOBAL_AI_OPERATION_LIMIT": os.environ["DAILY_GLOBAL_AI_OPERATION_LIMIT"],
    "MINIMUM_ORG_AGGREGATE_MEMBERS": os.environ["MINIMUM_ORG_AGGREGATE_MEMBERS"],
    "PUBLIC_PASSPORT_ENABLED": os.environ["PUBLIC_PASSPORT_ENABLED"],
    "PUBLIC_BASE_URL": os.environ["PUBLIC_BASE_URL_VALUE"],
}
if os.environ["SMTP_PASSWORD_SECRET_VALUE"]:
    payload["SMTP_PASSWORD"] = os.environ["SMTP_PASSWORD_SECRET_VALUE"]
if os.environ["OPENAI_SECRET_VALUE"]:
    payload["OPENAI_API_KEY"] = os.environ["OPENAI_SECRET_VALUE"]
Path(sys.argv[1]).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
PY

python3 scripts/app_engine_config.py render \
  --output "$APP_YAML_FILE" \
  --service-account "$RUNTIME_SA_EMAIL" \
  --max-instances "$MAX_INSTANCES" \
  --env-json "$ENV_JSON_FILE"

echo "Deploying the generated App Engine configuration..."
gcloud app deploy "$APP_YAML_FILE" \
  --project="$PROJECT_ID" \
  --quiet

if [[ "$ENABLE_SCHEDULER" == "true" ]]; then
  echo "Configuring the daily career-intelligence expiry job..."
  SCHEDULER_ARGS=(
    --project="$PROJECT_ID"
    --location="$SCHEDULER_LOCATION"
    --schedule="$SCHEDULER_SCHEDULE"
    --time-zone="$SCHEDULER_TIME_ZONE"
    --uri="${SERVICE_URL}/api/cron/intelligence/expire"
    --http-method=POST
    --message-body='{}'
    --attempt-deadline=60s
    --max-retry-attempts=3
    --quiet
  )
  if gcloud scheduler jobs describe "$SCHEDULER_JOB_NAME" --project="$PROJECT_ID" --location="$SCHEDULER_LOCATION" >/dev/null 2>&1; then
    if ! gcloud scheduler jobs update http "$SCHEDULER_JOB_NAME" "${SCHEDULER_ARGS[@]}" \
      --update-headers="X-Cron-Secret=${CRON_SECRET_VALUE},Content-Type=application/json" >/dev/null; then
      echo "Warning: App Engine is deployed, but the existing Scheduler job could not be updated." >&2
    fi
  else
    if ! gcloud scheduler jobs create http "$SCHEDULER_JOB_NAME" "${SCHEDULER_ARGS[@]}" \
      --headers="X-Cron-Secret=${CRON_SECRET_VALUE},Content-Type=application/json" >/dev/null; then
      echo "Warning: App Engine is deployed, but the Scheduler job could not be created." >&2
    fi
  fi
fi

echo "Running health and platform checks..."
for attempt in 1 2 3 4 5 6; do
  HEALTH="$(curl --fail --silent --show-error "$SERVICE_URL/api/health" 2>/dev/null || true)"
  READY="$(curl --fail --silent --show-error "$SERVICE_URL/readyz" 2>/dev/null || true)"
  PLATFORM="$(curl --fail --silent --show-error "$SERVICE_URL/api/platform" 2>/dev/null || true)"
  PDF_STATUS="$(curl --silent --output /dev/null --write-out '%{http_code}' "$SERVICE_URL/presentation.pdf" 2>/dev/null || true)"
  ROBOTS_STATUS="$(curl --silent --output /dev/null --write-out '%{http_code}' "$SERVICE_URL/robots.txt" 2>/dev/null || true)"
  SITEMAP_STATUS="$(curl --silent --output /dev/null --write-out '%{http_code}' "$SERVICE_URL/sitemap.xml" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"ok":true'* && "$HEALTH" == *'"version":"3.0.4"'* && "$HEALTH" == *'"presentation_pdf":true'* && "$READY" == *'"ok":true'* && "$PLATFORM" == *'"modules"'* && "$PDF_STATUS" == "200" && "$ROBOTS_STATUS" == "200" && "$SITEMAP_STATUS" == "200" ]]; then
    if [[ "$EMAIL_DELIVERY_MODE" == "smtp" && "$HEALTH" != *'"password_reset_enabled":true'* ]]; then
      sleep $((attempt * 2))
      continue
    fi
    echo "$HEALTH"
    echo
    echo "Deployment complete: $SERVICE_URL"
    echo "Health endpoint:     $SERVICE_URL/api/health"
    echo "Readiness endpoint:  $SERVICE_URL/readyz"
    echo "Presentation PDF:    $SERVICE_URL/presentation.pdf"
    echo "Platform endpoint:   $SERVICE_URL/api/platform"
    if [[ -n "$ADMIN_EMAILS_VALUE" ]]; then
      echo "Administrator access: $ADMIN_EMAILS_VALUE"
    else
      echo "Administrator access is not assigned. Run update_platform_settings.sh to add ADMIN_EMAILS."
    fi
    if [[ "$EMAIL_DELIVERY_MODE" == "smtp" ]]; then
      echo "Password-reset email is enabled through ${SMTP_HOST_VALUE}."
      echo "Test Forgot password with an approved account before announcing the public launch."
    else
      echo "Account email delivery is disabled. Password recovery will not be available until SMTP is configured."
    fi
    if [[ "$HAS_OPENAI_SECRET" == "true" ]]; then
      echo "Live structured AI and realtime voice are enabled."
    else
      echo "Built-in planning mode is enabled. Add the OpenAI secret later to activate live AI and voice."
    fi
    exit 0
  fi
  sleep $((attempt * 2))
done

echo "Deployment finished, but the final checks did not pass." >&2
echo "Inspect logs with:" >&2
echo "gcloud app logs read --service=$APP_ENGINE_SERVICE --project=$PROJECT_ID --limit=100" >&2
exit 1
