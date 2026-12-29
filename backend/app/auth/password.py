"""Password hashing helpers implemented with the Python standard library.

PBKDF2-HMAC-SHA256 is deliberately used instead of a fast general-purpose hash.
The encoded value includes its algorithm, iteration count and random salt so
parameters can be upgraded without storing or exposing plaintext passwords.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 600_000
MAX_VERIFY_ITERATIONS = 5_000_000
SALT_BYTES = 16
MAX_SALT_BYTES = 64
KEY_BYTES = 32


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.b64decode(
        value + padding,
        altchars=b"-_",
        validate=True,
    )


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
        dklen=KEY_BYTES,
    )


_DUMMY_SALT = b"invalid-user-salt"
_DUMMY_DIGEST = _derive(
    "invalid-account-timing-protection-7d32f91a",
    _DUMMY_SALT,
    ITERATIONS,
)


def hash_password(password: str) -> str:
    """Hash a non-empty password with a cryptographically random salt."""

    if not isinstance(password, str) or not password:
        raise ValueError("Password cannot be empty.")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _derive(password, salt, ITERATIONS)
    return f"{ALGORITHM}${ITERATIONS}${_encode(salt)}${_encode(digest)}"


def verify_and_update_password(
    password: str,
    stored_hash: str,
) -> tuple[bool, str | None]:
    """Verify a password and return a replacement hash when rehash is needed."""

    if not isinstance(password, str):
        return False, None
    if not stored_hash:
        candidate = _derive(password, _DUMMY_SALT, ITERATIONS)
        hmac.compare_digest(candidate, _DUMMY_DIGEST)
        return False, None
    try:
        algorithm, raw_iterations, raw_salt, raw_digest = stored_hash.split("$")
        iterations = int(raw_iterations)
        salt = _decode(raw_salt)
        expected = _decode(raw_digest)
        if (
            algorithm != ALGORITHM
            or iterations <= 0
            or iterations > MAX_VERIFY_ITERATIONS
            or not salt
            or len(salt) > MAX_SALT_BYTES
            or len(expected) != KEY_BYTES
        ):
            raise ValueError("Unsupported password hash.")
        candidate = _derive(password, salt, iterations)
    except (OverflowError, TypeError, ValueError):
        return False, None
    valid = hmac.compare_digest(candidate, expected)
    if not valid:
        return False, None
    needs_rehash = iterations < ITERATIONS or len(salt) < SALT_BYTES
    return True, hash_password(password) if needs_rehash else None


def verify_password(password: str, stored_hash: str) -> bool:
    """Return whether ``password`` matches ``stored_hash``."""

    valid, _ = verify_and_update_password(password, stored_hash)
    return valid


# Conventional alias retained for concise use in user-creation services.
get_password_hash = hash_password
