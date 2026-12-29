"""Small, transaction-friendly helpers for immutable operation audit logs."""

from __future__ import annotations

import json
from contextvars import ContextVar
from datetime import date, datetime
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from .models import AuditLog, User


SENSITIVE_KEY_PARTS = {
    "access_token",
    "api_key",
    "authorization",
    "encrypted_token",
    "jwt",
    "password",
    "password_hash",
    "refresh_token",
    "secret",
    "token",
}
MAX_AUDIT_STRING = 2_000
_request_ip: ContextVar[str] = ContextVar("audit_request_ip", default="")


def set_audit_ip(ip_address: str):
    return _request_ip.set((ip_address or "")[:45])


def reset_audit_ip(token) -> None:
    _request_ip.reset(token)


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def sanitize_audit_data(value: Any, key: str = "") -> Any:
    """Recursively redact credentials and bound stored string sizes."""

    normalized_key = key.lower()
    if any(part in normalized_key for part in SENSITIVE_KEY_PARTS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {
            str(item_key): sanitize_audit_data(item_value, str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize_audit_data(item) for item in value]
    if isinstance(value, str) and len(value) > MAX_AUDIT_STRING:
        return value[:MAX_AUDIT_STRING] + "…[truncated]"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def model_snapshot(instance: Any, fields: Iterable[str]) -> dict[str, Any]:
    return {
        field: sanitize_audit_data(getattr(instance, field, None), field)
        for field in fields
    }


def record_audit(
    db: Session,
    user: Optional[User],
    action: str,
    resource_type: str,
    resource_id: int | str | None = None,
    before_data: Optional[dict[str, Any]] = None,
    after_data: Optional[dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    """Add an audit row to the caller's current transaction without committing."""

    before = sanitize_audit_data(before_data or {})
    after = sanitize_audit_data(after_data or {})
    before_json = json.dumps(before, ensure_ascii=False, default=_json_default)
    after_json = json.dumps(after, ensure_ascii=False, default=_json_default)
    log = AuditLog(
        user_id=user.id if user is not None else None,
        action=action.strip().upper()[:100],
        resource_type=resource_type.strip().upper()[:80],
        resource_id=str(resource_id or "")[:100],
        before_data=before_json,
        after_data=after_json,
        old_value=before_json,
        new_value=after_json,
        ip_address=(ip_address if ip_address is not None else _request_ip.get())[:45],
    )
    db.add(log)
    return log


def parse_audit_json(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
