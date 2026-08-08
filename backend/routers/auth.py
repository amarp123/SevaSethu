"""
SetuAI v2 — Auth Router
Multi-provider OTP with automatic fallback chain:
  Twilio → 2Factor.in → MSG91 → Demo (OTP in response)
"""

import random
import string
import httpx
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from backend.database import get_db
from backend.models import User, OtpSession
from backend.config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name: str
    phone: str
    email: str | None = None
    language: str = "en"

class OtpRequest(BaseModel):
    phone: str

class OtpVerifyRequest(BaseModel):
    phone: str
    otp_code: str

class ProfileUpdateRequest(BaseModel):
    profile_json: dict


# ── Phone normalisation ───────────────────────────────────────────────────────

def _normalise_phone(phone: str) -> tuple[str, str]:
    """
    Returns (e164, ten_digit).
    e164 = '+919876543210'  (for Twilio)
    ten_digit = '9876543210' (for 2Factor / MSG91)
    """
    digits = "".join(c for c in phone if c.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    ten = digits[-10:] if len(digits) >= 10 else digits
    e164 = "+91" + ten
    return e164, ten


# ── SMS providers ─────────────────────────────────────────────────────────────

def _send_twilio(phone_e164: str, otp: str) -> bool:
    """
    Twilio Verify / SMS. Needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM.
    Free $15 trial credit — no DLT needed.
    Sign up: https://www.twilio.com/try-twilio
    """
    sid   = settings.TWILIO_ACCOUNT_SID
    token = settings.TWILIO_AUTH_TOKEN
    from_ = settings.TWILIO_FROM
    if not all([sid, token, from_]):
        return False
    try:
        resp = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data={
                "From": from_,
                "To":   phone_e164,
                "Body": f"Your SetuAI verification code is: {otp}. Valid for 10 minutes. Do not share.",
            },
            auth=(sid, token),
            timeout=8.0,
        )
        data = resp.json()
        if resp.status_code in (200, 201) and data.get("sid"):
            logger.info("[SMS/Twilio] OTP sent to {}****", phone_e164[-4:])
            return True
        logger.warning("[SMS/Twilio] Error: {}", data.get("message", resp.text[:80]))
        return False
    except Exception as e:
        logger.warning("[SMS/Twilio] Request failed: {}", e)
        return False


def _send_2factor(phone_ten: str, otp: str) -> bool:
    """
    2Factor.in OTP API — free 10 OTP/day, no DLT required for OTP category.
    Get API key: https://2factor.in → Sign up → My Account → API Details
    """
    api_key = settings.TWOFACTOR_API_KEY
    if not api_key:
        return False
    try:
        # Format: GET https://2factor.in/API/V1/{api_key}/SMS/{phone}/{otp}
        resp = httpx.get(
            f"https://2factor.in/API/V1/{api_key}/SMS/{phone_ten}/{otp}",
            timeout=8.0,
        )
        data = resp.json()
        if data.get("Status") == "Success":
            logger.info("[SMS/2Factor] OTP sent to {}****", phone_ten[-4:])
            return True
        logger.warning("[SMS/2Factor] Error: {}", data.get("Details", data))
        return False
    except Exception as e:
        logger.warning("[SMS/2Factor] Request failed: {}", e)
        return False


def _send_msg91(phone_ten: str, otp: str) -> bool:
    """
    MSG91 OTP API — 100 free SMS, no DLT for OTP.
    Get API key: https://msg91.com → Sign up → API Keys
    """
    auth_key  = settings.MSG91_AUTH_KEY
    sender_id = settings.MSG91_SENDER_ID or "SETUAI"
    if not auth_key:
        return False
    try:
        resp = httpx.post(
            "https://api.msg91.com/api/v5/otp",
            json={
                "authkey":    auth_key,
                "mobile":     "91" + phone_ten,
                "message":    f"Your SetuAI OTP is {otp}. Valid 10 minutes.",
                "sender":     sender_id,
                "otp":        otp,
                "otp_expiry": 10,
            },
            headers={"Content-Type": "application/json"},
            timeout=8.0,
        )
        data = resp.json()
        if data.get("type") == "success":
            logger.info("[SMS/MSG91] OTP sent to {}****", phone_ten[-4:])
            return True
        logger.warning("[SMS/MSG91] Error: {}", data.get("message", data))
        return False
    except Exception as e:
        logger.warning("[SMS/MSG91] Request failed: {}", e)
        return False


def _send_fast2sms(phone_ten: str, otp: str) -> bool:
    """Fast2SMS OTP route (requires website verification to be completed)."""
    api_key = settings.FAST2SMS_API_KEY
    if not api_key:
        return False
    try:
        resp = httpx.post(
            "https://www.fast2sms.com/dev/bulkV2",
            json={"route": "otp", "variables_values": otp, "numbers": phone_ten, "flash": "0"},
            headers={"authorization": api_key},
            timeout=8.0,
        )
        data = resp.json()
        if data.get("return") is True:
            logger.info("[SMS/Fast2SMS] OTP sent to {}****", phone_ten[-4:])
            return True
        logger.warning("[SMS/Fast2SMS] Error: {}", data.get("message", data))
        return False
    except Exception as e:
        logger.warning("[SMS/Fast2SMS] Request failed: {}", e)
        return False


def _send_otp_sms(phone: str, otp: str) -> tuple[bool, str]:
    """
    Try each provider in order. Return (success, provider_name).
    """
    e164, ten = _normalise_phone(phone)

    providers = [
        ("Twilio",    lambda: _send_twilio(e164, otp)),
        ("2Factor",   lambda: _send_2factor(ten, otp)),
        ("MSG91",     lambda: _send_msg91(ten, otp)),
        ("Fast2SMS",  lambda: _send_fast2sms(ten, otp)),
    ]

    for name, fn in providers:
        try:
            if fn():
                return True, name
        except Exception as e:
            logger.warning("[SMS] Provider {} threw: {}", name, e)

    return False, "none"


def _generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.phone == req.phone).first()
    if existing:
        existing.name     = req.name
        existing.email    = req.email
        existing.language = req.language
        db.commit()
        return {"user_id": existing.id, "message": "Profile updated", "is_new": False}
    user = User(name=req.name, phone=req.phone, email=req.email, language=req.language)
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"user_id": user.id, "message": "Registered successfully", "is_new": True}


@router.post("/otp/send")
def send_otp(req: OtpRequest, db: Session = Depends(get_db)):
    """
    Generate OTP and deliver via multi-provider fallback chain.
    Returns demo OTP in response only when all SMS providers fail.
    """
    otp     = _generate_otp()
    expires = datetime.utcnow() + timedelta(minutes=10)
    session = OtpSession(phone=req.phone, otp_code=otp, expires_at=expires)
    db.add(session)
    db.commit()

    force_demo = settings.OTP_DEMO_MODE

    sms_sent  = False
    provider  = "none"

    if not force_demo:
        sms_sent, provider = _send_otp_sms(req.phone, otp)

    response: dict = {"message": "OTP sent", "expires_in_minutes": 10}

    if sms_sent:
        _, ten = _normalise_phone(req.phone)
        masked = "*" * (len(ten) - 4) + ten[-4:]
        response.update({
            "demo_mode": False,
            "sms_sent":  True,
            "provider":  provider,
            "note":      f"OTP sent to +91{masked} via {provider}",
        })
        logger.info("[OTP] Delivered via {} to {}", provider, masked)
    else:
        # All providers failed — show OTP in response so demo still works
        response.update({
            "demo_mode": True,
            "sms_sent":  False,
            "otp_code":  otp,
            "note":      "Demo mode: no SMS provider configured. Add one of: TWILIO_ACCOUNT_SID, TWOFACTOR_API_KEY, or MSG91_AUTH_KEY to .env",
        })
        logger.warning("[OTP] All SMS providers failed — demo mode active")

    return response


@router.post("/otp/verify")
def verify_otp(req: OtpVerifyRequest, db: Session = Depends(get_db)):
    session = (
        db.query(OtpSession)
        .filter(OtpSession.phone == req.phone)
        .filter(OtpSession.otp_code == req.otp_code)
        .filter(OtpSession.is_used == False)           # noqa: E712
        .filter(OtpSession.expires_at > datetime.utcnow())
        .order_by(OtpSession.created_at.desc())
        .first()
    )
    if not session:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    session.is_used = True
    db.commit()
    user = db.query(User).filter(User.phone == req.phone).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found — register first")
    return {
        "verified":   True,
        "user_id":    user.id,
        "name":       user.name,
        "language":   user.language,
        "has_profile": bool(user.profile_json),
    }


@router.get("/users/{user_id}")
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    from backend.models import UserDocument
    doc_count = db.query(UserDocument).filter(UserDocument.user_id == user_id).count()
    return {
        "id":          user.id,
        "name":        user.name,
        "phone":       user.phone,
        "email":       user.email,
        "language":    user.language,
        "profile_json": user.profile_json,
        "doc_count":   doc_count,
        "created_at":  user.created_at.isoformat(),
        "has_profile": bool(user.profile_json),
    }


@router.put("/users/{user_id}/profile")
def update_profile(user_id: int, req: ProfileUpdateRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.profile_json = req.profile_json
    db.commit()
    return {"message": "Profile updated", "profile_json": user.profile_json}


@router.get("/users/{user_id}/documents")
def list_user_documents(user_id: int, db: Session = Depends(get_db)):
    from backend.models import UserDocument
    docs = (
        db.query(UserDocument)
        .filter(UserDocument.user_id == user_id)
        .order_by(UserDocument.uploaded_at.desc())
        .all()
    )
    return [
        {
            "id":            d.id,
            "doc_type":      d.doc_type,
            "filename":      d.file_path.split("/")[-1].split("\\")[-1] if d.file_path else "",
            "uploaded_at":   d.uploaded_at.isoformat(),
            "has_extraction": d.extraction_result is not None,
            "fields_found":  sum(
                1 for v in (d.extraction_result or {}).get("fields", {}).values()
                if v is not None
            ) if d.extraction_result else 0,
            "flags": (d.extraction_result or {}).get("flags", []),
        }
        for d in docs
    ]


@router.get("/users/{user_id}/matched-schemes")
def get_matched_schemes(user_id: int, limit: int = 24, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    from backend.models import Scheme
    from sqlalchemy import or_

    profile = user.profile_json or {}
    if not profile:
        schemes = db.query(Scheme).limit(limit).all()
        return {"matched": [_scheme_summary(s) for s in schemes], "match_basis": "popular", "profile_fields_used": [], "rag_matches": []}

    fields_used = []
    q = db.query(Scheme)

    income = _safe_int(profile.get("annual_income"))
    if income:
        fields_used.append("annual_income")
        q = q.filter(or_(Scheme.income_max == None, Scheme.income_max >= income))  # noqa: E711

    age = _safe_int(profile.get("age"))
    if age:
        fields_used.append("age")
        q = q.filter(or_(Scheme.age_min == None, Scheme.age_min <= age))           # noqa: E711
        q = q.filter(or_(Scheme.age_max == None, Scheme.age_max >= age))           # noqa: E711

    gender = (profile.get("gender") or "").lower()
    if gender in ("male", "female"):
        fields_used.append("gender")
        q = q.filter(or_(Scheme.gender_restriction == None, Scheme.gender_restriction == gender))  # noqa: E711

    state = profile.get("state")
    if state:
        fields_used.append("state")
        q = q.filter(or_(
            func.lower(Scheme.state) == "central",
            func.lower(Scheme.state).contains(state.lower()),
        ))

    matched = q.limit(limit).all()

    # RAG semantic matches
    rag_matches = []
    try:
        from backend.rag import retrieve_chunks
        query_str = _build_profile_query(profile)
        if query_str:
            chunks = retrieve_chunks(query=query_str, n_results=12)
            seen = set(s.scheme_id for s in matched)
            for chunk in chunks:
                sid = chunk.get("scheme_id")
                if sid and sid not in seen:
                    seen.add(sid)
                    obj = db.query(Scheme).filter(Scheme.scheme_id == sid).first()
                    if obj:
                        rag_matches.append({
                            **_scheme_summary(obj),
                            "match_type":  "semantic",
                            "rag_snippet": chunk.get("text", "")[:160],
                            "relevance":   round(1 - chunk.get("distance", 1), 2),
                        })
    except Exception as e:
        logger.warning("[MatchedSchemes] RAG failed: {}", e)

    return {
        "matched":             [{"match_type": "structured", **_scheme_summary(s)} for s in matched],
        "rag_matches":         rag_matches[:8],
        "total_structured":    len(matched),
        "total_rag":           len(rag_matches),
        "match_basis":         "profile",
        "profile_fields_used": fields_used,
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _scheme_summary(s) -> dict:
    return {
        "id": s.id, "scheme_id": s.scheme_id, "name": s.name,
        "description": (s.description or "")[:280],
        "category": s.category, "state": s.state,
        "department": s.department, "official_link": s.official_link,
        "income_max": s.income_max, "age_min": s.age_min,
        "age_max": s.age_max, "gender_restriction": s.gender_restriction,
    }

def _safe_int(val) -> int | None:
    try:
        return int(float(str(val).replace(",", "")))
    except Exception:
        return None

def _build_profile_query(profile: dict) -> str:
    parts = []
    for key in ("occupation", "caste_category", "gender", "state", "farmer_type"):
        if profile.get(key): parts.append(str(profile[key]))
    if profile.get("annual_income"): parts.append("income " + str(profile["annual_income"]))
    if profile.get("age"):           parts.append("age " + str(profile["age"]))
    if profile.get("land_ownership") == "yes": parts.append("land owner")
    if profile.get("disability_status") == "yes": parts.append("disability")
    return " ".join(parts)

from sqlalchemy import func  # noqa: E402

import random
import string
import httpx
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from backend.database import get_db
from backend.models import User, OtpSession
from backend.config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name: str
    phone: str
    email: str | None = None
    language: str = "en"

class OtpRequest(BaseModel):
    phone: str

class OtpVerifyRequest(BaseModel):
    phone: str
    otp_code: str

class ProfileUpdateRequest(BaseModel):
    profile_json: dict


# ── SMS helper ───────────────────────────────────────────────────────────────

def _send_sms_fast2sms(phone: str, otp: str) -> bool:
    """
    Send OTP via Fast2SMS Bulk Route (free tier).
    Returns True if sent successfully, False on any error.
    Get your free API key at https://fast2sms.com → Settings → API Details
    """
    # Normalise phone: strip +91 / country code, keep 10 digits
    digits = "".join(c for c in phone if c.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) != 10:
        logger.warning("[SMS] Invalid phone number format: {}", phone)
        return False

    api_key = settings.FAST2SMS_API_KEY
    if not api_key:
        return False

    try:
        payload = {
            "route": "otp",
            "variables_values": otp,
            "numbers": digits,
            "flash": "0",
        }
        headers = {"authorization": api_key, "Content-Type": "application/json"}
        resp = httpx.post(
            "https://www.fast2sms.com/dev/bulkV2",
            json=payload,
            headers=headers,
            timeout=8.0,
        )
        data = resp.json()
        if data.get("return") is True:
            logger.info("[SMS] OTP sent to {} via Fast2SMS", digits[-4:].rjust(10, "*"))
            return True
        else:
            logger.warning("[SMS] Fast2SMS error: {}", data.get("message", data))
            return False
    except Exception as e:
        logger.warning("[SMS] Fast2SMS request failed: {}", e)
        return False


def _generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.phone == req.phone).first()
    if existing:
        existing.name = req.name
        existing.email = req.email
        existing.language = req.language
        db.commit()
        return {"user_id": existing.id, "message": "Profile updated", "is_new": False}

    user = User(name=req.name, phone=req.phone, email=req.email, language=req.language)
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"user_id": user.id, "message": "Registered successfully", "is_new": True}


@router.post("/otp/send")
def send_otp(req: OtpRequest, db: Session = Depends(get_db)):
    """
    Generate OTP and send via Fast2SMS if API key is configured.
    Falls back to demo mode (OTP in response) when key is absent or demo mode is on.
    """
    otp     = _generate_otp()
    expires = datetime.utcnow() + timedelta(minutes=10)

    session = OtpSession(phone=req.phone, otp_code=otp, expires_at=expires)
    db.add(session)
    db.commit()

    demo_mode = settings.OTP_DEMO_MODE or not settings.FAST2SMS_API_KEY
    sms_sent  = False

    if not demo_mode:
        sms_sent = _send_sms_fast2sms(req.phone, otp)
        if not sms_sent:
            # SMS failed — fall back to demo so the app still works
            logger.warning("[OTP] SMS delivery failed — falling back to demo mode")
            demo_mode = True

    response: dict = {"message": "OTP sent", "expires_in_minutes": 10}

    if demo_mode:
        # Return OTP in response so demo/dev can proceed without a phone
        response["otp_code"]  = otp
        response["demo_mode"] = True
        response["sms_sent"]  = False
        response["note"]      = (
            "Demo mode: OTP shown here. "
            "Add FAST2SMS_API_KEY to .env for real SMS delivery."
        )
    else:
        response["demo_mode"] = False
        response["sms_sent"]  = True
        response["note"]      = f"OTP sent to {req.phone[-4:].rjust(len(req.phone), '*')}"

    return response


@router.post("/otp/verify")
def verify_otp(req: OtpVerifyRequest, db: Session = Depends(get_db)):
    session = (
        db.query(OtpSession)
        .filter(OtpSession.phone == req.phone)
        .filter(OtpSession.otp_code == req.otp_code)
        .filter(OtpSession.is_used == False)           # noqa: E712
        .filter(OtpSession.expires_at > datetime.utcnow())
        .order_by(OtpSession.created_at.desc())
        .first()
    )

    if not session:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    session.is_used = True
    db.commit()

    user = db.query(User).filter(User.phone == req.phone).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found — register first")

    return {
        "verified": True,
        "user_id":  user.id,
        "name":     user.name,
        "language": user.language,
        "has_profile": bool(user.profile_json),
    }


@router.get("/users/{user_id}")
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Count uploaded documents
    from backend.models import UserDocument
    doc_count = db.query(UserDocument).filter(UserDocument.user_id == user_id).count()

    return {
        "id":           user.id,
        "name":         user.name,
        "phone":        user.phone,
        "email":        user.email,
        "language":     user.language,
        "profile_json": user.profile_json,
        "doc_count":    doc_count,
        "created_at":   user.created_at.isoformat(),
        "has_profile":  bool(user.profile_json),
    }


@router.put("/users/{user_id}/profile")
def update_profile(user_id: int, req: ProfileUpdateRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.profile_json = req.profile_json
    db.commit()
    return {"message": "Profile updated", "profile_json": user.profile_json}


@router.get("/users/{user_id}/documents")
def list_user_documents(user_id: int, db: Session = Depends(get_db)):
    """List all uploaded documents for a user with extraction summaries."""
    from backend.models import UserDocument
    docs = (
        db.query(UserDocument)
        .filter(UserDocument.user_id == user_id)
        .order_by(UserDocument.uploaded_at.desc())
        .all()
    )
    return [
        {
            "id":            d.id,
            "doc_type":      d.doc_type,
            "filename":      d.file_path.split("/")[-1].split("\\")[-1] if d.file_path else "",
            "uploaded_at":   d.uploaded_at.isoformat(),
            "has_extraction": d.extraction_result is not None,
            "fields_found":  sum(
                1 for v in (d.extraction_result or {}).get("fields", {}).values()
                if v is not None
            ) if d.extraction_result else 0,
            "flags":         (d.extraction_result or {}).get("flags", []),
        }
        for d in docs
    ]


@router.get("/users/{user_id}/matched-schemes")
def get_matched_schemes(
    user_id: int,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """
    Return schemes that structurally match this user's confirmed profile.
    Uses the merged profile_json for deterministic filtering (income, age, gender, state).
    Also returns semantic RAG matches based on the profile.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    profile  = user.profile_json or {}
    if not profile:
        # No profile yet — return popular schemes
        from backend.models import Scheme
        schemes = db.query(Scheme).limit(limit).all()
        return {
            "matched": [_scheme_summary(s) for s in schemes],
            "match_basis": "popular",
            "profile_fields_used": [],
        }

    from backend.models import Scheme
    from sqlalchemy import or_, and_
    fields_used = []

    q = db.query(Scheme)

    # ── Income filter ─────────────────────────────────────────────
    income = _safe_int(profile.get("annual_income"))
    if income:
        fields_used.append("annual_income")
        q = q.filter(
            or_(Scheme.income_max == None, Scheme.income_max >= income)  # noqa: E711
        )

    # ── Age filter ────────────────────────────────────────────────
    age = _safe_int(profile.get("age"))
    if age:
        fields_used.append("age")
        q = q.filter(
            or_(Scheme.age_min == None, Scheme.age_min <= age)           # noqa: E711
        ).filter(
            or_(Scheme.age_max == None, Scheme.age_max >= age)           # noqa: E711
        )

    # ── Gender filter ─────────────────────────────────────────────
    gender = (profile.get("gender") or "").lower()
    if gender in ("male", "female"):
        fields_used.append("gender")
        q = q.filter(
            or_(
                Scheme.gender_restriction == None,                        # noqa: E711
                Scheme.gender_restriction == gender,
            )
        )

    # ── State filter (include central + user's state) ─────────────
    state = profile.get("state")
    if state:
        fields_used.append("state")
        q = q.filter(
            or_(
                func.lower(Scheme.state) == "central",
                func.lower(Scheme.state).contains(state.lower()),
            )
        )

    matched_schemes = q.limit(limit).all()

    # ── Semantic RAG match using profile summary ──────────────────
    rag_matches = []
    try:
        from backend.rag import retrieve_chunks
        profile_query = _build_profile_query(profile)
        if profile_query:
            chunks = retrieve_chunks(query=profile_query, n_results=10)
            seen   = set(s.scheme_id for s in matched_schemes)
            for chunk in chunks:
                sid = chunk.get("scheme_id")
                if sid and sid not in seen:
                    seen.add(sid)
                    scheme_obj = db.query(Scheme).filter(Scheme.scheme_id == sid).first()
                    if scheme_obj:
                        rag_matches.append({
                            **_scheme_summary(scheme_obj),
                            "match_type":  "semantic",
                            "rag_snippet": chunk.get("text", "")[:160],
                            "relevance":   round(1 - chunk.get("distance", 1), 2),
                        })
    except Exception as e:
        logger.warning("[MatchedSchemes] RAG match failed: {}", e)

    return {
        "matched": [
            {**_scheme_summary(s), "match_type": "structured"}
            for s in matched_schemes
        ],
        "rag_matches":         rag_matches[:8],
        "total_structured":    len(matched_schemes),
        "total_rag":           len(rag_matches),
        "match_basis":         "profile",
        "profile_fields_used": fields_used,
        "profile_summary":     _build_profile_query(profile),
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _scheme_summary(s) -> dict:
    return {
        "id":          s.id,
        "scheme_id":   s.scheme_id,
        "name":        s.name,
        "description": (s.description or "")[:280],
        "category":    s.category,
        "state":       s.state,
        "department":  s.department,
        "official_link": s.official_link,
        "income_max":  s.income_max,
        "age_min":     s.age_min,
        "age_max":     s.age_max,
        "gender_restriction": s.gender_restriction,
    }


def _safe_int(val) -> int | None:
    try:
        return int(float(str(val).replace(",", "")))
    except Exception:
        return None


def _build_profile_query(profile: dict) -> str:
    """Build a natural language query string from profile fields for RAG."""
    parts = []
    if profile.get("occupation"):     parts.append(profile["occupation"])
    if profile.get("caste_category"): parts.append(profile["caste_category"] + " category")
    if profile.get("gender"):         parts.append(profile["gender"])
    if profile.get("state"):          parts.append(profile["state"])
    if profile.get("farmer_type"):    parts.append(profile["farmer_type"] + " farmer")
    if profile.get("annual_income"):
        parts.append("income " + str(profile["annual_income"]))
    if profile.get("age"):
        parts.append("age " + str(profile["age"]))
    if profile.get("land_ownership") == "yes":
        parts.append("land owner")
    if profile.get("disability_status") == "yes":
        parts.append("person with disability")
    return " ".join(parts) if parts else ""


# sqlalchemy func needed for state filter
from sqlalchemy import func  # noqa: E402 (import at end to avoid circular)
