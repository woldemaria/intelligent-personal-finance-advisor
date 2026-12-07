import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone, timedelta
from cryptography.fernet import Fernet
from app.core.config import settings

SECRET_PATTERNS = [
    re.compile(r"(?i)(password|passwd|pwd|pin|otp|api[_-]?key|secret|bearer|token)\s*[:=]\s*\S+"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
    re.compile(r"\b\d{4,6}\b(?=.*\b(otp|pin)\b)", re.IGNORECASE),
]

def contains_sensitive_secret(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS)

def redact_secrets(text: str) -> str:
    redacted = text
    for p in SECRET_PATTERNS:
        redacted = p.sub("[REDACTED_SECRET]", redacted)
    return redacted

def _derive_fernet_key() -> bytes:
    if settings.token_enc_key:
        return settings.token_enc_key.encode("utf-8")
    digest = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

_fernet = Fernet(_derive_fernet_key())

def encrypt_secret(plaintext: str) -> str:
    return _fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

def decrypt_secret(ciphertext: str) -> str:
    return _fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")

def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"{salt}${dk.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        salt, hex_dk = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored)

def sign_payload(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()

def verify_signature(secret: str, payload: str, signature: str) -> bool:
    expected = sign_payload(secret, payload)
    return hmac.compare_digest(expected, signature)

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

def generate_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"

def expiry_from_now(minutes: int = 5) -> datetime:
    return utc_now() + timedelta(minutes=minutes)
