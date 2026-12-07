"""Password hashing and JWT helpers. tenant_id lives in the signed token, never in user input."""
import hashlib
import hmac
import os
import time

import jwt

from . import config


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt), stored)


def create_token(user_id: int, tenant_id: int, role: str) -> str:
    now = int(time.time())
    payload = {"sub": str(user_id), "tid": tenant_id, "role": role,
               "iat": now, "exp": now + config.JWT_TTL_MINUTES * 60}
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> dict:
    return jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
