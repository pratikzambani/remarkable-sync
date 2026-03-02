"""Google Drive operations: upload PDFs, create OCR Google Docs."""

import io
import logging

from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from config import DRIVE_FOLDER_ID

logger = logging.getLogger(__name__)


class DriveHandler:
    def __init__(self, credentials):
        self.service = build("drive", "v3", credentials=credentials)

    def _find_existing_file(self, name, mime_type=None):
        """Search for a file by name within the configured Drive folder.

        Args:
            name: Exact file name to search for.
            mime_type: Optional MIME type filter.

        Returns:
            File ID if found, None otherwise.
        """
        query = (
            f"name = '{name}' and '{DRIVE_FOLDER_ID}' in parents and trashed = false"
        )
        if mime_type:
            query += f" and mimeType = '{mime_type}'"

        results = self.service.files().list(
            q=query, spaces="drive", fields="files(id, name)"
        ).execute()
        files = results.get("files", [])

        if files:
            logger.info("Found existing file '%s' (ID: %s)", name, files[0]["id"])
            return files[0]["id"]
        return None

    def upload_pdf(self, notebook_name, pdf_bytes):
        """Upload or update a PDF in the Drive folder.

        If a PDF with the same name exists, it's updated in-place.
        """
        filename = f"{notebook_name}.pdf"
        media = MediaIoBaseUpload(
            io.BytesIO(pdf_bytes), mimetype="application/pdf", resumable=True
        )

        existing_id = self._find_existing_file(filename, "application/pdf")

        if existing_id:
            self.service.files().update(
                fileId=existing_id, media_body=media
            ).execute()
            logger.info("Updated existing PDF: %s", filename)
            return existing_id
        else:
            metadata = {
                "name": filename,
                "parents": [DRIVE_FOLDER_ID],
            }
            result = self.service.files().create(
                body=metadata, media_body=media, fields="id"
            ).execute()
            logger.info("Uploaded new PDF: %s (ID: %s)", filename, result["id"])
            return result["id"]

    def upload_ocr_doc(self, notebook_name, ocr_text):
        """Create or replace a Google Doc with OCR text.

        Deletes existing doc if present, then creates new one via
        plain text upload with MIME type conversion.
        """
        doc_name = f"{notebook_name} - OCR Text"

        existing_id = self._find_existing_file(
            doc_name, "application/vnd.google-apps.document"
        )
        if existing_id:
            self.service.files().delete(fileId=existing_id).execute()
            logger.info("Deleted old OCR doc: %s", doc_name)

        media = MediaIoBaseUpload(
            io.BytesIO(ocr_text.encode("utf-8")),
            mimetype="text/plain",
            resumable=True,
        )
        metadata = {
            "name": doc_name,
            "parents": [DRIVE_FOLDER_ID],
            "mimeType": "application/vnd.google-apps.document",
        }
        result = self.service.files().create(
            body=metadata, media_body=media, fields="id"
        ).execute()
        logger.info("Created OCR doc: %s (ID: %s)", doc_name, result["id"])
        return result["id"]
