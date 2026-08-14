#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
APP_ENGINE_SERVICE="${APP_ENGINE_SERVICE:-default}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_platform_settings.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
command -v gcloud >/dev/null 2>&1 || { echo "gcloud is required." >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 2; }

eval "$(python3 scripts/app_engine_config.py shell-env --project "$PROJECT_ID" --service "$APP_ENGINE_SERVICE")"
if [[ "${CURRENT_APP_ENGINE_DEPLOYED:-false}" != "true" ]]; then
  echo "No App Engine deployment was found. Run ./deploy.sh $PROJECT_ID first." >&2
  exit 2
fi

read -r -p "Administrator email(s), comma or semicolon separated [${ADMIN_EMAILS:-}]: " ADMIN_EMAILS_VALUE
read -r -p "Monthly assessments per identity [${MONTHLY_ASSESSMENT_QUOTA:-20}]: " ASSESSMENT_QUOTA
read -r -p "Monthly text consultations per identity [${MONTHLY_CONSULT_QUOTA:-250}]: " CONSULT_QUOTA
read -r -p "Monthly realtime sessions per identity [${MONTHLY_REALTIME_SESSION_QUOTA:-40}]: " REALTIME_QUOTA
read -r -p "Daily global AI-operation ceiling [${DAILY_GLOBAL_AI_OPERATION_LIMIT:-2000}]: " GLOBAL_LIMIT
read -r -p "Minimum members before organization aggregates appear [${MINIMUM_ORG_AGGREGATE_MEMBERS:-3}]: " AGGREGATE_MINIMUM
read -r -p "App Engine maximum instances [${MAX_INSTANCES:-3}]: " MAX_INSTANCES_VALUE

ADMIN_EMAILS_VALUE="${ADMIN_EMAILS_VALUE:-${ADMIN_EMAILS:-}}"
ADMIN_EMAILS_VALUE="${ADMIN_EMAILS_VALUE//,/;}"
ASSESSMENT_QUOTA="${ASSESSMENT_QUOTA:-${MONTHLY_ASSESSMENT_QUOTA:-20}}"
CONSULT_QUOTA="${CONSULT_QUOTA:-${MONTHLY_CONSULT_QUOTA:-250}}"
REALTIME_QUOTA="${REALTIME_QUOTA:-${MONTHLY_REALTIME_SESSION_QUOTA:-40}}"
GLOBAL_LIMIT="${GLOBAL_LIMIT:-${DAILY_GLOBAL_AI_OPERATION_LIMIT:-2000}}"
AGGREGATE_MINIMUM="${AGGREGATE_MINIMUM:-${MINIMUM_ORG_AGGREGATE_MEMBERS:-3}}"
MAX_INSTANCES_VALUE="${MAX_INSTANCES_VALUE:-${MAX_INSTANCES:-3}}"

for value in "$ASSESSMENT_QUOTA" "$CONSULT_QUOTA" "$REALTIME_QUOTA" "$GLOBAL_LIMIT" "$AGGREGATE_MINIMUM" "$MAX_INSTANCES_VALUE"; do
  [[ "$value" =~ ^[0-9]+$ ]] || { echo "All quota and scaling values must be non-negative integers." >&2; exit 2; }
done
(( AGGREGATE_MINIMUM >= 2 )) || { echo "The organization aggregate minimum must be at least 2." >&2; exit 2; }
(( MAX_INSTANCES_VALUE >= 1 )) || { echo "App Engine maximum instances must be at least 1." >&2; exit 2; }

RUN_RELEASE_CHECKS=false \
ADMIN_EMAILS="$ADMIN_EMAILS_VALUE" \
MONTHLY_ASSESSMENT_QUOTA="$ASSESSMENT_QUOTA" \
MONTHLY_CONSULT_QUOTA="$CONSULT_QUOTA" \
MONTHLY_REALTIME_SESSION_QUOTA="$REALTIME_QUOTA" \
DAILY_GLOBAL_AI_OPERATION_LIMIT="$GLOBAL_LIMIT" \
MINIMUM_ORG_AGGREGATE_MEMBERS="$AGGREGATE_MINIMUM" \
MAX_INSTANCES="$MAX_INSTANCES_VALUE" \
./deploy.sh "$PROJECT_ID"
