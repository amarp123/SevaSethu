"""
SetuAI v2 — FastAPI Application Entry Point
"""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from loguru import logger
from pathlib import Path

from backend.config import settings
from backend.database import init_db
from backend.routers import auth, schemes, documents


# ── Startup / shutdown ───────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("SetuAI v2 starting up...")
    settings.validate()

    # Ensure upload directory exists
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

    # Create DB tables
    init_db()
    logger.info("Database initialised")

    yield

    logger.info("SetuAI v2 shutting down")


# ── App instance ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="SetuAI v2 API",
    description="AI-Powered Citizen Scheme Discovery — 3-Agent RAG Pipeline",
    version="2.0.0",
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS + ["*"],  # Permissive for hackathon
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(auth.router)
app.include_router(schemes.router)
app.include_router(documents.router)

# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    import chromadb
    from backend.config import settings as s
    from backend.database import engine
    from sqlalchemy import text

    # Check DB
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    # Check ChromaDB
    try:
        client = chromadb.PersistentClient(path=s.CHROMA_PERSIST_PATH)
        collection = client.get_collection(s.CHROMA_COLLECTION_NAME)
        chroma_count = collection.count()
        chroma_ok = True
    except Exception:
        chroma_ok = False
        chroma_count = 0

    return {
        "status": "ok",
        "database": "ok" if db_ok else "error",
        "chromadb": "ok" if chroma_ok else "not_indexed",
        "chromadb_chunks": chroma_count,
        "gemini_api_key_set": bool(s.GEMINI_API_KEY),
        "embedding_backend": s.EMBEDDING_BACKEND,
    }


# ── Serve frontend static files ───────────────────────────────────────────────

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"

if FRONTEND_DIR.exists():
    # Serve HTML pages explicitly BEFORE the catch-all static mount
    @app.get("/")
    def serve_index():
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    @app.get("/{page}.html")
    def serve_page(page: str):
        file = FRONTEND_DIR / f"{page}.html"
        if file.exists():
            return FileResponse(str(file))
        return FileResponse(str(FRONTEND_DIR / "index.html"))

    # Mount frontend at root so relative paths (css/style.css, js/app.js) resolve correctly
    # API routes registered above take precedence over this catch-all mount
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend")
