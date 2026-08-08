"""
SetuAI v2 — Orchestrator
Sequences the 3 agents: Extraction → Validation → Eligibility
and assembles the final /api/schemes/{id}/verify response.
"""

from typing import Optional
from loguru import logger

from backend.agents import extraction_agent, validation_agent, eligibility_agent
from backend.rag import retrieve_scheme_chunks


def run_verification(user_id: int, scheme_id: str, db) -> dict:
    """
    Run the full 3-agent pipeline for a citizen+scheme verification.

    All 3 agents run to completion before returning — the frontend
    animates through the returned steps[] client-side, not live.

    Args:
        user_id: Registered citizen user ID.
        scheme_id: Scheme identifier (scheme_id slug).
        db: SQLAlchemy session (injected by FastAPI).

    Returns:
        Full verification response dict matching the /verify API shape.
    """
    from backend.models import Scheme, User, UserDocument, VerificationResult
    from datetime import datetime

    logger.info("[Orchestrator] Starting verification: user_id={}, scheme_id={}", user_id, scheme_id)

    # ── Fetch scheme from SQLite ───────────────────────────────────────────────
    scheme = db.query(Scheme).filter(Scheme.scheme_id == scheme_id).first()
    if not scheme:
        return {"error": f"Scheme '{scheme_id}' not found in database"}

    # ── Fetch user profile ─────────────────────────────────────────────────────
    user = db.query(User).filter(User.id == user_id).first()
    confirmed_profile = user.profile_json or {} if user else {}

    # ── Agent 1: Get extraction result (reuse from onboarding) ────────────────
    extraction_result = extraction_agent.get_latest_for_user(user_id)
    extracted_fields = extraction_result.get("fields", {})
    extraction_flags = extraction_result.get("flags", [])

    # Merge with confirmed profile (user-edited fields override raw extraction)
    merged_fields = {**extracted_fields, **confirmed_profile}

    # ── RAG retrieval (done once, shared between agents) ─────────────────────
    scheme_chunks = retrieve_scheme_chunks(scheme_id, n_results=8)

    # Build structured rules from SQLite parsed fields
    structured_rules = {
        "income_max": scheme.income_max,
        "age_min": scheme.age_min,
        "age_max": scheme.age_max,
        "gender_restriction": scheme.gender_restriction,
        "caste_categories": scheme.get_caste_list() if hasattr(scheme, "get_caste_list") else [],
    }

    # ── Agent 2: Validation Agent (with tool calling) ─────────────────────────
    validation_results = validation_agent.run(
        extracted_fields=merged_fields,
        scheme_id=scheme_id,
        extraction_flags=extraction_flags,
        structured_rules={k: v for k, v in structured_rules.items() if v is not None},
        scheme_chunks=scheme_chunks,
    )

    # ── Agent 3: Eligibility Agent ────────────────────────────────────────────
    eligibility_result = eligibility_agent.run(
        validation_results=validation_results,
        scheme_id=scheme_id,
        scheme_name=scheme.name,
        scheme_chunks=scheme_chunks,
    )

    # ── Assemble response ─────────────────────────────────────────────────────
    # Build steps[] array for frontend animation
    steps = []

    # Stage 1: Extraction steps (one per extracted field)
    for field, value in merged_fields.items():
        confidence = extraction_result.get("confidence_scores", {}).get(field, 0.0)
        if value is not None:
            steps.append({
                "stage": "extraction",
                "field": field,
                "value": str(value),
                "confidence": confidence,
                "flagged": field in " ".join(extraction_flags),
            })

    # Stage 2: Validation steps (one per requirement)
    for req in validation_results:
        steps.append({
            "stage": "validation",
            "requirement": req.get("requirement", ""),
            "result": req.get("result", "needs_review"),
            "reason": req.get("reason", ""),
            "source": req.get("source", "reasoning"),
            "tool_call_detail": req.get("tool_call_detail"),
            "retrieved_text_snippet": req.get("retrieved_text_snippet", ""),
        })

    # Stage 3: Final eligibility
    steps.append({
        "stage": "eligibility",
        "final_result": eligibility_result.get("final_result"),
        "verdict_emoji": eligibility_result.get("verdict_emoji"),
        "explanation": eligibility_result.get("explanation"),
    })

    response = {
        "scheme_id": scheme_id,
        "scheme_name": scheme.name,
        "retrieved_context": [
            {
                "chunk": c["text"],
                "source_section": c["section_type"],
                "scheme_name": c["scheme_name"],
            }
            for c in scheme_chunks[:3]  # Include top 3 chunks in response
        ],
        "steps": steps,
        "final_result": eligibility_result.get("final_result", "needs_review"),
        "verdict_emoji": eligibility_result.get("verdict_emoji", "⚠️"),
        "explanation": eligibility_result.get("explanation", ""),
        "what_would_change_outcome": eligibility_result.get("what_would_change_outcome"),
        "action_items": eligibility_result.get("action_items", []),
        "cited_text": eligibility_result.get("cited_text", []),
    }

    # ── Persist to SQLite ─────────────────────────────────────────────────────
    try:
        existing = (
            db.query(VerificationResult)
            .filter(
                VerificationResult.user_id == user_id,
                VerificationResult.scheme_id == scheme.id,
            )
            .first()
        )
        if existing:
            existing.steps_json = steps
            existing.retrieved_context_json = response["retrieved_context"]
            existing.final_result = response["final_result"]
            existing.explanation = response["explanation"]
            existing.what_would_change_outcome = response["what_would_change_outcome"]
            existing.created_at = datetime.utcnow()
        else:
            result_row = VerificationResult(
                user_id=user_id,
                scheme_id=scheme.id,
                steps_json=steps,
                retrieved_context_json=response["retrieved_context"],
                final_result=response["final_result"],
                explanation=response["explanation"],
                what_would_change_outcome=response["what_would_change_outcome"],
            )
            db.add(result_row)
        db.commit()
    except Exception as e:
        logger.warning("[Orchestrator] Failed to persist result: {}", e)

    logger.info("[Orchestrator] Verification complete: {}", response["final_result"])
    return response
