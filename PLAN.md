# reMarkable → Google Drive Sync with OCR

## Motivation

reMarkable charges $2.99/month for their Connect subscription to get cloud sync and searchability into handwritten notes. This project replaces that with a self-hosted solution at a fraction of the cost (<$1/month on GCP), using Google Drive — a tool most users already rely on for file storage. The result: original PDFs and searchable Google Docs in your own Drive, no subscription required.

## Context

Handwritten notes on a reMarkable tablet (v3.24+) need automatic cloud backup to Google Drive with text search. The old reMarkable REST APIs are deprecated and `rmapi` doesn't fit, so we bypass the reMarkable API entirely — using the tablet's built-in "Share via email" feature as the ingestion mechanism. The user emails a monthly notebook (e.g. "Jan2026") as a PDF to their Gmail, and a GCP Cloud Function processes it automatically.

## Architecture

```
reMarkable → "Share via email" → Gmail
                                   ↓
              Cloud Scheduler (every 12 hours) → Cloud Function (Python)
                                                     ↓
                                   1. Gmail API: find unprocessed emails
                                   2. Extract PDF attachment
                                   3. Upload PDF to Cloud Storage (temp)
                                   4. Vision API: OCR handwriting
                                   5. Upload original PDF to Google Drive
                                   6. Create Google Doc with OCR text
                                   7. Label email as processed in Gmail
                                   8. Clean up temp files
```

**Output in Drive** (folder ID `11z2YLXtaXZ9z1rNIuzRBl2ytkEpMwIfo`):
- `Jan2026.pdf` — original handwritten PDF
- `Jan2026 - OCR Text` — Google Doc with extracted text (searchable in Drive)

## GCP Services

| Service | Purpose |
|---------|---------|
| Cloud Functions (2nd gen) | Runs the sync logic |
| Cloud Scheduler | Triggers every 12 hours via Pub/Sub |
| **Target Drive folder** | `11z2YLXtaXZ9z1rNIuzRBl2ytkEpMwIfo` (configured in `config.py`) |
| Cloud Storage | Temp bucket for Vision API input/output |
| Cloud Vision API | `DOCUMENT_TEXT_DETECTION` for handwriting OCR |
| Gmail API | Read emails, extract attachments, manage labels |
| Google Drive API | Upload PDFs and create Google Docs |
| Secret Manager | Store OAuth refresh token |
| Pub/Sub | Scheduler → Function trigger |

**Estimated cost: <$1/month**

## Project Structure

```
remarkable-sync/
├── cloud_function/
│   ├── main.py              # Entry point + orchestration
│   ├── config.py            # Constants (project ID, bucket name, etc.)
│   ├── gmail_handler.py     # Gmail search, attachment extraction, labeling
│   ├── ocr_handler.py       # Vision API async OCR, Cloud Storage temp files
│   ├── drive_handler.py     # Drive folder mgmt, PDF upload, Google Doc creation
│   └── requirements.txt
├── setup/
│   ├── setup_gcp.sh         # Create project, enable APIs, create bucket/SA/topic
│   ├── auth_setup.py        # One-time OAuth consent flow (run locally)
│   └── deploy.sh            # Deploy function + scheduler
└── README.md
```

## Implementation Steps

### Step 1: `setup/setup_gcp.sh` — GCP infrastructure
- Create GCP project, link billing
- Enable all 8 APIs (functions, scheduler, storage, vision, gmail, drive, secretmanager, cloudbuild, run, pubsub)
- Create temp Cloud Storage bucket with 1-day auto-delete lifecycle rule
- Create service account with `roles/secretmanager.secretAccessor` and `roles/storage.objectAdmin`
- Create Pub/Sub topic `remarkable-sync-trigger`

### Step 2: OAuth credentials (manual + script)
- Create OAuth consent screen in Cloud Console (scopes: `gmail.modify`, `drive.file`)
- Create OAuth client ID (Desktop app type), download `client_secret.json`
- `setup/auth_setup.py`: runs locally, opens browser for consent, stores refresh token + client credentials in Secret Manager as a single JSON secret

### Step 3: `cloud_function/config.py` — Constants
- Project ID, secret ID, temp bucket name
- `DRIVE_FOLDER_ID = "11z2YLXtaXZ9z1rNIuzRBl2ytkEpMwIfo"` — target Google Drive folder (no folder creation needed)
- Gmail search query: `subject:"Document from my reMarkable" has:attachment filename:pdf`
- Gmail label name: `reMarkable/Processed`
- Subject regex: `r"Document from my reMarkable:\s*(.+)"` — extracts any notebook name dynamically (no assumption about naming convention)

### Step 4: `cloud_function/gmail_handler.py`
- `get_or_create_label()` — ensure the processed label exists
- `find_unprocessed_emails()` — Gmail search excluding already-labeled emails
- `get_email_attachment(msg_id)` — parse subject for notebook name, extract PDF via attachments API (base64url decode)
- `label_as_processed(msg_id, label_id)` — add label after success

### Step 5: `cloud_function/ocr_handler.py`
- `upload_temp_pdf()` — upload to `gs://remarkable-sync-temp/input/{name}.pdf`
- `run_ocr()` — Vision API `async_batch_annotate_files` with `DOCUMENT_TEXT_DETECTION`, `batch_size=5`, 600s timeout
- `_collect_ocr_results()` — parse output JSON files from Cloud Storage, return `{page_index: text}`
- `cleanup()` — delete input PDF and output JSONs from temp bucket

### Step 6: `cloud_function/drive_handler.py`
- `_find_existing_file(name)` — search by name within the configured folder ID
- `upload_pdf()` — if exists, `files().update()` to replace in-place; if new, `files().create()` with folder ID as parent
- `upload_ocr_doc()` — delete old Google Doc if exists, then create new one by uploading `text/plain` with mimeType conversion to `application/vnd.google-apps.document`
- No folder creation logic needed — uses pre-existing Drive folder ID from config

### Step 7: `cloud_function/main.py`
- `get_oauth_credentials()` — fetch from Secret Manager, construct `google.oauth2.credentials.Credentials`
- `process_remarkable_emails()` — Cloud Function entry point (`@functions_framework.cloud_event`)
- Per-email processing in try/except (one bad email doesn't block others)
- `format_ocr_text()` — page-by-page formatted text output
- Cleanup in `finally` block

### Step 8: `setup/deploy.sh`
- Deploy Cloud Function: `--gen2`, `--runtime=python312`, `--trigger-topic`, `--timeout=540s`, `--memory=512Mi`, `--max-instances=1`
- Create/verify Cloud Scheduler job: `0 */12 * * *`

## Deduplication Strategy

**Gmail level**: Custom label `reMarkable/Processed` marks emails as done. Search query excludes labeled emails. Failed processing = no label = auto-retry next run.

**Drive level**: Search by filename in target folder. PDF replaced via `files().update()`. Google Doc replaced via delete + create. Re-sending a notebook (new email) creates a new unprocessed email → Drive files get updated to latest version. Notebook name is extracted dynamically from the email subject — works with any naming convention, not just month/year.

## Error Handling

- Per-email try/except — one failure doesn't block others
- No label on failure → automatic retry next scheduled cycle
- OAuth auto-refresh via `google-auth` library (refresh token doesn't expire)
- Cloud Storage 1-day lifecycle rule as cleanup safety net
- `--max-instances=1` prevents concurrent execution race conditions

## Verification

1. Send test email from reMarkable (or manually create email with subject `Document from my reMarkable: TestNotebook` + PDF attachment)
2. Trigger: `gcloud scheduler jobs run remarkable-sync-job --location=us-central1`
3. Monitor: `gcloud functions logs read remarkable-sync --region=us-central1 --limit=50`
4. Verify in Gmail: email has `reMarkable/Processed` label
5. Verify in Drive: target folder contains `TestNotebook.pdf` + `TestNotebook - OCR Text` Google Doc
6. Verify dedup: re-send same notebook, trigger again, confirm only one copy in Drive (updated)
7. Verify Cloud Storage: temp bucket is empty after run
