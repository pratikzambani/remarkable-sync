import re

PROJECT_ID = "remarkable-sync-488923"
SECRET_ID = "remarkable-sync-oauth"
TEMP_BUCKET = "remarkable-sync-temp"
REGION = "us-central1"

DRIVE_FOLDER_ID = "11z2YLXtaXZ9z1rNIuzRBl2ytkEpMwIfo"

GMAIL_QUERY = 'subject:"Document from my reMarkable" has:attachment filename:pdf'
GMAIL_LABEL = "reMarkable/Processed"
SUBJECT_REGEX = re.compile(r"Document from my reMarkable:\s*(.+)")

VISION_BATCH_SIZE = 5
VISION_TIMEOUT_SECONDS = 600

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.file",
]
