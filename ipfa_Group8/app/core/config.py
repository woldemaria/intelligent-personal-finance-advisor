import os
from pydantic import BaseModel

class Settings(BaseModel):
    app_name: str = "IPFA - Intelligent Personal Finance Advisor"
    srs_version: str = "1.2"
    environment: str = os.getenv("IPFA_ENV", "development")
    database_url: str = os.getenv("IPFA_DB_URL", "sqlite:///./ipfa.db")
    secret_key: str = os.getenv("IPFA_SECRET_KEY", "dev-only-change-in-prod-32bytes!!")
    token_enc_key: str = os.getenv("IPFA_TOKEN_ENC_KEY", "")
    ai_provider: str = os.getenv("IPFA_AI_PROVIDER", "openai_compatible")
    ai_base_url: str = os.getenv("IPFA_AI_BASE_URL", "https://api.openai.com/v1")
    ai_api_key: str = os.getenv("IPFA_AI_API_KEY", "")
    ai_model: str = os.getenv("IPFA_AI_MODEL", "gpt-4o-mini")
    ai_timeout_sec: float = float(os.getenv("IPFA_AI_TIMEOUT", "25.0"))
    ai_max_retries: int = int(os.getenv("IPFA_AI_MAX_RETRIES", "2"))
    bank_stale_minutes: int = int(os.getenv("IPFA_BANK_STALE_MINUTES", "60"))

settings = Settings()
