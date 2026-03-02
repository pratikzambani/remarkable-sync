#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../.env"

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID in .env}"
REGION="${GCP_REGION:-us-central1}"
BUCKET_NAME="${TEMP_BUCKET:-remarkable-sync-temp}"
SERVICE_ACCOUNT="remarkable-sync-sa"
TOPIC_NAME="remarkable-sync-trigger"

echo "=== reMarkable Sync GCP Setup ==="

# Set project
echo "Setting project to ${PROJECT_ID}..."
gcloud config set project "${PROJECT_ID}"

# Enable required APIs
echo "Enabling APIs..."
APIS=(
  cloudfunctions.googleapis.com
  cloudscheduler.googleapis.com
  storage.googleapis.com
  vision.googleapis.com
  gmail.googleapis.com
  drive.googleapis.com
  secretmanager.googleapis.com
  cloudbuild.googleapis.com
  run.googleapis.com
  pubsub.googleapis.com
  eventarc.googleapis.com
)
for api in "${APIS[@]}"; do
  echo "  Enabling ${api}..."
  gcloud services enable "${api}"
done

# Create temp Cloud Storage bucket with 1-day auto-delete lifecycle
echo "Creating temp bucket gs://${BUCKET_NAME}..."
if ! gsutil ls "gs://${BUCKET_NAME}" &>/dev/null; then
  gsutil mb -l "${REGION}" "gs://${BUCKET_NAME}"
fi

echo "Setting 1-day lifecycle rule..."
cat > /tmp/lifecycle.json << 'LIFECYCLE'
{
  "rule": [
    {
      "action": {"type": "Delete"},
      "condition": {"age": 1}
    }
  ]
}
LIFECYCLE
gsutil lifecycle set /tmp/lifecycle.json "gs://${BUCKET_NAME}"
rm /tmp/lifecycle.json

# Create service account
echo "Creating service account ${SERVICE_ACCOUNT}..."
if ! gcloud iam service-accounts describe "${SERVICE_ACCOUNT}@${PROJECT_ID}.iam.gserviceaccount.com" &>/dev/null; then
  gcloud iam service-accounts create "${SERVICE_ACCOUNT}" \
    --display-name="reMarkable Sync Cloud Function SA"
fi

SA_EMAIL="${SERVICE_ACCOUNT}@${PROJECT_ID}.iam.gserviceaccount.com"

# Grant roles to service account
echo "Granting IAM roles..."
ROLES=(
  roles/secretmanager.secretAccessor
  roles/storage.objectAdmin
  roles/run.invoker
)
for role in "${ROLES[@]}"; do
  echo "  Granting ${role}..."
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="${role}" \
    --condition=None \
    --quiet
done

# Create Pub/Sub topic
echo "Creating Pub/Sub topic ${TOPIC_NAME}..."
if ! gcloud pubsub topics describe "${TOPIC_NAME}" &>/dev/null; then
  gcloud pubsub topics create "${TOPIC_NAME}"
fi

echo ""
echo "=== Setup Complete ==="
echo "Project:         ${PROJECT_ID}"
echo "Bucket:          gs://${BUCKET_NAME}"
echo "Service Account: ${SA_EMAIL}"
echo "Pub/Sub Topic:   ${TOPIC_NAME}"
echo ""
echo "Next steps:"
echo "  1. Create OAuth consent screen in Cloud Console"
echo "  2. Create OAuth client ID (Desktop app), download client_secret.json"
echo "  3. Run: python setup/auth_setup.py"
