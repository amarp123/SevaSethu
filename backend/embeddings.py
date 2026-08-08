"""
SetuAI v2 — Embedding Functions
Shared between ingestion and runtime RAG retrieval.
"""

import time
from loguru import logger
from chromadb import EmbeddingFunction, Documents, Embeddings
from backend.config import settings


class GeminiEmbeddingFunction(EmbeddingFunction):
    """
    ChromaDB-compatible embedding function using Gemini embedding API.
    Primary: gemini-embedding-001 (3072-dim).
    Falls back to local all-MiniLM-L6-v2 (384-dim) if Gemini API fails.
    """

    BATCH_SIZE = 100  # Gemini API batch limit per request

    def __init__(self, model: str | None = None):
        self.model = model or settings.EMBEDDING_BACKEND
        self._local_fallback = None

    def _get_local_fallback(self):
        if self._local_fallback is None:
            from sentence_transformers import SentenceTransformer
            logger.warning("Falling back to local all-MiniLM-L6-v2 embeddings")
            self._local_fallback = SentenceTransformer("all-MiniLM-L6-v2")
        return self._local_fallback

    def __call__(self, input: Documents) -> Embeddings:
        if not settings.GEMINI_API_KEY:
            return self._local_embed(input)
        try:
            return self._gemini_embed(input)
        except Exception as e:
            logger.warning("Gemini embedding failed ({}), using local fallback", e)
            return self._local_embed(input)

    def _gemini_embed(self, texts: list[str]) -> list[list[float]]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        all_embeddings = []

        # Batch to stay within API limits
        for i in range(0, len(texts), self.BATCH_SIZE):
            batch = texts[i : i + self.BATCH_SIZE]
            result = client.models.embed_content(
                model=self.model,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT"
                ),
            )
            all_embeddings.extend([e.values for e in result.embeddings])
            if i + self.BATCH_SIZE < len(texts):
                time.sleep(0.5)  # rate-limit headroom

        return all_embeddings

    def _local_embed(self, texts: list[str]) -> list[list[float]]:
        model = self._get_local_fallback()
        embeddings = model.encode(texts, show_progress_bar=False)
        return embeddings.tolist()


def embed_query(text: str) -> list[float]:
    """
    Embed a single query string using RETRIEVAL_QUERY task type.
    Used at search time (different task type from document indexing).
    """
    if not settings.GEMINI_API_KEY:
        from sentence_transformers import SentenceTransformer
        m = SentenceTransformer("all-MiniLM-L6-v2")
        return m.encode([text])[0].tolist()

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        result = client.models.embed_content(
            model=settings.EMBEDDING_BACKEND,
            contents=[text],
            config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
        )
        return result.embeddings[0].values
    except Exception as e:
        logger.warning("Query embedding failed ({}), using local fallback", e)
        from sentence_transformers import SentenceTransformer
        m = SentenceTransformer("all-MiniLM-L6-v2")
        return m.encode([text])[0].tolist()
