"""Gmail operations: search emails, extract attachments, manage labels."""

import base64
import logging

from googleapiclient.discovery import build

from config import GMAIL_LABEL, GMAIL_QUERY, SUBJECT_REGEX

logger = logging.getLogger(__name__)


class GmailHandler:
    def __init__(self, credentials):
        self.service = build("gmail", "v1", credentials=credentials)
        self._label_id = None

    def get_or_create_label(self):
        """Ensure the processed label exists and return its ID."""
        results = self.service.users().labels().list(userId="me").execute()
        for label in results.get("labels", []):
            if label["name"] == GMAIL_LABEL:
                self._label_id = label["id"]
                return self._label_id

        label_body = {
            "name": GMAIL_LABEL,
            "labelListVisibility": "labelShow",
            "messageListVisibility": "show",
        }
        created = self.service.users().labels().create(
            userId="me", body=label_body
        ).execute()
        self._label_id = created["id"]
        logger.info("Created Gmail label: %s (ID: %s)", GMAIL_LABEL, self._label_id)
        return self._label_id

    def find_unprocessed_emails(self):
        """Find emails matching the reMarkable query that haven't been processed."""
        label_id = self.get_or_create_label()
        query = f"{GMAIL_QUERY} -label:{GMAIL_LABEL.replace('/', '-')}"

        messages = []
        page_token = None
        while True:
            result = self.service.users().messages().list(
                userId="me", q=query, pageToken=page_token
            ).execute()
            messages.extend(result.get("messages", []))
            page_token = result.get("nextPageToken")
            if not page_token:
                break

        logger.info("Found %d unprocessed reMarkable emails", len(messages))
        return messages

    def get_email_attachment(self, msg_id):
        """Extract notebook name and PDF data from an email.

        Returns:
            tuple: (notebook_name, pdf_bytes) or (None, None) if no match.
        """
        msg = self.service.users().messages().get(
            userId="me", id=msg_id, format="full"
        ).execute()

        # Extract subject
        headers = msg["payload"].get("headers", [])
        subject = next(
            (h["value"] for h in headers if h["name"].lower() == "subject"), ""
        )

        match = SUBJECT_REGEX.search(subject)
        if not match:
            logger.warning("Email %s subject doesn't match pattern: %s", msg_id, subject)
            return None, None

        notebook_name = match.group(1).strip()

        # Find PDF attachment
        parts = msg["payload"].get("parts", [])
        for part in parts:
            filename = part.get("filename", "")
            if filename.lower().endswith(".pdf"):
                attachment_id = part["body"].get("attachmentId")
                if attachment_id:
                    att = self.service.users().messages().attachments().get(
                        userId="me", messageId=msg_id, id=attachment_id
                    ).execute()
                    pdf_bytes = base64.urlsafe_b64decode(att["data"])
                    logger.info(
                        "Extracted PDF for '%s' (%d bytes)", notebook_name, len(pdf_bytes)
                    )
                    return notebook_name, pdf_bytes

        logger.warning("No PDF attachment found in email %s", msg_id)
        return None, None

    def label_as_processed(self, msg_id):
        """Add the processed label to an email."""
        label_id = self._label_id or self.get_or_create_label()
        self.service.users().messages().modify(
            userId="me",
            id=msg_id,
            body={"addLabelIds": [label_id]},
        ).execute()
        logger.info("Labeled email %s as processed", msg_id)
