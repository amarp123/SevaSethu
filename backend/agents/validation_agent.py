"""
SetuAI v2 — Agent 2: Validation Agent
Uses Gemini function calling to validate citizen eligibility per-requirement.
The agent autonomously decides when to invoke the rule_checker tool vs. reasoning directly.
"""

import json
from typing import Any
from loguru import logger

from backend.config import settings
from backend.agents.tools.rule_checker import check_rule, RULE_CHECKER_TOOL_SCHEMA

VALIDATION_SYSTEM_PROMPT = """You are a Validation Agent for SetuAI, a government scheme eligibility platform.

Your task: Validate whether a specific citizen meets each eligibility requirement of a government scheme.

You have access to ONE tool:
- check_rule(field, operator, threshold, citizen_value): Use this for ALL deterministic checks —
  numeric comparisons (income limits, age ranges), categorical checks (gender, caste category).
  
When to call check_rule vs. reason directly:
✓ CALL check_rule for: income thresholds, age requirements, gender restrictions, caste category restrictions
✓ REASON DIRECTLY for: "must be primary earner", "must not receive conflicting benefits",
  "must be a resident", ambiguous requirements that can't be reduced to a simple comparison

Instructions:
1. Read the scheme's eligibility text (provided as retrieved context from myScheme.gov.in).
2. Read the structured rules (parsed from the dataset — may be incomplete/null).
3. For EACH distinct requirement you identify in the eligibility text:
   a. Decide whether to call check_rule or reason directly.
   b. If a required citizen field was flagged as low-confidence by the Extraction Agent (see extraction_flags), 
      mark that requirement as "needs_review" regardless of the extracted value.
   c. Produce a one-line reason for each result.
4. Return your results as a JSON array.

Return ONLY a valid JSON array in this format:
[
  {
    "requirement": "Brief description of the requirement",
    "result": "pass" | "fail" | "needs_review",
    "reason": "One-line plain-language reason",
    "source": "tool" | "reasoning",
    "tool_call_detail": "What the tool returned (if tool was called)" | null,
    "retrieved_text_snippet": "Exact quote from scheme text that this requirement comes from"
  }
]

IMPORTANT:
- Cover ALL requirements mentioned in the eligibility text — don't skip any.
- If citizen data is completely missing for a requirement, mark as "needs_review".
- Be concise in reasons — citizens will read these.
- Never fabricate requirements not mentioned in the scheme text."""


def run(
    extracted_fields: dict,
    scheme_id: str,
    extraction_flags: list[str],
    structured_rules: dict,
    scheme_chunks: list[dict],
) -> list[dict]:
    """
    Run the Validation Agent for a citizen+scheme pair.

    Args:
        extracted_fields: Citizen fields from Extraction Agent (or confirmed profile).
        scheme_id: Scheme identifier.
        extraction_flags: Flags raised by Extraction Agent (low-confidence fields, anomalies).
        structured_rules: Parsed numeric/categorical rules from SQLite.
        scheme_chunks: RAG-retrieved eligibility text chunks from ChromaDB.

    Returns:
        List of per-requirement validation results.
    """
    logger.info("[ValidationAgent] Running for scheme_id={}", scheme_id)

    if not settings.GEMINI_API_KEY:
        logger.warning("[ValidationAgent] No API key — returning mock validation")
        return _mock_validation(extracted_fields, structured_rules)

    if not settings.GEMINI_API_KEY:
        logger.warning("[ValidationAgent] No API key — returning mock validation")
        return _mock_validation(extracted_fields, structured_rules)

    try:
        return _run_agentic_loop(extracted_fields, scheme_id, extraction_flags, structured_rules, scheme_chunks)
    except Exception as e:
        err = str(e)
        if "429" in err or "RESOURCE_EXHAUSTED" in err:
            # Try fallback models
            for model in ["gemini-2.5-flash", "gemini-2.0-flash-lite", "gemini-2.0-flash-001"]:
                if model == settings.GEMINI_MODEL:
                    continue
                try:
                    logger.info("[ValidationAgent] Retrying with model: {}", model)
                    return _run_agentic_loop(extracted_fields, scheme_id, extraction_flags, structured_rules, scheme_chunks, model_override=model)
                except Exception:
                    continue
        logger.warning("[ValidationAgent] All models failed ({}), using deterministic fallback", err[:100])
        return _mock_validation(extracted_fields, structured_rules)


def _run_agentic_loop(
    extracted_fields: dict,
    scheme_id: str,
    extraction_flags: list[str],
    structured_rules: dict,
    scheme_chunks: list[dict],
    model_override: str = None,
) -> list[dict]:
    """
    Core agentic loop:
    1. Send citizen + scheme data to Gemini with rule_checker registered as a tool.
    2. If Gemini calls check_rule, execute it and return the result back.
    3. Loop until Gemini produces a final JSON array (no more tool calls).
    """
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    active_model = model_override or settings.GEMINI_MODEL

    # Build eligibility context from RAG chunks
    eligibility_text = "\n\n".join(
        f"[{c['section_type'].upper()}]\n{c['text']}"
        for c in scheme_chunks
        if c.get("section_type") in ("eligibility", "description")
    )
    if not eligibility_text:
        eligibility_text = "No eligibility text available from the dataset."

    # Build the initial user message
    user_message = f"""Validate citizen eligibility for scheme: {scheme_id}

CITIZEN PROFILE:
{json.dumps(extracted_fields, indent=2)}

EXTRACTION FLAGS (low-confidence or anomalous fields):
{json.dumps(extraction_flags, indent=2)}

STRUCTURED RULES (parsed from scheme dataset — may be incomplete):
{json.dumps(structured_rules, indent=2)}

SCHEME ELIGIBILITY TEXT (retrieved from myScheme dataset):
{eligibility_text}

Validate each requirement and return a JSON array as specified in your instructions."""

    # Define the tool from the schema
    tool = types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name=RULE_CHECKER_TOOL_SCHEMA["name"],
                description=RULE_CHECKER_TOOL_SCHEMA["description"],
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        k: types.Schema(
                            type=types.Type.STRING,
                            description=v.get("description", ""),
                            enum=v.get("enum"),
                        )
                        for k, v in RULE_CHECKER_TOOL_SCHEMA["parameters"]["properties"].items()
                    },
                    required=RULE_CHECKER_TOOL_SCHEMA["parameters"]["required"],
                ),
            )
        ]
    )

    config = types.GenerateContentConfig(
        system_instruction=VALIDATION_SYSTEM_PROMPT,
        tools=[tool],
        temperature=0.2,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    # Initial request
    contents = [types.Content(role="user", parts=[types.Part(text=user_message)])]
    tool_call_log = []

    max_iterations = 10  # Prevent infinite loops
    for iteration in range(max_iterations):
        response = client.models.generate_content(
            model=active_model,
            contents=contents,
            config=config,
        )

        candidate = response.candidates[0]
        parts = candidate.content.parts

        # Check each part for function calls
        has_function_call = False
        for part in parts:
            if part.function_call:
                has_function_call = True
                fc = part.function_call
                args = dict(fc.args)

                logger.info("[ValidationAgent] Tool call: check_rule({})", args)

                # Execute the deterministic tool
                tool_result = check_rule(
                    field=args.get("field", ""),
                    operator=args.get("operator", ""),
                    threshold=args.get("threshold", ""),
                    citizen_value=args.get("citizen_value"),
                )
                tool_call_log.append({"args": args, "result": tool_result})
                logger.info("[ValidationAgent] Tool result: {}", tool_result)

                # Add model response + tool result back to conversation
                contents.append(candidate.content)
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_function_response(
                                name=fc.name,
                                response={"result": tool_result},
                            )
                        ],
                    )
                )
                break  # Process one function call per iteration

        if not has_function_call:
            # Model gave a final text response
            final_text = "".join(p.text for p in parts if hasattr(p, "text") and p.text)
            break
    else:
        logger.warning("[ValidationAgent] Max iterations reached")
        final_text = "[]"

    # Parse the final JSON array
    final_text = final_text.strip()
    if final_text.startswith("```"):
        lines = final_text.split("\n")
        final_text = "\n".join(lines[1:-1])

    try:
        results = json.loads(final_text)
        if not isinstance(results, list):
            results = [results]
    except json.JSONDecodeError as e:
        logger.error("[ValidationAgent] JSON parse error: {}. Raw: {}", e, final_text[:300])
        results = [
            {
                "requirement": "Parse error — manual review needed",
                "result": "needs_review",
                "reason": "Agent returned unparseable output",
                "source": "reasoning",
                "tool_call_detail": None,
                "retrieved_text_snippet": "",
            }
        ]

    logger.info(
        "[ValidationAgent] {} requirements validated ({} tool calls)",
        len(results),
        len(tool_call_log),
    )
    return results


def _mock_validation(extracted_fields: dict, structured_rules: dict) -> list[dict]:
    """Mock validation for local dev without API key."""
    results = []
    income = extracted_fields.get("annual_income")
    age = extracted_fields.get("age")
    gender = extracted_fields.get("gender")

    if income is not None and structured_rules.get("income_max"):
        passed = float(income) <= float(structured_rules["income_max"])
        results.append({
            "requirement": f"Annual income below ₹{structured_rules['income_max']:,.0f}",
            "result": "pass" if passed else "fail",
            "reason": f"Citizen income ₹{income:,.0f} {'meets' if passed else 'exceeds'} the threshold",
            "source": "tool",
            "tool_call_detail": f"check_rule(annual_income, lte, {structured_rules['income_max']}, {income}) → {'pass' if passed else 'fail'}",
            "retrieved_text_snippet": "Income below specified threshold required",
        })

    if age is not None and structured_rules.get("age_min"):
        passed = int(age) >= int(structured_rules["age_min"])
        results.append({
            "requirement": f"Minimum age {structured_rules['age_min']} years",
            "result": "pass" if passed else "fail",
            "reason": f"Citizen age {age} {'meets' if passed else 'does not meet'} minimum requirement",
            "source": "tool",
            "tool_call_detail": f"check_rule(age, gte, {structured_rules['age_min']}, {age}) → {'pass' if passed else 'fail'}",
            "retrieved_text_snippet": "Applicant must be of minimum age",
        })

    if not results:
        results.append({
            "requirement": "General eligibility check",
            "result": "needs_review",
            "reason": "Insufficient document data — please upload income and caste certificates",
            "source": "reasoning",
            "tool_call_detail": None,
            "retrieved_text_snippet": "Per scheme guidelines, supporting documents are required",
        })

    return results

