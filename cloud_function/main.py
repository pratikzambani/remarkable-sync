"""reMarkable → Google Drive sync Cloud Function entry point."""

import json
import logging
import sys
import traceback

import functions_framework
from google.cloud import secretmanager
from google.oauth2.credentials import Credentials

from config import PROJECT_ID, SCOPES, SECRET_ID
from drive_handler import DriveHandler
from gmail_handler import GmailHandler
from llm_cleanup import clean_ocr_pages
from ocr_handler import OCRHandler

logging.basicConfig(level=logging.INFO, stream=sys.stdout, force=True)
logger = logging.getLogger(__name__)


def log(msg):
    print(msg, flush=True)


def get_oauth_credentials():
    """Fetch OAuth credentials from Secret Manager."""
    sm = secretmanager.SecretManagerServiceClient()
    name = f"projects/{PROJECT_ID}/secrets/{SECRET_ID}/versions/latest"
    response = sm.access_secret_version(request={"name": name})
    secret = json.loads(response.payload.data.decode("utf-8"))

    return Credentials(
        token=None,
        refresh_token=secret["refresh_token"],
        token_uri=secret["token_uri"],
        client_id=secret["client_id"],
        client_secret=secret["client_secret"],
        scopes=SCOPES,
    )


def format_ocr_text(pages):
    """Format OCR results into page-by-page text.

    Args:
        pages: dict of {page_number: text} (1-indexed).

    Returns:
        Formatted string with page headers.
    """
    if not pages:
        return "(No text detected)"

    lines = []
    for page_num in sorted(pages.keys()):
        lines.append(f"--- Page {page_num} ---")
        lines.append(pages[page_num])
        lines.append("")
    return "\n".join(lines)


@functions_framework.cloud_event
def process_remarkable_emails(cloud_event):
    """Cloud Function entry point triggered by Pub/Sub."""
    log("Starting reMarkable sync...")

    try:
        creds = get_oauth_credentials()
        log("OAuth credentials loaded.")
    except Exception:
        log(f"ERROR loading OAuth credentials: {traceback.format_exc()}")
        return

    gmail = GmailHandler(creds)
    drive = DriveHandler(creds)

    try:
        emails = gmail.find_unprocessed_emails()
    except Exception:
        log(f"ERROR searching Gmail: {traceback.format_exc()}")
        return

    if not emails:
        log("No unprocessed emails found.")
        return

    log(f"Found {len(emails)} unprocessed email(s).")
    processed = 0
    for email in emails:
        msg_id = email["id"]
        ocr = OCRHandler()
        try:
            notebook_name, pdf_bytes = gmail.get_email_attachment(msg_id)
            if not notebook_name:
                log(f"Skipping email {msg_id}: no valid attachment")
                continue

            log(f"Processing notebook: {notebook_name}")

            # OCR
            ocr.upload_temp_pdf(notebook_name, pdf_bytes)
            pages = ocr.run_ocr()
            log(f"OCR complete: {len(pages)} page(s)")

            # LLM post-processing
            pages = clean_ocr_pages(pages)
            ocr_text = format_ocr_text(pages)
            log(f"LLM cleanup complete for {len(pages)} page(s)")

            # Upload to Drive
            drive.upload_pdf(notebook_name, pdf_bytes)
            drive.upload_ocr_doc(notebook_name, ocr_text)
            log(f"Uploaded to Drive: {notebook_name}")

            # Mark as processed
            gmail.label_as_processed(msg_id)
            processed += 1
            log(f"Successfully processed: {notebook_name}")

        except Exception:
            log(f"ERROR processing email {msg_id}: {traceback.format_exc()}")
        finally:
            ocr.cleanup()

    log(f"Done. Processed {processed}/{len(emails)} emails.")
