"""
SetuAI v2 — SQLAlchemy ORM Models
"""

import json
from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Text,
    DateTime,
    Boolean,
    ForeignKey,
    JSON,
)
from sqlalchemy.orm import relationship
from backend.database import Base


class Scheme(Base):
    """
    Structured scheme data for deterministic rule-checking.
    Populated by the ingestion pipeline from the myScheme dataset.
    """

    __tablename__ = "schemes"

    id = Column(Integer, primary_key=True, index=True)
    scheme_id = Column(String(128), unique=True, index=True)  # slugified name
    name = Column(String(512), nullable=False)
    description = Column(Text)
    department = Column(String(256))
    category = Column(String(128))       # Agriculture, Education, Health, etc.
    state = Column(String(128))          # "Central" for national schemes
    official_link = Column(String(1024))

    # Structured eligibility fields (parsed from text during ingestion)
    income_max = Column(Float, nullable=True)    # Annual income ceiling (₹)
    age_min = Column(Integer, nullable=True)
    age_max = Column(Integer, nullable=True)
    gender_restriction = Column(String(32), nullable=True)  # "male" | "female" | null
    caste_categories = Column(String(512), nullable=True)   # JSON array as string
    occupation_types = Column(String(512), nullable=True)   # JSON array as string

    # Raw text sections (also stored in ChromaDB as chunks)
    raw_eligibility_text = Column(Text)
    raw_benefits_text = Column(Text)
    raw_application_text = Column(Text)
    raw_documents_text = Column(Text)

    # Ingestion metadata
    ingested_at = Column(DateTime, default=datetime.utcnow)
    embedding_model = Column(String(64))

    verifications = relationship("VerificationResult", back_populates="scheme")

    def get_caste_list(self) -> list[str]:
        if self.caste_categories:
            try:
                return json.loads(self.caste_categories)
            except Exception:
                return []
        return []


class User(Base):
    """Registered citizen user."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(256))
    phone = Column(String(16), unique=True, index=True)
    email = Column(String(256), nullable=True)
    language = Column(String(16), default="en")  # "en" | "kn"
    created_at = Column(DateTime, default=datetime.utcnow)

    # Confirmed profile from document extraction (JSON blob)
    profile_json = Column(JSON, nullable=True)

    documents = relationship("UserDocument", back_populates="user")
    verifications = relationship("VerificationResult", back_populates="user")


class UserDocument(Base):
    """Uploaded document image + extraction result."""

    __tablename__ = "user_documents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    doc_type = Column(String(64))       # "aadhaar" | "income_cert" | "other"
    file_path = Column(String(1024))    # local filesystem path
    extraction_result = Column(JSON, nullable=True)  # Extraction Agent output
    extracted_at = Column(DateTime, nullable=True)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="documents")


class OtpSession(Base):
    """Mock OTP sessions for login."""

    __tablename__ = "otp_sessions"

    id = Column(Integer, primary_key=True, index=True)
    phone = Column(String(16), index=True)
    otp_code = Column(String(6))
    is_used = Column(Boolean, default=False)
    expires_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class VerificationResult(Base):
    """Stored verification result for a user+scheme pair."""

    __tablename__ = "verification_results"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scheme_id = Column(Integer, ForeignKey("schemes.id"), nullable=False)

    # Orchestrator full output
    steps_json = Column(JSON)           # list of step dicts
    retrieved_context_json = Column(JSON)  # RAG chunks used
    final_result = Column(String(32))   # eligible | partially_eligible | not_eligible
    explanation = Column(Text)
    what_would_change_outcome = Column(Text)

    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="verifications")
    scheme = relationship("Scheme", back_populates="verifications")
