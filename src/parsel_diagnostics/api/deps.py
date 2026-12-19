"""FastAPI dependencies: authentication and RBAC."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.database import get_db
from parsel_diagnostics.core.rbac import Permission, has_permission
from parsel_diagnostics.core.security import TokenDecodeError, verify_access_token
from parsel_diagnostics.models.fleet import Center, Tenant
from parsel_diagnostics.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


@dataclass
class CurrentUser:
  id: uuid.UUID
  email: str
  role: str
  full_name: str
  tenant_id: str | None = None
  center_id: str | None = None
  is_platform_admin: bool = False


_DEV_USER = CurrentUser(
  id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
  email="dev@parsel.local",
  role="admin",
  full_name="Dev Admin",
  tenant_id=None,
  center_id=None,
  is_platform_admin=True,
)


async def get_current_user(
  token: Annotated[str | None, Depends(oauth2_scheme)],
  db: Session = Depends(get_db),
) -> CurrentUser:
  settings = get_settings()
  if not settings.auth_enabled:
    return _DEV_USER

  if not token:
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Authentication required",
      headers={"WWW-Authenticate": "Bearer"},
    )

  try:
    payload = verify_access_token(token)
    user_id = uuid.UUID(payload["sub"])
  except (TokenDecodeError, KeyError, ValueError):
    raise HTTPException(
      status_code=status.HTTP_401_UNAUTHORIZED,
      detail="Invalid token",
      headers={"WWW-Authenticate": "Bearer"},
    )

  user = db.query(User).filter(User.id == str(user_id), User.is_active.is_(True)).first()
  if not user:
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
  if user.password_reset_required:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail="Password reset required before accessing protected resources",
    )

  if settings.app_env != "development" and not user.is_platform_admin and not user.tenant_id:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail="User is not assigned to a tenant",
    )
  if user.tenant_id:
    tenant = db.query(Tenant).filter(
      Tenant.tenant_id == user.tenant_id,
      Tenant.status == "active",
    ).first()
    if not tenant and not user.is_platform_admin:
      raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant is not active")
  if user.center_id:
    center = db.query(Center).filter(
      Center.center_id == user.center_id,
      Center.tenant_id == user.tenant_id,
      Center.status == "active",
    ).first()
    if not center:
      raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid center assignment")

  return CurrentUser(
    id=uuid.UUID(str(user.id)),
    email=user.email,
    role=user.role,
    full_name=user.full_name,
    tenant_id=user.tenant_id,
    center_id=user.center_id,
    is_platform_admin=bool(user.is_platform_admin),
  )


def require_permission(permission: Permission):
  async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not has_permission(user.role, permission):
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Access not allowed: {permission.value}",
      )
    return user

  return checker


def require_platform_admin():
  async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not user.is_platform_admin:
      raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Platform administrator access required",
      )
    return user

  return checker
