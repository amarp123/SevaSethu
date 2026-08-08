"""
SetuAI v2 — Ingestion Step 2: Clean and Chunk
Cleans raw scheme records, parses structured fields, and splits text into
per-section chunks for ChromaDB embedding.
Supports smartduketech/indian-government-schemes-2025 (4,693 schemes).
"""

import re
import json
import hashlib
from typing import Optional
from loguru import logger


COLUMN_MAP = {
    "name": "name",
    "Scheme Name": "name",
    "description": "description",
    "eligibility_text": "eligibility_criteria",
    "Eligibility Criteria": "eligibility_criteria",
    "benefits": "benefits",
    "Benefits": "benefits",
    "application_process": "application_process",
    "Application Process": "application_process",
    "documents_required": "documents_required",
    "official_url": "official_link",
    "apply_url": "official_link",
    "Official Link": "official_link",
    "category": "category",
    "state": "state",
    "department": "department",
    "ministry": "department",
}


def make_scheme_id(name: str, slug: Optional[str] = None) -> str:
    """Create a URL-safe, stable scheme identifier from slug or name."""
    if slug and isinstance(slug, str) and len(slug.strip()) > 2:
        return slug.lower().strip()
    slug_str = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if len(slug_str) > 60:
        suffix = hashlib.md5(name.encode()).hexdigest()[:6]
        slug_str = slug_str[:54] + "-" + suffix
    return slug_str


def parse_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if f > 0 else None
    except (ValueError, TypeError):
        return None


def parse_int(val) -> Optional[int]:
    if val is None:
        return None
    try:
        i = int(val)
        return i if i > 0 else None
    except (ValueError, TypeError):
        return None


def clean_and_chunk(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Process raw scheme records.

    Returns:
        (cleaned_schemes, chunks)
    """
    cleaned_schemes = []
    all_chunks = []
    seen_ids = set()

    logger.info("Cleaning and chunking {} raw records ...", len(records))

    for raw in records:
        name = raw.get("name") or raw.get("Scheme Name")
        if not name or len(str(name).strip()) < 3:
            continue

        name = str(name).strip()
        slug = raw.get("slug")
        scheme_id = make_scheme_id(name, slug)

        if scheme_id in seen_ids:
            continue
        seen_ids.add(scheme_id)

        eligibility_text = str(raw.get("eligibility_text") or raw.get("Eligibility Criteria") or "")
        benefits_text = str(raw.get("benefits") or raw.get("Benefits") or "")
        application_text = str(raw.get("application_process") or raw.get("Application Process") or "")
        description_text = str(raw.get("description") or raw.get("Description") or "")
        documents_text = str(raw.get("documents_required") or "")

        # Use pre-extracted structured fields if present
        income_max = parse_float(raw.get("eligibility_income_max"))
        age_min = parse_int(raw.get("eligibility_age_min"))
        age_max = parse_int(raw.get("eligibility_age_max"))
        gender = raw.get("eligibility_gender")
        if gender and str(gender).lower() in ("null", "none", "all", "both"):
            gender = None

        category = raw.get("category") or "General"
        state = raw.get("state") or raw.get("eligibility_state") or "Central"
        dept = raw.get("department") or raw.get("ministry") or "Government of India"

        caste_raw = raw.get("eligibility_caste")
        caste_list = [caste_raw] if isinstance(caste_raw, str) and caste_raw else []

        scheme = {
            "scheme_id": scheme_id,
            "name": name,
            "description": description_text[:2000],
            "department": str(dept)[:256],
            "category": str(category)[:128],
            "state": str(state)[:128],
            "official_link": raw.get("official_url") or raw.get("apply_url") or raw.get("Official Link"),
            "income_max": income_max,
            "age_min": age_min,
            "age_max": age_max,
            "gender_restriction": gender,
            "caste_categories": json.dumps(caste_list) if caste_list else None,
            "raw_eligibility_text": eligibility_text[:4000],
            "raw_benefits_text": benefits_text[:4000],
            "raw_application_text": application_text[:4000],
            "raw_documents_text": documents_text[:2000],
            "embedding_model": "gemini-embedding-001",
        }
        cleaned_schemes.append(scheme)

        # Build chunks for ChromaDB RAG
        sections = {
            "eligibility": eligibility_text,
            "benefits": benefits_text,
            "application_process": application_text,
            "description": description_text,
        }
        for section_type, text in sections.items():
            if not text or len(text.strip()) < 15:
                continue

            for chunk_idx, sub_chunk in enumerate(_split_text(text, max_len=500)):
                chunk_id = f"{scheme_id}__{section_type}__{chunk_idx}"
                all_chunks.append(
                    {
                        "id": chunk_id,
                        "text": sub_chunk,
                        "metadata": {
                            "scheme_id": scheme_id,
                            "scheme_name": name,
                            "section_type": section_type,
                            "category": str(category),
                            "state": str(state),
                            "chunk_index": chunk_idx,
                        },
                    }
                )

    logger.info(
        "Produced {} clean schemes and {} chunks",
        len(cleaned_schemes),
        len(all_chunks),
    )
    return cleaned_schemes, all_chunks


def _split_text(text: str, max_len: int = 500) -> list[str]:
    text = text.strip()
    if len(text) <= max_len:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks, current = [], ""
    for sentence in sentences:
        if len(current) + len(sentence) + 1 > max_len and current:
            chunks.append(current.strip())
            current = sentence
        else:
            current += (" " if current else "") + sentence
    if current.strip():
        chunks.append(current.strip())
    return chunks
