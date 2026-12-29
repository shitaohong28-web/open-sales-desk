"""FastAPI authentication and role/permission dependencies."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Final

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from .jwt import JWTTokenError, decode_access_token


ROLE_ADMIN: Final = "ADMIN"
ROLE_SALES_MANAGER: Final = "SALES_MANAGER"
ROLE_SALES: Final = "SALES"
VALID_ROLES: Final = frozenset(
    {ROLE_ADMIN, ROLE_SALES_MANAGER, ROLE_SALES}
)

PERMISSION_DASHBOARD_OWN: Final = "dashboard.own"
PERMISSION_DASHBOARD_TEAM: Final = "dashboard.team"
PERMISSION_USERS_READ: Final = "users.read"
PERMISSION_USERS_MANAGE: Final = "users.manage"
PERMISSION_CUSTOMERS_READ_OWN: Final = "customers.read_own"
PERMISSION_CUSTOMERS_READ_TEAM: Final = "customers.read_team"
PERMISSION_INQUIRIES_CREATE: Final = "inquiries.create"
PERMISSION_INQUIRIES_READ_OWN: Final = "inquiries.read_own"
PERMISSION_INQUIRIES_READ_TEAM: Final = "inquiries.read_team"
PERMISSION_INQUIRIES_UPDATE_OWN: Final = "inquiries.update_own"
PERMISSION_INQUIRIES_UPDATE_TEAM: Final = "inquiries.update_team"
PERMISSION_INQUIRIES_ASSIGN: Final = "inquiries.assign"
PERMISSION_FOLLOW_UPS_MANAGE_OWN: Final = "followups.manage_own"
PERMISSION_FOLLOW_UPS_MANAGE_TEAM: Final = "followups.manage_team"
PERMISSION_REPLIES_DRAFT_OWN: Final = "replies.draft_own"
PERMISSION_REPLIES_DRAFT_TEAM: Final = "replies.draft_team"
PERMISSION_REPLIES_APPROVE: Final = "replies.approve"
PERMISSION_PRODUCTS_READ: Final = "products.read"
PERMISSION_PRODUCTS_MATCH: Final = "products.match"
PERMISSION_PRODUCTS_MANAGE: Final = "products.manage"
PERMISSION_KNOWLEDGE_READ: Final = "knowledge.read"
PERMISSION_KNOWLEDGE_SEARCH: Final = "knowledge.search"
PERMISSION_KNOWLEDGE_MANAGE: Final = "knowledge.manage"
PERMISSION_EMAIL_DETECT: Final = "email.detect"
PERMISSION_EMAIL_READ_OWN: Final = "email.read_own"
PERMISSION_EMAIL_READ_TEAM: Final = "email.read_team"
PERMISSION_EMAIL_MANAGE: Final = "email.manage"
PERMISSION_AUDIT_READ: Final = "audit.read"
PERMISSION_TASK_JOBS_READ: Final = "task_jobs.read"
PERMISSION_TASK_JOBS_MANAGE: Final = "task_jobs.manage"

ALL_PERMISSIONS: Final = frozenset(
    {
        value
        for name, value in globals().copy().items()
        if name.startswith("PERMISSION_") and isinstance(value, str)
    }
)

_SALES_PERMISSIONS = frozenset(
    {
        PERMISSION_DASHBOARD_OWN,
        PERMISSION_CUSTOMERS_READ_OWN,
        PERMISSION_INQUIRIES_CREATE,
        PERMISSION_INQUIRIES_READ_OWN,
        PERMISSION_INQUIRIES_UPDATE_OWN,
        PERMISSION_FOLLOW_UPS_MANAGE_OWN,
        PERMISSION_REPLIES_DRAFT_OWN,
        PERMISSION_PRODUCTS_READ,
        PERMISSION_PRODUCTS_MATCH,
        PERMISSION_KNOWLEDGE_READ,
        PERMISSION_KNOWLEDGE_SEARCH,
        PERMISSION_EMAIL_DETECT,
        PERMISSION_EMAIL_READ_OWN,
    }
)

ROLE_PERMISSIONS: Final[dict[str, frozenset[str]]] = {
    ROLE_ADMIN: ALL_PERMISSIONS,
    ROLE_SALES_MANAGER: _SALES_PERMISSIONS
    | {
        PERMISSION_DASHBOARD_TEAM,
        PERMISSION_USERS_READ,
        PERMISSION_CUSTOMERS_READ_TEAM,
        PERMISSION_INQUIRIES_READ_TEAM,
        PERMISSION_INQUIRIES_UPDATE_TEAM,
        PERMISSION_INQUIRIES_ASSIGN,
        PERMISSION_FOLLOW_UPS_MANAGE_TEAM,
        PERMISSION_REPLIES_DRAFT_TEAM,
        PERMISSION_REPLIES_APPROVE,
        PERMISSION_EMAIL_READ_TEAM,
        PERMISSION_TASK_JOBS_READ,
        PERMISSION_AUDIT_READ,
    },
    ROLE_SALES: _SALES_PERMISSIONS,
}

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def _unauthorized(detail: str = "Authentication credentials are invalid.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Session = Depends(get_db),
) -> User:
    """Resolve an ACTIVE database user from a signed access token."""

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (JWTTokenError, KeyError, TypeError, ValueError) as exc:
        raise _unauthorized() from exc
    if user_id <= 0:
        raise _unauthorized()

    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    if user.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    database_version = getattr(user, "token_version", 0)
    if (
        isinstance(database_version, bool)
        or not isinstance(database_version, int)
        or database_version != payload["ver"]
    ):
        raise _unauthorized("Access token has been revoked.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def has_permission(user: User, permission: str) -> bool:
    """Return whether the user's current database role grants a permission."""

    return permission in ROLE_PERMISSIONS.get(user.role, frozenset())


def require_role(*roles: str) -> Callable[..., User]:
    """Build a dependency requiring one of the supplied roles."""

    normalized_roles = frozenset(role.strip().upper() for role in roles)
    if not normalized_roles:
        raise ValueError("At least one role is required.")
    unknown_roles = normalized_roles - VALID_ROLES
    if unknown_roles:
        raise ValueError(
            f"Unknown roles: {', '.join(sorted(unknown_roles))}"
        )

    def dependency(current_user: CurrentUser) -> User:
        if current_user.role not in normalized_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This operation is not allowed for the current role.",
            )
        return current_user

    return dependency


def require_permission(*permissions: str) -> Callable[..., User]:
    """Build a dependency requiring every supplied permission."""

    required_permissions = frozenset(
        permission.strip() for permission in permissions
    )
    if not required_permissions or "" in required_permissions:
        raise ValueError("At least one non-empty permission is required.")
    unknown_permissions = required_permissions - ALL_PERMISSIONS
    if unknown_permissions:
        raise ValueError(
            "Unknown permissions: "
            + ", ".join(sorted(unknown_permissions))
        )

    def dependency(current_user: CurrentUser) -> User:
        missing = [
            permission
            for permission in sorted(required_permissions)
            if not has_permission(current_user, permission)
        ]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required permission: " + ", ".join(missing),
            )
        return current_user

    return dependency
