"""LLM-based post-processing to clean up OCR text."""

import logging

import anthropic
from google.cloud import secretmanager

from config import ANTHROPIC_SECRET_ID, LLM_MAX_TOKENS, LLM_MODEL, PROJECT_ID

logger = logging.getLogger(__name__)

CLEANUP_PROMPT = """\
You are cleaning up OCR-extracted text from handwritten notes on a reMarkable tablet.

Common OCR error patterns to watch for:
- Characters that look alike are swapped (e.g. 0/O/o, l/I/1, rn/m, cl/d, vv/w)
- Words are split by false spaces or merged together
- Punctuation is misread or missing
- Short garbled sequences from stray pen marks or doodles — remove these
- Bullet points or list markers are mangled

Instructions:
- Use the surrounding context to infer the correct word when characters are ambiguous
- Reconstruct words and fix spacing to produce natural, readable English
- Fix punctuation and capitalization errors
- Remove obvious noise (random characters from stray marks, not real words)
- Preserve the original meaning — do NOT add, remove, or rephrase actual content
- Preserve line breaks, paragraph structure, and list formatting
- If a word is genuinely ambiguous even with context, keep the OCR version

Return ONLY the corrected text, nothing else."""


def _get_anthropic_key() -> str:
    """Fetch Anthropic API key from Secret Manager."""
    sm = secretmanager.SecretManagerServiceClient()
    name = f"projects/{PROJECT_ID}/secrets/{ANTHROPIC_SECRET_ID}/versions/latest"
    response = sm.access_secret_version(request={"name": name})
    return response.payload.data.decode("utf-8").strip()


def clean_ocr_pages(pages: dict[int, str]) -> dict[int, str]:
    """Clean OCR text for each page using an LLM.

    Args:
        pages: {page_number: raw_ocr_text} mapping.

    Returns:
        {page_number: cleaned_text} mapping.
    """
    if not pages:
        return pages

    try:
        api_key = _get_anthropic_key()
    except Exception:
        logger.exception("Failed to fetch Anthropic API key — skipping LLM cleanup")
        return pages

    client = anthropic.Anthropic(api_key=api_key)
    cleaned = {}

    for page_num, raw_text in sorted(pages.items()):
        try:
            response = client.messages.create(
                model=LLM_MODEL,
                max_tokens=LLM_MAX_TOKENS,
                messages=[{
                    "role": "user",
                    "content": f"{CLEANUP_PROMPT}\n\n--- OCR TEXT ---\n{raw_text}",
                }],
            )
            cleaned[page_num] = response.content[0].text
            logger.info("LLM cleanup done for page %d", page_num)
        except Exception:
            logger.exception("LLM cleanup failed for page %d — using raw OCR", page_num)
            cleaned[page_num] = raw_text

    return cleaned
