# TODO

## 1. Budget-based processing cutoff
- Track monthly GCP spend (Vision API, Cloud Functions, etc.)
- Define a configurable monthly budget threshold
- Before processing, check current spend against budget; skip processing if breached
- Send a notification/alert when budget is hit

## 2. Improve OCR / post-processing quality
- Evaluate Vision API settings (e.g. document hints, language hints) for better raw OCR
- Add post-processing step to clean up OCR text (fix common misrecognitions, spacing, punctuation)
- Consider an LLM-based pass to correct grammar and reconstruct coherent text
- Benchmark before/after quality on sample documents
