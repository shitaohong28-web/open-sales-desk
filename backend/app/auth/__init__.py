"""Enterprise authentication and RBAC primitives."""

from .dependencies import (
    ALL_PERMISSIONS,
    ROLE_ADMIN,
    ROLE_PERMISSIONS,
    ROLE_SALES,
    ROLE_SALES_MANAGER,
    CurrentUser,
    get_current_user,
    has_permission,
    oauth2_scheme,
    require_permission,
    require_role,
)
from .jwt import (
    JWTConfigurationError,
    JWTTokenError,
    create_access_token,
    decode_access_token,
    get_access_token_expire_minutes,
)
from .password import (
    get_password_hash,
    hash_password,
    verify_and_update_password,
    verify_password,
)

__all__ = [
    "ALL_PERMISSIONS",
    "CurrentUser",
    "JWTConfigurationError",
    "JWTTokenError",
    "ROLE_ADMIN",
    "ROLE_PERMISSIONS",
    "ROLE_SALES",
    "ROLE_SALES_MANAGER",
    "create_access_token",
    "decode_access_token",
    "get_access_token_expire_minutes",
    "get_current_user",
    "get_password_hash",
    "has_permission",
    "hash_password",
    "oauth2_scheme",
    "require_permission",
    "require_role",
    "verify_and_update_password",
    "verify_password",
]
