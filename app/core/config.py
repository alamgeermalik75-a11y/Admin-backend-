import hashlib
import logging
import secrets
from typing import List, Union
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AnyHttpUrl, field_validator
import json

class Settings(BaseSettings):
    PROJECT_NAME: str = "SpeechEasy Admin API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # JWT Security. No default: set SECRET_KEY in .env (development) or the host's environment (production).
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours

    # Database & Supabase (Backend only for Secret/Service Role key)
    SUPABASE_URL: str = "https://mock.supabase.co"
    SUPABASE_SERVICE_ROLE_KEY: str = "mock-supabase-key"
    SUPABASE_PUBLISHABLE_KEY: str = ""
    DATABASE_URL: str = "sqlite:///./speecheasy.db"

    # CORS Origins
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5248",
        "https://localhost:7148",
        "http://localhost:5000",
        "http://localhost:3000"
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",")]
        elif isinstance(v, str) and v.startswith("["):
            return json.loads(v)
        elif isinstance(v, list):
            return v
        return []

    # SMTP / Gmail App Password Email Configuration
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_FROM_NAME: str = "SpeechEasy Admin Portal"
    SMTP_USE_TLS: bool = True
    # Public address of the TherapyAdminHub Admin Panel (used in invitation / reset emails)
    FRONTEND_URL: str = "http://localhost:5000"

    # Google OAuth (Login only)
    GOOGLE_CLIENT_ID: str = ""

    # Firebase Firestore (Urdu Alphabet Content)
    FIREBASE_CREDENTIALS_PATH: str = ""

    # Live synchronization of user/therapist data from Supabase (seconds between refreshes)
    LIVE_SYNC_INTERVAL_SECONDS: int = 5

    # Initial Super Admin Seed
    INITIAL_SUPER_ADMIN_EMAIL: str = "superadmin@speakeasy.internal"
    INITIAL_SUPER_ADMIN_PASSWORD: str = ""
    INITIAL_SUPER_ADMIN_NAME: str = "Chief Clinical Officer"

    # Optional password for the built-in demo admin (development only; never created in production)
    DEMO_ADMIN_PASSWORD: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() in ("production", "prod")


# SHA-256 of credentials that were once published in source/SQL files; they must never be used in production.
_PUBLISHED_PASSWORD_HASHES = {
    "bdff3267431f0331c546b78b82694f78d6a704e0c92b0745064b81933995f3ca",
    "c442a96cffce3a8e07182bea1454c3553be8f4e5f30f2fe699415704dbbdc1d9",
}
_PUBLISHED_SECRET_KEY_HASHES = {
    "ebc61e34c51ceccccca6115a063dc8af76ece8cfdb0da8b3354e5a7ac936ea08",
}

logger = logging.getLogger("speecheasy.config")


def validate_settings(cfg: "Settings") -> None:
    """Fails fast on unsafe production configuration; fills development gaps with safe local values."""
    problems = []
    if cfg.is_production:
        if len(cfg.SECRET_KEY) < 32 or hashlib.sha256(cfg.SECRET_KEY.encode()).hexdigest() in _PUBLISHED_SECRET_KEY_HASHES:
            problems.append("SECRET_KEY must be set to a new random value of at least 32 characters.")
        pwd = cfg.INITIAL_SUPER_ADMIN_PASSWORD
        if len(pwd) < 12 or hashlib.sha256(pwd.encode()).hexdigest() in _PUBLISHED_PASSWORD_HASHES:
            problems.append("INITIAL_SUPER_ADMIN_PASSWORD must be set to a new password of at least 12 characters.")
        if not cfg.INITIAL_SUPER_ADMIN_EMAIL.strip():
            problems.append("INITIAL_SUPER_ADMIN_EMAIL must be set.")
        if "mock" in cfg.SUPABASE_URL or "mock" in cfg.SUPABASE_SERVICE_ROLE_KEY:
            problems.append("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set.")
        if problems:
            raise RuntimeError("Unsafe production configuration:\n - " + "\n - ".join(problems))
        if not (cfg.SMTP_USER and cfg.SMTP_PASSWORD):
            logger.warning("SMTP is not configured: invitation and verification-code emails cannot be sent.")
    else:
        if not cfg.SECRET_KEY:
            # Development only: a per-process key (sign-ins end when the backend restarts).
            cfg.SECRET_KEY = secrets.token_urlsafe(48)
            logger.warning("SECRET_KEY is not set; using a temporary development key.")
        if not cfg.INITIAL_SUPER_ADMIN_PASSWORD:
            logger.warning("INITIAL_SUPER_ADMIN_PASSWORD is not set; the built-in super admin cannot sign in.")


settings = Settings()
validate_settings(settings)
