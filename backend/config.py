"""
SetuAI v2 — Configuration Module
Loads environment variables and provides typed config to the app.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
load_dotenv(Path(__file__).parent.parent / ".env")


class Settings:
    # Gemini
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    EMBEDDING_BACKEND: str = os.getenv("EMBEDDING_BACKEND", "gemini-embedding-001")

    # ChromaDB
    CHROMA_PERSIST_PATH: str = os.getenv(
        "CHROMA_PERSIST_PATH",
        str(Path(__file__).parent / "data" / "chroma_store"),
    )
    CHROMA_COLLECTION_NAME: str = os.getenv("CHROMA_COLLECTION_NAME", "gov_schemes")

    # SQLite
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{Path(__file__).parent / 'data' / 'setuai.db'}",
    )

    # File uploads
    UPLOAD_DIR: str = os.getenv(
        "UPLOAD_DIR",
        str(Path(__file__).parent / "data" / "uploads"),
    )

    # CORS
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:5500,http://localhost:5500",
        ).split(",")
    ]

    # Fast2SMS
    FAST2SMS_API_KEY: str = os.getenv("FAST2SMS_API_KEY", "")

    # Twilio (most reliable, $15 free — https://twilio.com/try-twilio)
    TWILIO_ACCOUNT_SID: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN:  str = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM:        str = os.getenv("TWILIO_FROM", "")      # Your Twilio number e.g. +14155552671

    # 2Factor.in (free 10 OTP/day, India only, no DLT — https://2factor.in)
    TWOFACTOR_API_KEY:  str = os.getenv("TWOFACTOR_API_KEY", "")

    # MSG91 (100 free SMS — https://msg91.com)
    MSG91_AUTH_KEY:     str = os.getenv("MSG91_AUTH_KEY", "")
    MSG91_SENDER_ID:    str = os.getenv("MSG91_SENDER_ID", "SETUAI")

    OTP_DEMO_MODE: bool = os.getenv("OTP_DEMO_MODE", "false").lower() == "true"

    # HuggingFace
    HF_TOKEN: str = os.getenv("HF_TOKEN", "")

    # Environment
    APP_ENV: str = os.getenv("APP_ENV", "development")

    @property
    def is_dev(self) -> bool:
        return self.APP_ENV == "development"

    def validate(self) -> None:
        """Warn about missing optional config."""
        if not self.GEMINI_API_KEY:
            print(
                "[WARNING] GEMINI_API_KEY is not set. "
                "LLM calls will fail. Set it in your .env file."
            )


settings = Settings()
