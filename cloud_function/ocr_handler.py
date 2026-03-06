"""Vision API OCR: upload temp PDF, run async OCR, collect results, cleanup."""

import json
import logging

from google.cloud import storage, vision

from config import TEMP_BUCKET, VISION_BATCH_SIZE, VISION_LANGUAGE_HINTS, VISION_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


class OCRHandler:
    def __init__(self):
        self.storage_client = storage.Client()
        self.vision_client = vision.ImageAnnotatorClient()
        self.bucket = self.storage_client.bucket(TEMP_BUCKET)
        self._input_blob_name = None
        self._output_prefix = None

    def upload_temp_pdf(self, notebook_name, pdf_bytes):
        """Upload PDF to temp bucket for Vision API processing."""
        self._input_blob_name = f"input/{notebook_name}.pdf"
        self._output_prefix = f"output/{notebook_name}/"

        blob = self.bucket.blob(self._input_blob_name)
        blob.upload_from_string(pdf_bytes, content_type="application/pdf")
        logger.info("Uploaded temp PDF: gs://%s/%s", TEMP_BUCKET, self._input_blob_name)
        return f"gs://{TEMP_BUCKET}/{self._input_blob_name}"

    def run_ocr(self):
        """Run async Vision API OCR on the uploaded PDF.

        Returns:
            dict: {page_number: text} mapping (1-indexed).
        """
        gcs_source = vision.GcsSource(
            uri=f"gs://{TEMP_BUCKET}/{self._input_blob_name}"
        )
        input_config = vision.InputConfig(
            gcs_source=gcs_source, mime_type="application/pdf"
        )

        gcs_destination = vision.GcsDestination(
            uri=f"gs://{TEMP_BUCKET}/{self._output_prefix}"
        )
        output_config = vision.OutputConfig(
            gcs_destination=gcs_destination, batch_size=VISION_BATCH_SIZE
        )

        feature = vision.Feature(type_=vision.Feature.Type.DOCUMENT_TEXT_DETECTION)
        image_context = vision.ImageContext(language_hints=VISION_LANGUAGE_HINTS)
        request = vision.AsyncAnnotateFileRequest(
            features=[feature],
            input_config=input_config,
            output_config=output_config,
            image_context=image_context,
        )

        logger.info("Starting Vision API OCR...")
        operation = self.vision_client.async_batch_annotate_files(requests=[request])
        operation.result(timeout=VISION_TIMEOUT_SECONDS)
        logger.info("OCR complete.")

        return self._collect_ocr_results()

    def _collect_ocr_results(self):
        """Parse OCR output JSON files from Cloud Storage.

        Returns:
            dict: {page_number: text} mapping (1-indexed).
        """
        pages = {}
        blobs = list(self.bucket.list_blobs(prefix=self._output_prefix))

        for blob in blobs:
            if not blob.name.endswith(".json"):
                continue
            content = json.loads(blob.download_as_text())
            for response in content.get("responses", []):
                page_num = response.get("context", {}).get("pageNumber", 0)
                annotation = response.get("fullTextAnnotation", {})
                text = annotation.get("text", "").strip()
                if text:
                    pages[page_num] = text

        logger.info("Collected OCR text from %d pages", len(pages))
        return pages

    def cleanup(self):
        """Delete temp input PDF and output JSONs from Cloud Storage."""
        deleted = 0
        if self._input_blob_name:
            blob = self.bucket.blob(self._input_blob_name)
            if blob.exists():
                blob.delete()
                deleted += 1

        if self._output_prefix:
            for blob in self.bucket.list_blobs(prefix=self._output_prefix):
                blob.delete()
                deleted += 1

        logger.info("Cleaned up %d temp files from gs://%s", deleted, TEMP_BUCKET)
