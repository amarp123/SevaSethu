"""
SetuAI v2 — Ingestion Orchestrator
Run this once before the demo: python backend/ingestion/run_ingestion.py
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from loguru import logger
from backend.ingestion.download_dataset import download_or_load
from backend.ingestion.clean_and_chunk import clean_and_chunk
from backend.ingestion.embed_and_store import store_in_sqlite, store_in_chroma


def main():
    logger.info("=" * 60)
    logger.info("SetuAI v2 — Data Ingestion Pipeline")
    logger.info("=" * 60)

    t0 = time.time()

    # Step 1: Download
    logger.info("\n[Step 1/3] Downloading dataset...")
    records = download_or_load()
    logger.info("  → {} raw records loaded", len(records))

    # Step 2: Clean and chunk
    logger.info("\n[Step 2/3] Cleaning and chunking...")
    schemes, chunks = clean_and_chunk(records)
    logger.info("  → {} schemes, {} chunks", len(schemes), len(chunks))

    # Step 3: Store
    logger.info("\n[Step 3/3] Storing in SQLite and ChromaDB...")
    store_in_sqlite(schemes)
    store_in_chroma(chunks)

    elapsed = time.time() - t0
    logger.info("\n✅ Ingestion complete in {:.1f}s", elapsed)
    logger.info("  - SQLite: {} schemes", len(schemes))
    logger.info("  - ChromaDB: {} chunks indexed", len(chunks))
    logger.info("\nYou can now start the backend: uvicorn backend.main:app --reload")


if __name__ == "__main__":
    main()
