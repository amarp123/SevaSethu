"""
SetuAI v2 — RAG retrieval wrapper around ChromaDB
"""

import os
from typing import Optional
from loguru import logger

from backend.config import settings


def _get_collection():
    """Lazily initialise ChromaDB client and return the schemes collection."""
    import chromadb, os

    client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_PATH)

    # Use local embeddings to match whatever was used during ingestion.
    # If ingestion used local all-MiniLM-L6-v2 (default), use the same here.
    use_local = os.getenv("USE_LOCAL_EMBEDDINGS", "1") == "1" or not settings.GEMINI_API_KEY
    if use_local:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        ef = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
    elif settings.EMBEDDING_BACKEND.startswith("gemini"):
        from backend.embeddings import GeminiEmbeddingFunction
        ef = GeminiEmbeddingFunction()
    else:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        ef = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")

    try:
        collection = client.get_collection(
            name=settings.CHROMA_COLLECTION_NAME,
            embedding_function=ef,
        )
        return collection
    except Exception:
        logger.warning(
            "ChromaDB collection '{}' not found. "
            "Run: python backend/ingestion/run_ingestion.py",
            settings.CHROMA_COLLECTION_NAME,
        )
        return None


def retrieve_chunks(
    query: str,
    n_results: int = 5,
    scheme_id: Optional[str] = None,
    section_type: Optional[str] = None,
) -> list[dict]:
    """
    Retrieve relevant scheme text chunks from ChromaDB.

    Args:
        query: Natural language query (embedded with RETRIEVAL_QUERY task type).
        n_results: Number of chunks to return.
        scheme_id: If set, restrict results to this scheme's chunks.
        section_type: If set, restrict to a specific section
                      (eligibility | benefits | documents | application_process).

    Returns:
        List of dicts: {id, text, scheme_id, scheme_name, section_type, distance}
    """
    collection = _get_collection()
    if collection is None:
        return []

    where_filter: dict = {}
    if scheme_id and section_type:
        where_filter = {"$and": [{"scheme_id": scheme_id}, {"section_type": section_type}]}
    elif scheme_id:
        where_filter = {"scheme_id": scheme_id}
    elif section_type:
        where_filter = {"section_type": section_type}

    try:
        query_params: dict = {
            "query_texts": [query],
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if where_filter:
            query_params["where"] = where_filter

        results = collection.query(**query_params)

        chunks = []
        for i, doc in enumerate(results["documents"][0]):
            chunks.append(
                {
                    "id": results["ids"][0][i],
                    "text": doc,
                    "scheme_id": results["metadatas"][0][i].get("scheme_id", ""),
                    "scheme_name": results["metadatas"][0][i].get("scheme_name", ""),
                    "section_type": results["metadatas"][0][i].get("section_type", ""),
                    "distance": results["distances"][0][i],
                }
            )
        return chunks

    except Exception as e:
        logger.error("ChromaDB query failed: {}", e)
        return []


def retrieve_scheme_chunks(scheme_id: str, n_results: int = 10) -> list[dict]:
    """Retrieve all indexed chunks for a specific scheme."""
    return retrieve_chunks(
        query="eligibility benefits application process documents",
        n_results=n_results,
        scheme_id=scheme_id,
    )
