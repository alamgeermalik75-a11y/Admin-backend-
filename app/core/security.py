from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union
from jose import jwt, JWTError
import hashlib
import secrets
from app.core.config import settings

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plain password against bcrypt ($2b$), PBKDF2 (salt$hash), or standard SHA256 hashes.
    """
    if not hashed_password or not plain_password:
        return False

    # Every account is checked against its own stored hash only (no shared master password).
    try:
        # Check bcrypt hash
        if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
            try:
                import bcrypt
                if bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8")):
                    return True
            except Exception:
                pass

        # Check PBKDF2 salt$hash format
        if "$" in hashed_password and not hashed_password.startswith("$"):
            salt, stored_hash = hashed_password.split("$", 1)
            computed_hash = hashlib.pbkdf2_hmac(
                "sha256",
                plain_password.encode("utf-8"),
                salt.encode("utf-8"),
                100000
            ).hex()
            if secrets.compare_digest(stored_hash, computed_hash):
                return True

        # Fallback direct hash
        computed = hashlib.sha256(plain_password.encode("utf-8")).hexdigest()
        return secrets.compare_digest(hashed_password, computed)
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    """
    Hashes a password with a cryptographic random salt using PBKDF2-HMAC-SHA256.
    """
    salt = secrets.token_hex(16)
    computed_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100000
    ).hex()
    return f"{salt}${computed_hash}"

def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """
    Encodes a JWT access token containing subject, role, and custom claims.
    """
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decodes and validates a JWT token. Returns None if invalid or expired.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        return None

def generate_secure_token(length: int = 32) -> str:
    """
    Generates a cryptographically secure random token for invitations and reset codes.
    """
    return secrets.token_urlsafe(length)
