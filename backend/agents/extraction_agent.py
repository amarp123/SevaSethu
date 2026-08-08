"""
SetuAI v2 — Agent 1: Extraction Agent

Pure-local extraction — NO external API calls.
Uses pdfplumber (already installed) for PDFs and
pypdfium2 (already installed via pdfplumber) for image-PDF rendering.

For photographed images (JPG/PNG) without Tesseract:
  → Returns empty with a clear "enter manually" message.

For digital PDFs (Aadhaar downloaded from uidai.gov.in):
  → Extracts 7–10 fields instantly, zero API cost.

Strategy:
  1. PDF  → pdfplumber text extraction + regex parsing
  2. Image (JPG/PNG) → try pypdfium2 render → pdfplumber → else ask manual
  3. Never call any external API
"""

from pathlib import Path
from typing import Optional
from loguru import logger


def run(image_path: str, user_id: Optional[int] = None) -> dict:
    """
    Run local-only extraction. No external API calls ever.
    """
    logger.info("[ExtractionAgent] Local-only extraction for user_id={}", user_id)

    path = Path(image_path)
    if not path.exists():
        return _empty_result(flags=["File not found on server"])

    try:
        from backend.agents.local_extractor import extract_from_file
        result = extract_from_file(str(path))
    except Exception as e:
        logger.error("[ExtractionAgent] Extractor error: {}", e)
        result = _empty_result(flags=[f"Extraction error: {str(e)[:100]}"])

    non_null = sum(1 for v in result.get("fields", {}).values() if v is not None)
    logger.info("[ExtractionAgent] Extracted {}/13 fields from {}", non_null, path.suffix)

    # Always return local result — UI handles empty gracefully with manual entry
    return result


def get_latest_for_user(user_id: int) -> dict:
    """Fetch most recent extraction result from SQLite for the orchestrator."""
    from backend.database import SessionLocal
    from backend.models import UserDocument

    with SessionLocal() as db:
        doc = (
            db.query(UserDocument)
            .filter(UserDocument.user_id == user_id)
            .filter(UserDocument.extraction_result.isnot(None))
            .order_by(UserDocument.uploaded_at.desc())
            .first()
        )
        if doc and doc.extraction_result:
            return doc.extraction_result

    return _empty_result(flags=["No documents uploaded — please upload a document first"])


def _empty_result(flags: list = None) -> dict:
    null_fields = {
        "full_name": None, "date_of_birth": None, "age": None,
        "gender": None, "address": None, "state": None, "id_number": None,
        "annual_income": None, "occupation": None, "caste_category": None,
        "land_ownership": None, "disability_status": None, "farmer_type": None,
    }
    return {
        "document_type": "unknown",
        "fields": null_fields,
        "confidence_scores": {k: 0.0 for k in null_fields},
        "flags": flags or [],
    }
