"""FastAPI dependency helpers for authentication, RBAC, ownership checks, and audit logging."""

from __future__ import annotations

from typing import Any, Callable, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from services.api.app.core.database import get_db
from services.api.app.core.security import ADMIN_ROLES, ROLE_HIERARCHY, decode_access_token
from services.api.app.models import AuditLog, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_access_token: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and validate the authenticated user from Bearer token or header."""
    token = credentials.credentials if credentials else x_access_token
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials are required.",
        )
    payload = decode_access_token(token)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject.")

    user = db.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or not found.")
    return user


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Return current user if authenticated, otherwise None."""
    if not credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.get("sub")
        if not user_id:
            return None
        return db.query(User).filter(User.id == user_id, User.is_active.is_(True), User.deleted_at.is_(None)).first()
    except HTTPException:
        return None


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Ensure the authenticated user holds one of the allowed roles."""
    allowed_set = set(allowed_roles)

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_set and user.role != "super_administrator":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action.",
            )
        return user

    return _checker


def require_min_role(min_role: str) -> Callable[[User], User]:
    """Ensure user role meets minimum hierarchy level."""
    min_level = ROLE_HIERARCHY.get(min_role, 99)

    def _checker(user: User = Depends(get_current_user)) -> User:
        if ROLE_HIERARCHY.get(user.role, 0) < min_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role '{min_role}' or higher.",
            )
        return user

    return _checker


def ensure_owner_or_admin(resource_user_id: str, current_user: User) -> None:
    """Enforce resource ownership unless the caller is an administrator."""
    if resource_user_id != current_user.id and current_user.role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this resource.",
        )


def record_audit(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str,
    actor_user_id: Optional[str] = None,
    request: Optional[Request] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    """Persist an immutable audit log entry."""
    ip_addr = request.client.host if request and request.client else None
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        ip_address=ip_addr,
        details_json=details or {},
    )
    db.add(entry)
    db.flush()
