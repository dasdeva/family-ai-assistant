#!/usr/bin/env bash
# Deploy Family AI Agent to Cloud Functions (2nd gen).
# Usage: export PROJECT_ID=... TELEGRAM_BOT_TOKEN=... ALLOWED_TELEGRAM_USER_IDS=... && ./deploy.sh
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-}"
REGION="${REGION:-us-central1}"
FUNCTION_NAME="${FUNCTION_NAME:-family-agent}"
RUNTIME="${RUNTIME:-python311}"
# Comma-separated Telegram user IDs (numeric)
ALLOWED_TELEGRAM_USER_IDS="${ALLOWED_TELEGRAM_USER_IDS:-}"
GCS_CONTEXT_BUCKET="${GCS_CONTEXT_BUCKET:-family-context-bucket}"
GOOGLE_CALENDAR_ID="${GOOGLE_CALENDAR_ID:-primary}"
VERTEX_LOCATION="${VERTEX_LOCATION:-us-central1}"
GEMINI_MODEL_ID="${GEMINI_MODEL_ID:-gemini-1.5-flash-002}"
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Set PROJECT_ID to your GCP project id." >&2
  exit 1
fi
if [[ -z "${TELEGRAM_BOT_TOKEN}" ]]; then
  echo "Set TELEGRAM_BOT_TOKEN from @BotFather." >&2
  exit 1
fi
if [[ -z "${ALLOWED_TELEGRAM_USER_IDS}" ]]; then
  echo "Set ALLOWED_TELEGRAM_USER_IDS (comma-separated Telegram user ids)." >&2
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT_DIR}"

gcloud config set project "${PROJECT_ID}"

gcloud functions deploy "${FUNCTION_NAME}" \
  --gen2 \
  --runtime="${RUNTIME}" \
  --region="${REGION}" \
  --source="${ROOT_DIR}" \
  --entry-point=telegram_webhook \
  --trigger-http \
  --allow-unauthenticated \
  --set-env-vars="GCP_PROJECT=${PROJECT_ID},VERTEX_LOCATION=${VERTEX_LOCATION},GCS_CONTEXT_BUCKET=${GCS_CONTEXT_BUCKET},GOOGLE_CALENDAR_ID=${GOOGLE_CALENDAR_ID},GEMINI_MODEL_ID=${GEMINI_MODEL_ID},TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN},ALLOWED_TELEGRAM_USER_IDS=${ALLOWED_TELEGRAM_USER_IDS}"

echo "Deployed. Set Telegram webhook to the function URL (see gcloud functions describe ${FUNCTION_NAME})."
