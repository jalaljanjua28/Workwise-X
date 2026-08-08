#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "$0")"

SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"
FIRESTORE_LOCATION="${FIRESTORE_LOCATION:-northamerica-northeast2}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ai-advantage-runtime}"
BUILD_SA_NAME="${BUILD_SA_NAME:-ai-advantage-build}"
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
CONCURRENCY="${CONCURRENCY:-40}"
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
require_positive_integer "CONCURRENCY" "$CONCURRENCY"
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
# gcloud's comma-delimited env flag cannot safely carry comma-separated email lists.
# V3 accepts semicolons as well, so normalize here.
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

echo "Deploying WorkWise-X V3.0.4"
echo "Project:        $PROJECT_ID"
echo "Region:         $REGION"
echo "Firestore:      $FIRESTORE_LOCATION"
echo "Service:        $SERVICE_NAME"
echo "Max instances:  $MAX_INSTANCES"
echo "Scheduler:      $SCHEDULER_LOCATION"
echo "Active account: $ACTIVE_ACCOUNT"

gcloud config set project "$PROJECT_ID" >/dev/null

echo "Enabling required Google Cloud APIs..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  firestore.googleapis.com \
  secretmanager.googleapis.com \
  iam.googleapis.com \
  logging.googleapis.com \
  cloudscheduler.googleapis.com \
  --project "$PROJECT_ID" --quiet

ensure_service_account "$RUNTIME_SA_NAME" "WorkWise-X runtime"
ensure_service_account "$BUILD_SA_NAME" "WorkWise-X source build"

RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
BUILD_SA_EMAIL="${BUILD_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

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
    printf '
'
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

echo "Granting least-privilege runtime and build roles..."
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/datastore.user" \
  --condition=None \
  --quiet >/dev/null

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${BUILD_SA_EMAIL}" \
  --role="roles/run.builder" \
  --condition=None \
  --quiet >/dev/null

for service_account in "$RUNTIME_SA_EMAIL" "$BUILD_SA_EMAIL"; do
  gcloud iam service-accounts add-iam-policy-binding "$service_account" \
    --member="$ACTIVE_MEMBER" \
    --role="roles/iam.serviceAccountUser" \
    --project "$PROJECT_ID" \
    --quiet >/dev/null
done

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

for secret_name in "$SESSION_SECRET_NAME" "$CRON_SECRET_NAME"; do
  gcloud secrets add-iam-policy-binding "$secret_name" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="roles/secretmanager.secretAccessor" \
    --project "$PROJECT_ID" \
    --quiet >/dev/null
done
if [[ "$EMAIL_DELIVERY_MODE" == "smtp" ]]; then
  gcloud secrets add-iam-policy-binding "$SMTP_SECRET_NAME" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="roles/secretmanager.secretAccessor" \
    --project "$PROJECT_ID" \
    --quiet >/dev/null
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

SECRET_MAPPINGS="SESSION_SECRET=${SESSION_SECRET_NAME}:${SESSION_SECRET_VERSION},CRON_SECRET=${CRON_SECRET_NAME}:${CRON_SECRET_VERSION}"
if [[ "$EMAIL_DELIVERY_MODE" == "smtp" ]]; then
  SECRET_MAPPINGS+=",SMTP_PASSWORD=${SMTP_SECRET_NAME}:${SMTP_SECRET_VERSION}"
fi
if [[ "$HAS_OPENAI_SECRET" == "true" ]]; then
  gcloud secrets add-iam-policy-binding "$OPENAI_SECRET_NAME" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="roles/secretmanager.secretAccessor" \
    --project "$PROJECT_ID" \
    --quiet >/dev/null
  SECRET_MAPPINGS+=",OPENAI_API_KEY=${OPENAI_SECRET_NAME}:${OPENAI_SECRET_VERSION}"
fi

ENV_VARS="ENVIRONMENT=production,STORAGE_BACKEND=firestore,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},SESSION_COOKIE_NAME=__session,LEGACY_SESSION_COOKIE_NAME=ai_advantage_session,CSRF_COOKIE_NAME=ai_advantage_csrf,AI_ENABLED=${HAS_OPENAI_SECRET},REALTIME_ENABLED=${HAS_OPENAI_SECRET},OPENAI_MODEL=${OPENAI_MODEL},OPENAI_REASONING_EFFORT=low,OPENAI_TIMEOUT_SECONDS=${OPENAI_TIMEOUT_SECONDS},OPENAI_MAX_RETRIES=${OPENAI_MAX_RETRIES},REALTIME_MODEL=${REALTIME_MODEL},REALTIME_VOICE=${REALTIME_VOICE},ENABLE_API_DOCS=false,LOG_LEVEL=INFO,ADMIN_EMAILS=${ADMIN_EMAILS_VALUE},EMAIL_DELIVERY_MODE=${EMAIL_DELIVERY_MODE},EMAIL_FROM=${EMAIL_FROM_VALUE},SMTP_HOST=${SMTP_HOST_VALUE},SMTP_PORT=${SMTP_PORT_VALUE},SMTP_USERNAME=${SMTP_USERNAME_VALUE},SMTP_STARTTLS=${SMTP_STARTTLS_VALUE},REQUIRE_EMAIL_VERIFICATION=${REQUIRE_EMAIL_VERIFICATION},MONTHLY_ASSESSMENT_QUOTA=${MONTHLY_ASSESSMENT_QUOTA},MONTHLY_CONSULT_QUOTA=${MONTHLY_CONSULT_QUOTA},MONTHLY_REALTIME_SESSION_QUOTA=${MONTHLY_REALTIME_SESSION_QUOTA},DAILY_GLOBAL_AI_OPERATION_LIMIT=${DAILY_GLOBAL_AI_OPERATION_LIMIT},MINIMUM_ORG_AGGREGATE_MEMBERS=${MINIMUM_ORG_AGGREGATE_MEMBERS},PUBLIC_PASSPORT_ENABLED=${PUBLIC_PASSPORT_ENABLED}"

echo "Building from the included Dockerfile and deploying to Cloud Run..."
gcloud run deploy "$SERVICE_NAME" \
  --source=. \
  --build-service-account="projects/${PROJECT_ID}/serviceAccounts/${BUILD_SA_EMAIL}" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --platform=managed \
  --allow-unauthenticated \
  --service-account="$RUNTIME_SA_EMAIL" \
  --execution-environment=gen2 \
  --port=8080 \
  --cpu=1 \
  --memory=1Gi \
  --concurrency="$CONCURRENCY" \
  --min-instances=0 \
  --max-instances="$MAX_INSTANCES" \
  --timeout=300 \
  --set-env-vars="$ENV_VARS" \
  --set-secrets="$SECRET_MAPPINGS" \
  --quiet

SERVICE_URL="$(gcloud run services describe "$SERVICE_NAME" --project "$PROJECT_ID" --region "$REGION" --format='value(status.url)')"

# Use the canonical service URL for verification, reset and public-passport links.
gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --update-env-vars="PUBLIC_BASE_URL=${SERVICE_URL}" \
  --quiet >/dev/null

if [[ "$ENABLE_SCHEDULER" == "true" ]]; then
  echo "Configuring the daily career-intelligence expiry job..."
  # Secret payload access is required only by the human/script creating the job.
  # Existing jobs keep working across redeployments because this secret is stable.
  if ! CRON_SECRET_VALUE="$(gcloud secrets versions access "$CRON_SECRET_VERSION" \
    --secret="$CRON_SECRET_NAME" --project="$PROJECT_ID" 2>/dev/null)"; then
    echo "Granting the active deployer access to the scheduler credential..."
    gcloud secrets add-iam-policy-binding "$CRON_SECRET_NAME" \
      --member="$ACTIVE_MEMBER" \
      --role="roles/secretmanager.secretAccessor" \
      --project="$PROJECT_ID" \
      --quiet >/dev/null
    CRON_SECRET_VALUE="$(gcloud secrets versions access "$CRON_SECRET_VERSION" \
      --secret="$CRON_SECRET_NAME" --project="$PROJECT_ID")"
  fi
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
      echo "Warning: Cloud Run is deployed, but the existing Scheduler job could not be updated." >&2
    fi
  else
    if ! gcloud scheduler jobs create http "$SCHEDULER_JOB_NAME" "${SCHEDULER_ARGS[@]}" \
      --headers="X-Cron-Secret=${CRON_SECRET_VALUE},Content-Type=application/json" >/dev/null; then
      echo "Warning: Cloud Run is deployed, but the Scheduler job could not be created." >&2
    fi
  fi
  unset CRON_SECRET_VALUE
fi

echo "Running health and platform checks..."
for attempt in 1 2 3 4 5 6; do
  HEALTH="$(curl --fail --silent --show-error "$SERVICE_URL/api/health" 2>/dev/null || true)"
  PLATFORM="$(curl --fail --silent --show-error "$SERVICE_URL/api/platform" 2>/dev/null || true)"
  PDF_STATUS="$(curl --silent --output /dev/null --write-out '%{http_code}' "$SERVICE_URL/presentation.pdf" 2>/dev/null || true)"
  if [[ "$HEALTH" == *'"ok":true'* && "$HEALTH" == *'"version":"3.0.4"'* && "$HEALTH" == *'"presentation_pdf":true'* && "$PLATFORM" == *'"modules"'* && "$PDF_STATUS" == "200" ]]; then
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
echo "gcloud run services logs read $SERVICE_NAME --region=$REGION --project=$PROJECT_ID --limit=100" >&2
exit 1
