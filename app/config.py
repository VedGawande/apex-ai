"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_csv(raw_value: str) -> list[str]:
    """Split a comma-separated string into non-empty stripped items."""
    return [item.strip() for item in raw_value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Typed runtime configuration sourced from environment variables."""

    business_name: str
    secret_key: str
    admin_password: str
    database_path: Path
    knowledge_base_path: Path
    gemini_api_key: str
    gemini_model: str
    gemini_model_fallbacks: list[str]
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    admin_email: str
    email_webhook_url: str = ""
    rate_limit_max_requests: int = 5
    rate_limit_window_seconds: int = 3600

    @property
    def is_smtp_configured(self) -> bool:
        """Return True when required SMTP credentials and admin email are set."""
        return bool(
            self.smtp_host
            and self.smtp_port
            and self.smtp_user
            and self.smtp_password
            and self.admin_email
        )

    @property
    def is_email_configured(self) -> bool:
        """Return True when either HTTPS webhook relay or SMTP is configured."""
        return bool(self.email_webhook_url or self.is_smtp_configured)

    @property
    def all_gemini_models(self) -> list[str]:
        """Return primary model followed by unique fallback models."""
        candidates = [self.gemini_model, *self.gemini_model_fallbacks]
        seen: set[str] = set()
        ordered: list[str] = []
        for model in candidates:
            if model and model not in seen:
                seen.add(model)
                ordered.append(model)
        return ordered


def load_settings() -> Settings:
    """Read current environment variables into a Settings instance."""
    raw_db_path = os.getenv("DATABASE_PATH", "data/app.db").strip() or "data/app.db"
    db_path = Path(raw_db_path)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    raw_port = os.getenv("SMTP_PORT", "587").strip() or "587"
    try:
        smtp_port = int(raw_port)
    except ValueError:
        smtp_port = 587

    return Settings(
        business_name=os.getenv("BUSINESS_NAME", "Apex AI Academy").strip()
        or "Apex AI Academy",
        # Fallback secret only for local dev/test when SECRET_KEY is unset.
        secret_key=os.getenv("SECRET_KEY", "dev-only-insecure-secret-change-me").strip()
        or "dev-only-insecure-secret-change-me",
        admin_password=os.getenv("ADMIN_PASSWORD", "admin123").strip(),
        database_path=db_path,
        knowledge_base_path=BASE_DIR / "app" / "knowledge_base.json",
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        gemini_model_fallbacks=_parse_csv(os.getenv("GEMINI_MODEL_FALLBACKS", "")),
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=smtp_port,
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        admin_email=os.getenv("ADMIN_EMAIL", "").strip(),
        email_webhook_url=os.getenv("EMAIL_WEBHOOK_URL", "").strip(),
    )
