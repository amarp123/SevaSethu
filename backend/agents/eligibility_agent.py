"""
SetuAI v2 — Agent 3: Eligibility Agent
Synthesises validation results into a final verdict + plain-language explanation.
"""

import json
from loguru import logger

from backend.config import settings

ELIGIBILITY_SYSTEM_PROMPT = """You are an Eligibility Agent for SetuAI, a government scheme eligibility platform.

Your task: Given per-requirement validation results, produce a clear final eligibility verdict.

Rules:
- "eligible": ALL requirements are "pass"
- "partially_eligible": Mix of "pass" and "needs_review" (but no "fail") — citizen may be eligible pending verification
- "not_eligible": At least one "fail" result

Output requirements:
1. A final verdict: "eligible" | "partially_eligible" | "not_eligible"
2. A short, plain-language explanation (2-4 sentences) a non-expert Indian citizen can understand — no jargon
3. A "what_would_change_outcome" field: For non-eligible/partial, what specifically would need to change
   (e.g., "Uploading a caste certificate would let us verify your OBC status" or 
   "Your income of ₹3,50,000 exceeds the ₹2,00,000 limit — you are not eligible for this scheme")
4. A list of "action_items" for the citizen (max 3 bullet points)
5. A "cited_text" list: For each key claim in your explanation, cite the exact snippet from the scheme text

IMPORTANT:
- Be empathetic and clear — many users have low literacy
- Do NOT use legal language
- If eligible, be enthusiastic but factual
- For needs_review items, reassure the citizen that it doesn't mean rejection

Return ONLY valid JSON:
{
  "final_result": "eligible" | "partially_eligible" | "not_eligible",
  "verdict_emoji": "✅" | "⚠️" | "❌",
  "explanation": "Plain-language explanation...",
  "what_would_change_outcome": "Specific actionable advice or null if eligible",
  "action_items": ["Step 1...", "Step 2...", "Step 3..."],
  "cited_text": [
    {"claim": "Short claim from explanation", "source": "Exact scheme text snippet"}
  ]
}"""


def run(
    validation_results: list[dict],
    scheme_id: str,
    scheme_name: str,
    scheme_chunks: list[dict],
) -> dict:
    """
    Run the Eligibility Agent to produce final verdict.

    Args:
        validation_results: Per-requirement results from Validation Agent.
        scheme_id: Scheme identifier.
        scheme_name: Human-readable scheme name.
        scheme_chunks: RAG chunks (for citation context).

    Returns:
        Final eligibility verdict dict.
    """
    logger.info("[EligibilityAgent] Running for scheme_id={}", scheme_id)

    if not settings.GEMINI_API_KEY:
        return _mock_verdict(validation_results, scheme_name)

    try:
        return _call_gemini(validation_results, scheme_id, scheme_name, scheme_chunks)
    except Exception as e:
        err = str(e)
        if "429" in err or "RESOURCE_EXHAUSTED" in err:
            for model in ["gemini-2.5-flash", "gemini-2.0-flash-lite", "gemini-2.0-flash-001"]:
                if model == settings.GEMINI_MODEL:
                    continue
                try:
                    logger.info("[EligibilityAgent] Retrying with model: {}", model)
                    return _call_gemini(validation_results, scheme_id, scheme_name, scheme_chunks, model_override=model)
                except Exception:
                    continue
        logger.warning("[EligibilityAgent] All models failed ({}), generating deterministic verdict", err[:100])
        return _mock_verdict(validation_results, scheme_name)


def _call_gemini(
    validation_results: list[dict],
    scheme_id: str,
    scheme_name: str,
    scheme_chunks: list[dict],
    model_override: str = None,
) -> dict:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    active_model = model_override or settings.GEMINI_MODEL

    benefits_text = "\n".join(
        c["text"] for c in scheme_chunks if c.get("section_type") == "benefits"
    )

    user_message = f"""Produce a final eligibility verdict for: {scheme_name}

VALIDATION RESULTS:
{json.dumps(validation_results, indent=2)}

SCHEME BENEFITS (for reference in explanation):
{benefits_text or "Not available"}

Based on these validation results, determine the final verdict and write a clear explanation."""

    response = client.models.generate_content(
        model=active_model,
        contents=[types.Content(role="user", parts=[types.Part(text=user_message)])],
        config=types.GenerateContentConfig(
            system_instruction=ELIGIBILITY_SYSTEM_PROMPT,
            temperature=0.3,
            response_mime_type="application/json",
        ),
    )

    raw = response.text.strip()
    if raw.startswith("```"):
        raw = "\n".join(raw.split("\n")[1:-1])

    result = json.loads(raw)
    logger.info("[EligibilityAgent] Verdict: {}", result.get("final_result"))
    return result


def _mock_verdict(validation_results: list[dict], scheme_name: str) -> dict:
    passes = sum(1 for r in validation_results if r["result"] == "pass")
    fails = sum(1 for r in validation_results if r["result"] == "fail")
    reviews = sum(1 for r in validation_results if r["result"] == "needs_review")

    if fails > 0:
        verdict = "not_eligible"
        emoji = "❌"
        explanation = (
            f"Based on your documents, you do not meet all requirements for {scheme_name}. "
            f"{fails} requirement(s) were not satisfied."
        )
        what_changes = "Review the failed requirements above and check if any information was incorrect."
        actions = ["Review which requirements failed", "Contact your local government office for guidance", "Check if there are alternative schemes you may qualify for"]
    elif reviews > 0:
        verdict = "partially_eligible"
        emoji = "⚠️"
        explanation = (
            f"You may be eligible for {scheme_name}, but we need a few more documents to confirm. "
            f"{passes} requirement(s) passed and {reviews} need additional verification."
        )
        what_changes = "Upload the missing documents mentioned above to complete verification."
        actions = ["Upload remaining required documents", "Visit your nearest CSC (Common Service Centre)", "Keep document copies ready for submission"]
    else:
        verdict = "eligible"
        emoji = "✅"
        explanation = (
            f"Great news! Based on your documents, you appear to be eligible for {scheme_name}. "
            "All checked requirements were satisfied."
        )
        what_changes = None
        actions = ["Proceed to the official application portal", "Keep your documents ready", "Apply before the scheme deadline"]

    return {
        "final_result": verdict,
        "verdict_emoji": emoji,
        "explanation": explanation,
        "what_would_change_outcome": what_changes,
        "action_items": actions,
        "cited_text": [],
    }


def _fallback_verdict(validation_results: list[dict], error: str) -> dict:
    return {
        "final_result": "needs_review",
        "verdict_emoji": "⚠️",
        "explanation": "We encountered an issue generating your eligibility verdict. Please try again.",
        "what_would_change_outcome": None,
        "action_items": ["Try again in a few moments", "Contact support if the issue persists"],
        "cited_text": [],
    }

