# reMarkable → Google Drive Sync with OCR

Automatically backs up handwritten reMarkable notebooks to Google Drive with full-text OCR. Bypasses the deprecated reMarkable cloud API entirely by using the tablet's built-in "Share via email" feature as the ingestion mechanism.

## Why This Exists

reMarkable charges $2.99/month for their Connect subscription, which provides cloud sync and searchability into handwritten notes. This project achieves the same thing — automatic backup with full-text search — for a fraction of the cost using Google Drive, a tool most users already use. Your handwritten notebooks become searchable Google Docs alongside the original PDFs, all in your own Drive.

## Architecture

```
reMarkable Tablet
       │
       │  "Share via email" (PDF attachment)
       ▼
   Gmail Inbox
       │
       │  Cloud Scheduler (every 12 hours)
       │  triggers via Pub/Sub
       ▼
┌─────────────────────────────────────────────┐
│           Cloud Function (Python 3.12)      │
│                                             │
│  1. Gmail API: find unprocessed emails      │
│  2. Extract PDF attachment                  │
│  3. Upload PDF to Cloud Storage (temp)      │
│  4. Vision API: OCR handwriting             │
│  5. Upload original PDF to Google Drive     │
│  6. Create Google Doc with OCR text         │
│  7. Label email as processed in Gmail       │
│  8. Clean up temp files                     │
└─────────────────────────────────────────────┘
       │
       ▼
   Google Drive
   ├── NotebookName.pdf          (original handwriting)
   └── NotebookName - OCR Text   (searchable Google Doc)
```

## End-to-End Flow

1. **User shares a notebook** from the reMarkable tablet via the built-in email feature. The tablet sends an email with subject `Document from my reMarkable: <NotebookName>` and a PDF attachment to the user's Gmail.

2. **Cloud Scheduler** fires every 12 hours (cron: `0 */12 * * *`), publishing a message to the `remarkable-sync-trigger` Pub/Sub topic.

3. **Cloud Function** is triggered by the Pub/Sub message and:
   - Loads OAuth credentials (refresh token, client ID/secret) from Secret Manager
   - Searches Gmail for emails matching `subject:"Document from my reMarkable" has:attachment filename:pdf` that don't have the `reMarkable/Processed` label
   - For each unprocessed email:
     - Parses the subject line to extract the notebook name
     - Downloads the PDF attachment via the Gmail attachments API
     - Uploads the PDF to a temp Cloud Storage bucket (`remarkable-sync-temp/input/`)
     - Runs Vision API `DOCUMENT_TEXT_DETECTION` (async batch) against the PDF
     - Collects OCR results from Cloud Storage output JSONs
     - Uploads the original PDF to the target Drive folder (updates in-place if it already exists)
     - Creates a Google Doc with the OCR text (deletes and recreates if it already exists)
     - Labels the email as `reMarkable/Processed` in Gmail
     - Cleans up all temp files from Cloud Storage

4. **On failure**, the email is not labeled, so it will be retried on the next scheduled run.

## Deduplication

- **Gmail**: The `reMarkable/Processed` label prevents reprocessing. If processing fails mid-way, no label is applied and the email is automatically retried next cycle.
- **Drive**: PDFs are updated in-place via `files().update()`. Google Docs are deleted and recreated. Re-sending the same notebook from the tablet creates a new email, which updates the existing Drive files to the latest version.

## GCP Services

| Service | Purpose |
|---------|---------|
| Cloud Functions (2nd gen) | Runs the sync logic |
| Cloud Scheduler | Triggers every 12 hours via Pub/Sub |
| Pub/Sub | Scheduler → Function trigger |
| Cloud Storage | Temp bucket for Vision API input/output (1-day auto-delete lifecycle) |
| Cloud Vision API | `DOCUMENT_TEXT_DETECTION` for handwriting OCR |
| Gmail API | Read emails, extract attachments, manage labels |
| Google Drive API | Upload PDFs and create Google Docs |
| Secret Manager | Stores OAuth refresh token + client credentials |

## Project Structure

```
remarkable-sync/
├── cloud_function/
│   ├── main.py              # Entry point, orchestration, OAuth credential loading
│   ├── config.py            # Constants (project ID, bucket, Drive folder, Gmail query)
│   ├── gmail_handler.py     # Gmail search, attachment extraction, label management
│   ├── ocr_handler.py       # Vision API async OCR, Cloud Storage temp file management
│   ├── drive_handler.py     # PDF upload/update, Google Doc creation/replacement
│   └── requirements.txt     # Python dependencies
├── setup/
│   ├── setup_gcp.sh         # One-time: enable APIs, create bucket/SA/topic
│   ├── auth_setup.py        # One-time: OAuth consent flow, stores creds in Secret Manager
│   └── deploy.sh            # Deploy Cloud Function + Cloud Scheduler
└── README.md
```

## Configuration

All constants live in `cloud_function/config.py`:

| Constant | Value | Description |
|----------|-------|-------------|
| `PROJECT_ID` | `remarkable-sync-488923` | GCP project |
| `TEMP_BUCKET` | `remarkable-sync-temp` | Temp storage for Vision API (1-day lifecycle) |
| `DRIVE_FOLDER_ID` | `11z2YLXtaXZ9z1rNIuzRBl2ytkEpMwIfo` | Target Google Drive folder |
| `GMAIL_QUERY` | `subject:"Document from my reMarkable" ...` | Gmail search filter |
| `GMAIL_LABEL` | `reMarkable/Processed` | Label applied after successful processing |
| `SUBJECT_REGEX` | `Document from my reMarkable:\s*(.+)` | Extracts notebook name from subject |

## Setup (from scratch)

### 1. GCP Infrastructure
```bash
bash setup/setup_gcp.sh
```
Creates the project resources: enables APIs, creates the temp bucket with lifecycle rules, service account with IAM roles, and Pub/Sub topic.

### 2. OAuth Credentials
1. Go to [Cloud Console → APIs & Services → OAuth consent screen](https://console.cloud.google.com/apis/credentials/consent)
2. Create an External consent screen, add scopes `gmail.modify` and `drive.file`, add yourself as a test user
3. Go to Credentials → Create OAuth client ID → Desktop app → Download JSON
4. Save as `client_secret.json` in the project root
5. Run:
```bash
python3 setup/auth_setup.py
```
This opens a browser for OAuth consent, then stores the refresh token in Secret Manager.

### 3. Deploy
```bash
bash setup/deploy.sh
```
Deploys the Cloud Function (gen2, 512Mi, max 1 instance, 540s timeout) and creates the Cloud Scheduler job.

## Operations

**Manual trigger:**
```bash
gcloud scheduler jobs run remarkable-sync-job --location=us-central1
```

**View logs:**
```bash
gcloud functions logs read remarkable-sync --region=us-central1 --limit=20
```

**Detailed logs (Cloud Logging):**
```bash
gcloud logging read 'resource.labels.service_name="remarkable-sync"' \
  --project=remarkable-sync-488923 --limit=20 \
  --format="table(timestamp, severity, textPayload)"
```

## Error Handling

- **Per-email isolation**: Each email is processed in its own try/except block. One failure doesn't block others.
- **Automatic retry**: Failed emails are not labeled, so they're picked up again on the next scheduled run.
- **OAuth auto-refresh**: The `google-auth` library handles token refresh automatically using the stored refresh token.
- **Temp file safety net**: The Cloud Storage bucket has a 1-day lifecycle rule — even if cleanup fails, files are auto-deleted.
- **Concurrency safety**: `--max-instances=1` on the Cloud Function prevents race conditions from overlapping runs.

## Cost

Estimated < $1/month for typical usage (a few notebooks per month). The major cost drivers are Vision API OCR calls and Cloud Function execution time. Cloud Scheduler and Pub/Sub are effectively free at this scale.
