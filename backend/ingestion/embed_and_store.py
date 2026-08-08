"""
SetuAI v2 — Ingestion Step 3: Embed and Store
Embeds chunked scheme text into ChromaDB and populates the SQLite schemes table.
"""

import sys
import os
from pathlib import Path

# Force UTF-8 encoding for Windows console
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from loguru import logger
from backend.config import settings


BATCH_SIZE = 100  # Documents per ChromaDB add() call


def store_in_chroma(chunks: list[dict]) -> None:
    """Embed chunks and write to persistent ChromaDB collection."""
    if not chunks:
        logger.warning("No chunks to embed.")
        return

    import chromadb
    from backend.embeddings import GeminiEmbeddingFunction

    os.makedirs(settings.CHROMA_PERSIST_PATH, exist_ok=True)
    client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_PATH)

    # Prefer local embeddings for ingestion to avoid quota issues with 37k chunks.
    # The RAG retrieval at query time uses the same embedding function.
    use_local = not settings.GEMINI_API_KEY or os.getenv("USE_LOCAL_EMBEDDINGS", "1") == "1"
    if use_local:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        ef = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        logger.info("Using local all-MiniLM-L6-v2 embeddings (384-dim) for ingestion")
    else:
        ef = GeminiEmbeddingFunction()
        logger.info("Using Gemini embeddings for ingestion")

    # Delete existing collection to avoid stale data on re-ingestion
    try:
        client.delete_collection(settings.CHROMA_COLLECTION_NAME)
        logger.info("Deleted existing '{}' collection for fresh indexing", settings.CHROMA_COLLECTION_NAME)
    except Exception:
        pass

    collection = client.create_collection(
        name=settings.CHROMA_COLLECTION_NAME,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )

    total = len(chunks)
    logger.info("Embedding {} chunks into ChromaDB (batch size={}) ...", total, BATCH_SIZE)

    for i in range(0, total, BATCH_SIZE):
        batch = chunks[i : i + BATCH_SIZE]
        ids = [c["id"] for c in batch]
        documents = [c["text"] for c in batch]
        metadatas = [c["metadata"] for c in batch]

        collection.add(ids=ids, documents=documents, metadatas=metadatas)
        logger.info(
            "  Embedded {}/{} chunks ({:.0f}%)",
            min(i + BATCH_SIZE, total),
            total,
            min((i + BATCH_SIZE) / total * 100, 100),
        )

    final_count = collection.count()
    logger.info("✅ ChromaDB now contains {} chunks", final_count)


def store_in_sqlite(schemes: list[dict]) -> None:
    """Insert cleaned scheme dicts into the SQLite schemes table."""
    if not schemes:
        logger.warning("No schemes to store in SQLite.")
        return

    from backend.database import engine, init_db
    from backend.models import Scheme
    from sqlalchemy.orm import Session
    from datetime import datetime

    init_db()

    with Session(engine) as session:
        # Wipe existing data for fresh re-ingestion
        session.query(Scheme).delete()
        session.commit()

        logger.info("Inserting {} schemes into SQLite ...", len(schemes))
        for i, s in enumerate(schemes):
            obj = Scheme(
                scheme_id=s["scheme_id"],
                name=s["name"],
                description=s.get("description"),
                department=s.get("department"),
                category=s.get("category"),
                state=s.get("state", "Central"),
                official_link=s.get("official_link"),
                income_max=s.get("income_max"),
                age_min=s.get("age_min"),
                age_max=s.get("age_max"),
                gender_restriction=s.get("gender_restriction"),
                caste_categories=s.get("caste_categories"),
                raw_eligibility_text=s.get("raw_eligibility_text"),
                raw_benefits_text=s.get("raw_benefits_text"),
                raw_application_text=s.get("raw_application_text"),
                raw_documents_text=s.get("raw_documents_text"),
                embedding_model=s.get("embedding_model"),
                ingested_at=datetime.utcnow(),
            )
            session.add(obj)

            if (i + 1) % 500 == 0:
                session.commit()
                logger.info("  Committed {}/{} schemes", i + 1, len(schemes))

        session.commit()

    logger.info("✅ SQLite: {} schemes stored", len(schemes))


if __name__ == "__main__":
    # Standalone test
    from backend.ingestion.download_dataset import download_or_load
    from backend.ingestion.clean_and_chunk import clean_and_chunk

    records = download_or_load()
    schemes, chunks = clean_and_chunk(records)
    store_in_sqlite(schemes)
    store_in_chroma(chunks)
