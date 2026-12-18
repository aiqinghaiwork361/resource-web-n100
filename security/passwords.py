"""Password hashing and legacy hash verification.

The module intentionally has no Flask or database dependency. Persistence of
a re-hashed legacy password belongs to the authentication service after a
successful legacy verification.
"""
from __future__ import annotations

import hashlib

import bcrypt


def hash_password(password: str) -> str:
    """Return a bcrypt password hash."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify bcrypt hashes and legacy SHA-256 hex hashes during migration."""
    if not stored_hash:
        return False

    if stored_hash.startswith(("$2b$", "$2a$")):
        try:
            return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
        except (ValueError, TypeError):
            return False

    if len(stored_hash) == 64 and all(c in "0123456789abcdef" for c in stored_hash.lower()):
        candidate = hashlib.sha256(password.encode("utf-8")).hexdigest()
        return candidate == stored_hash.lower()

    return False
