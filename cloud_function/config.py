import os
import re

PROJECT_ID = os.environ["GCP_PROJECT_ID"]
SECRET_ID = os.environ.get("SECRET_ID", "remarkable-sync-oauth")
TEMP_BUCKET = os.environ.get("TEMP_BUCKET", "remarkable-sync-temp")
REGION = os.environ.get("GCP_REGION", "us-central1")

DRIVE_FOLDER_ID = os.environ["DRIVE_FOLDER_ID"]

GMAIL_QUERY = 'subject:"Document from my reMarkable" has:attachment filename:pdf'
GMAIL_LABEL = "reMarkable/Processed"
SUBJECT_REGEX = re.compile(r"Document from my reMarkable:\s*(.+)")

VISION_BATCH_SIZE = 5
VISION_TIMEOUT_SECONDS = 600
VISION_LANGUAGE_HINTS = ["en"]

ANTHROPIC_SECRET_ID = os.environ.get("ANTHROPIC_SECRET_ID", "anthropic-api-key")
LLM_MODEL = "claude-haiku-4-5-20251001"
LLM_MAX_TOKENS = 4096

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.file",
]
