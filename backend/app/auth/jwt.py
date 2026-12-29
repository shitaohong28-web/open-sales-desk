"""JWT access-token creation and validation.

The signing secret is deliberately required at runtime. Deployments must set
``JWT_SECRET_KEY`` instead of relying on a predictable fallback value.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")

JWT_ALGORITHM = "HS256"
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES = 480
SECRET_ENV_NAME = "JWT_SECRET_KEY"
EXPIRY_ENV_NAME = "JWT_ACCESS_TOKEN_EXPIRE_MINUTES"
REQUIRED_CLAIMS = ("sub", "ver", "iat", "exp", "jti")
MAX_ACCESS_TOKEN_LENGTH = 16_384


class JWTConfigurationError(RuntimeError):
    """Raised when JWT runtime configuration is missing or invalid."""


class JWTTokenError(ValueError):
    """Raised when an access token cannot be trusted."""


def get_jwt_secret() -> str:
    """Return the configured signing secret.

    A missing secret is a deployment error rather than an authentication
    failure, so callers can surface it as a server configuration problem.
    """

    secret = os.getenv(SECRET_ENV_NAME, "").strip()
    if not secret:
        raise JWTConfigurationError(
            f"{SECRET_ENV_NAME} must be configured before issuing JWT tokens."
        )
    if len(secret.encode("utf-8")) < 32:
        raise JWTConfigurationError(
            f"{SECRET_ENV_NAME} must contain at least 32 bytes."
        )
    return secret


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.b64decode(
            value + padding,
            altchars=b"-_",
            validate=True,
        )
    except (ValueError, TypeError) as exc:
        raise JWTTokenError("Access token encoding is invalid.") from exc


def get_access_token_expire_minutes() -> int:
    """Read and validate the access-token lifetime from the environment."""

    raw_value = os.getenv(
        EXPIRY_ENV_NAME,
        str(DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES),
    ).strip()
    try:
        minutes = int(raw_value)
    except ValueError as exc:
        raise JWTConfigurationError(
            f"{EXPIRY_ENV_NAME} must be a positive integer."
        ) from exc
    if minutes <= 0:
        raise JWTConfigurationError(
            f"{EXPIRY_ENV_NAME} must be a positive integer."
        )
    return minutes


def create_access_token(
    subject: int | str,
    token_version: int = 0,
    expires_delta: timedelta | None = None,
    additional_claims: dict[str, Any] | None = None,
) -> str:
    """Create a signed access token for a database user.

    Required security claims always override values from ``additional_claims``
    so callers cannot accidentally replace the subject, version, timestamps,
    or token identifier.
    """

    subject_value = str(subject).strip()
    if not subject_value:
        raise ValueError("JWT subject cannot be empty.")
    if (
        isinstance(token_version, bool)
        or not isinstance(token_version, int)
        or token_version < 0
    ):
        raise ValueError("token_version must be a non-negative integer.")

    now = datetime.now(timezone.utc)
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=get_access_token_expire_minutes())
    )
    if lifetime.total_seconds() <= 0:
        raise ValueError("Access-token lifetime must be positive.")

    payload: dict[str, Any] = dict(additional_claims or {})
    payload.update(
        {
            "sub": subject_value,
            "ver": int(token_version),
            "iat": int(now.timestamp()),
            "exp": int((now + lifetime).timestamp()),
            "jti": uuid4().hex,
        }
    )
    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    header_segment = _base64url_encode(
        json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    payload_segment = _base64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    signature = hmac.new(
        get_jwt_secret().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    return f"{header_segment}.{payload_segment}.{_base64url_encode(signature)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate and decode a JWT access token."""

    if not token or not token.strip():
        raise JWTTokenError("Access token is missing.")
    if len(token) > MAX_ACCESS_TOKEN_LENGTH:
        raise JWTTokenError("Access token is too large.")
    try:
        header_segment, payload_segment, signature_segment = token.strip().split(".")
        header = json.loads(_base64url_decode(header_segment))
        payload = json.loads(_base64url_decode(payload_segment))
        signature = _base64url_decode(signature_segment)
    except (ValueError, TypeError, json.JSONDecodeError, JWTTokenError) as exc:
        raise JWTTokenError("Access token is invalid or expired.") from exc
    if not isinstance(header, dict) or header != {
        "alg": JWT_ALGORITHM,
        "typ": "JWT",
    }:
        raise JWTTokenError("Access token header is invalid.")
    if not isinstance(payload, dict):
        raise JWTTokenError("Access token payload is invalid.")

    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    expected_signature = hmac.new(
        get_jwt_secret().encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(signature, expected_signature):
        raise JWTTokenError("Access token signature is invalid.")

    if any(claim not in payload for claim in REQUIRED_CLAIMS):
        raise JWTTokenError("Access token is missing required claims.")
    now = int(time.time())
    issued_at = payload.get("iat")
    expires_at = payload.get("exp")
    if (
        isinstance(issued_at, bool)
        or not isinstance(issued_at, int)
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
        or issued_at > now + 60
        or expires_at <= now
        or expires_at <= issued_at
    ):
        raise JWTTokenError("Access token is invalid or expired.")

    subject = payload.get("sub")
    token_version = payload.get("ver")
    token_id = payload.get("jti")
    if not isinstance(subject, str) or not subject.strip():
        raise JWTTokenError("Access token subject is invalid.")
    if (
        isinstance(token_version, bool)
        or not isinstance(token_version, int)
        or token_version < 0
    ):
        raise JWTTokenError("Access token version is invalid.")
    if not isinstance(token_id, str) or not token_id.strip():
        raise JWTTokenError("Access token identifier is invalid.")
    return payload
