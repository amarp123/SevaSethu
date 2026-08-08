"""
SetuAI v2 — Schemes Router
Listing, detail, and verification endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import or_, func

from backend.database import get_db
from backend.models import Scheme, VerificationResult
from backend.rag import retrieve_chunks

router = APIRouter(prefix="/api/schemes", tags=["schemes"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def scheme_to_dict(scheme: Scheme) -> dict:
    return {
        "id": scheme.id,
        "scheme_id": scheme.scheme_id,
        "name": scheme.name,
        "description": (scheme.description or "")[:300],
        "department": scheme.department,
        "category": scheme.category,
        "state": scheme.state,
        "official_link": scheme.official_link,
        "income_max": scheme.income_max,
        "age_min": scheme.age_min,
        "age_max": scheme.age_max,
        "gender_restriction": scheme.gender_restriction,
    }


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("")
def list_schemes(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    search: str = Query("", description="Search scheme name/description"),
    category: str = Query("", description="Filter by category"),
    state: str = Query("", description="Filter by state"),
    db: Session = Depends(get_db),
):
    """
    List schemes with pagination, full-text search, and filters.
    Uses SQLite for structured filtering + ChromaDB for semantic search.
    """
    q = db.query(Scheme)

    if category:
        q = q.filter(func.lower(Scheme.category) == category.lower())

    if state:
        q = q.filter(
            or_(
                func.lower(Scheme.state) == state.lower(),
                func.lower(Scheme.state) == "central",
            )
        )

    if search:
        search_term = f"%{search}%"
        q = q.filter(
            or_(
                Scheme.name.ilike(search_term),
                Scheme.description.ilike(search_term),
                Scheme.department.ilike(search_term),
            )
        )

    total = q.count()
    schemes = q.offset((page - 1) * per_page).limit(per_page).all()

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
        "schemes": [scheme_to_dict(s) for s in schemes],
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    """Return all unique scheme categories with counts."""
    results = (
        db.query(Scheme.category, func.count(Scheme.id).label("count"))
        .group_by(Scheme.category)
        .order_by(func.count(Scheme.id).desc())
        .all()
    )
    return [{"category": r.category or "General", "count": r.count} for r in results]


@router.get("/search/semantic")
def semantic_search(
    q: str = Query(..., description="Natural language search query"),
    n: int = Query(10, ge=1, le=50),
    category: str = Query(""),
    state: str = Query(""),
):
    """
    Semantic search via ChromaDB embedding similarity.
    Complements the structured list endpoint.
    """
    chunks = retrieve_chunks(
        query=q,
        n_results=n,
        section_type="description",
    )
    # Deduplicate by scheme_id
    seen = set()
    results = []
    for chunk in chunks:
        sid = chunk.get("scheme_id")
        if sid and sid not in seen:
            seen.add(sid)
            results.append({
                "scheme_id": sid,
                "scheme_name": chunk.get("scheme_name"),
                "snippet": chunk.get("text", "")[:200],
                "relevance_score": 1 - chunk.get("distance", 1),
            })
    return {"results": results, "query": q}


@router.get("/{scheme_id_or_slug}")
def get_scheme(scheme_id_or_slug: str, db: Session = Depends(get_db)):
    """Get full scheme details including RAG-retrieved eligibility and benefits text."""
    # Try by slug first, then by numeric ID
    scheme = db.query(Scheme).filter(Scheme.scheme_id == scheme_id_or_slug).first()
    if not scheme and scheme_id_or_slug.isdigit():
        scheme = db.query(Scheme).filter(Scheme.id == int(scheme_id_or_slug)).first()
    if not scheme:
        raise HTTPException(status_code=404, detail=f"Scheme '{scheme_id_or_slug}' not found")

    # Retrieve RAG chunks for richer eligibility/benefits display
    chunks = retrieve_chunks(
        query="eligibility criteria and required documents",
        n_results=5,
        scheme_id=scheme.scheme_id,
    )

    return {
        **scheme_to_dict(scheme),
        "raw_eligibility_text": scheme.raw_eligibility_text,
        "raw_benefits_text": scheme.raw_benefits_text,
        "raw_application_text": scheme.raw_application_text,
        "caste_categories": scheme.get_caste_list() if hasattr(scheme, "get_caste_list") else [],
        "rag_chunks": [
            {"section": c["section_type"], "text": c["text"]}
            for c in chunks
        ],
    }


@router.post("/{scheme_id}/verify")
def verify_scheme(
    scheme_id: str,
    user_id: int,
    db: Session = Depends(get_db),
):
    """
    Run the full 3-agent verification pipeline for a citizen + scheme.
    
    Pre-fetches ALL agent results before returning — the frontend animates
    through the returned steps[] client-side for smooth pacing.
    """
    from backend.agents.orchestrator import run_verification

    result = run_verification(user_id=user_id, scheme_id=scheme_id, db=db)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/{scheme_id}/verify/history")
def get_verification_history(scheme_id: str, user_id: int, db: Session = Depends(get_db)):
    """Retrieve a previously run verification result."""
    scheme = db.query(Scheme).filter(Scheme.scheme_id == scheme_id).first()
    if not scheme:
        raise HTTPException(status_code=404, detail="Scheme not found")

    result = (
        db.query(VerificationResult)
        .filter(
            VerificationResult.user_id == user_id,
            VerificationResult.scheme_id == scheme.id,
        )
        .order_by(VerificationResult.created_at.desc())
        .first()
    )

    if not result:
        raise HTTPException(status_code=404, detail="No verification history found")

    return {
        "scheme_id": scheme_id,
        "final_result": result.final_result,
        "explanation": result.explanation,
        "what_would_change_outcome": result.what_would_change_outcome,
        "steps": result.steps_json,
        "retrieved_context": result.retrieved_context_json,
        "created_at": result.created_at.isoformat(),
    }
