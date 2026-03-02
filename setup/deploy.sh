#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../.env"

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID in .env}"
REGION="${GCP_REGION:-us-central1}"
DRIVE_FOLDER_ID="${DRIVE_FOLDER_ID:?Set DRIVE_FOLDER_ID in .env}"
FUNCTION_NAME="remarkable-sync"
TOPIC_NAME="remarkable-sync-trigger"
SERVICE_ACCOUNT="remarkable-sync-sa@${PROJECT_ID}.iam.gserviceaccount.com"
SCHEDULER_JOB="remarkable-sync-job"

echo "=== Deploying reMarkable Sync ==="

# Deploy Cloud Function (2nd gen)
echo "Deploying Cloud Function..."
gcloud functions deploy "${FUNCTION_NAME}" \
  --gen2 \
  --region="${REGION}" \
  --runtime=python312 \
  --source=cloud_function/ \
  --entry-point=process_remarkable_emails \
  --trigger-topic="${TOPIC_NAME}" \
  --timeout=540s \
  --memory=512Mi \
  --max-instances=1 \
  --service-account="${SERVICE_ACCOUNT}" \
  --project="${PROJECT_ID}" \
  --set-env-vars="GCP_PROJECT_ID=${PROJECT_ID},DRIVE_FOLDER_ID=${DRIVE_FOLDER_ID},GCP_REGION=${REGION}"

echo "Cloud Function deployed."

# Create or update Cloud Scheduler job (every 12 hours)
echo "Setting up Cloud Scheduler..."
if gcloud scheduler jobs describe "${SCHEDULER_JOB}" --location="${REGION}" --project="${PROJECT_ID}" &>/dev/null; then
  echo "Scheduler job already exists, updating..."
  gcloud scheduler jobs update pubsub "${SCHEDULER_JOB}" \
    --location="${REGION}" \
    --schedule="0 */12 * * *" \
    --topic="${TOPIC_NAME}" \
    --message-body="trigger" \
    --project="${PROJECT_ID}"
else
  echo "Creating scheduler job..."
  gcloud scheduler jobs create pubsub "${SCHEDULER_JOB}" \
    --location="${REGION}" \
    --schedule="0 */12 * * *" \
    --topic="${TOPIC_NAME}" \
    --message-body="trigger" \
    --project="${PROJECT_ID}"
fi

echo ""
echo "=== Deployment Complete ==="
echo "Function:  ${FUNCTION_NAME} (${REGION})"
echo "Scheduler: ${SCHEDULER_JOB} (every 12 hours)"
echo ""
echo "Test with:"
echo "  gcloud scheduler jobs run ${SCHEDULER_JOB} --location=${REGION}"
echo "  gcloud functions logs read ${FUNCTION_NAME} --region=${REGION} --limit=50"
