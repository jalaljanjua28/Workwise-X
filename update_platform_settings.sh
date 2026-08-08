#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_ID="${1:-${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}}"
SERVICE_NAME="${SERVICE_NAME:-ai-advantage-navigator}"
REGION="${REGION:-northamerica-northeast2}"

if [[ -z "$PROJECT_ID" || "$PROJECT_ID" == "(unset)" ]]; then
  echo "Usage: ./update_platform_settings.sh YOUR_PROJECT_ID" >&2
  exit 2
fi
command -v gcloud >/dev/null 2>&1 || { echo "gcloud is required." >&2; exit 2; }

read -r -p "Administrator email(s), comma or semicolon separated: " ADMIN_EMAILS_VALUE
read -r -p "Monthly assessments per identity [20]: " ASSESSMENT_QUOTA
read -r -p "Monthly text consultations per identity [250]: " CONSULT_QUOTA
read -r -p "Monthly realtime sessions per identity [40]: " REALTIME_QUOTA
read -r -p "Daily global AI-operation ceiling [2000]: " GLOBAL_LIMIT
read -r -p "Minimum members before organization aggregates appear [3]: " AGGREGATE_MINIMUM
read -r -p "Cloud Run maximum instances [3]: " MAX_INSTANCES

ADMIN_EMAILS_VALUE="${ADMIN_EMAILS_VALUE//,/;}"
ASSESSMENT_QUOTA="${ASSESSMENT_QUOTA:-20}"
CONSULT_QUOTA="${CONSULT_QUOTA:-250}"
REALTIME_QUOTA="${REALTIME_QUOTA:-40}"
GLOBAL_LIMIT="${GLOBAL_LIMIT:-2000}"
AGGREGATE_MINIMUM="${AGGREGATE_MINIMUM:-3}"
MAX_INSTANCES="${MAX_INSTANCES:-3}"

for value in "$ASSESSMENT_QUOTA" "$CONSULT_QUOTA" "$REALTIME_QUOTA" "$GLOBAL_LIMIT" "$AGGREGATE_MINIMUM" "$MAX_INSTANCES"; do
  [[ "$value" =~ ^[0-9]+$ ]] || { echo "All quota and scaling values must be non-negative integers." >&2; exit 2; }
done
(( AGGREGATE_MINIMUM >= 2 )) || { echo "The organization aggregate minimum must be at least 2." >&2; exit 2; }
(( MAX_INSTANCES >= 1 )) || { echo "Cloud Run maximum instances must be at least 1." >&2; exit 2; }

gcloud run services update "$SERVICE_NAME" \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --max="$MAX_INSTANCES" \
  --update-env-vars="ADMIN_EMAILS=${ADMIN_EMAILS_VALUE},MONTHLY_ASSESSMENT_QUOTA=${ASSESSMENT_QUOTA},MONTHLY_CONSULT_QUOTA=${CONSULT_QUOTA},MONTHLY_REALTIME_SESSION_QUOTA=${REALTIME_QUOTA},DAILY_GLOBAL_AI_OPERATION_LIMIT=${GLOBAL_LIMIT},MINIMUM_ORG_AGGREGATE_MEMBERS=${AGGREGATE_MINIMUM}" \
  --quiet

echo "Platform governance, quota and scaling settings were updated in a new Cloud Run revision."
