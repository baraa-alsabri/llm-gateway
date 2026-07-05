import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status

from . import config


def fernet() -> Fernet:
    key = config.settings.ENCRYPTION_KEY
    return Fernet(key if isinstance(key, bytes) else key.encode())


def decrypt_key(encrypted_key: str) -> str:
    try:
        token = encrypted_key.encode() if isinstance(encrypted_key, str) else encrypted_key
        return fernet().decrypt(token).decode("utf-8")
    except InvalidToken:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Provider key decryption failed.",
        )


def mask(s: str, visible: int = 12) -> str:
    """Return first `visible` chars followed by '...' for display."""
    return s[:visible] + "..." if len(s) > visible else s


def generate_gateway_key() -> str:
    """Generate a gateway API key: sk-<48 random hex chars> (51 chars total)."""
    return "sk-" + secrets.token_hex(24)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
