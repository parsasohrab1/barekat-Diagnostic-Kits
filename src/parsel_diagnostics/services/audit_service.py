"""Authentication service."""

from sqlalchemy.orm import Session

from parsel_diagnostics.core.auth_rate_limit import (
  LoginRateLimiter,
)
from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.rbac import canonical_role, is_valid_role
from parsel_diagnostics.core.security import (
  create_access_token,
  hash_password,
  is_password_strong,
  verify_password,
)
from parsel_diagnostics.models.fleet import Center, Tenant
from parsel_diagnostics.models.user import User


class PasswordResetRequiredError(Exception):
  """Raised when a valid login must rotate an existing password before access."""


class AuthService:
  def __init__(self, db: Session) -> None:
    self.db = db

  def authenticate(self, email: str, password: str) -> User | None:
    user = self.db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if not user or not verify_password(password, user.hashed_password):
      return None
    return user

  def login(self, email: str, password: str, client_ip: str | None = None) -> dict | None:
    limiter = LoginRateLimiter() if get_settings().app_env != "development" else None
    if limiter:
      limiter.ensure_allowed(email, client_ip)

    user = self.authenticate(email, password)
    if not user:
      if limiter:
        limiter.record_failure(email, client_ip)
      return None
    if limiter:
      limiter.clear(email, client_ip)
    if user.password_reset_required:
      raise PasswordResetRequiredError("Password reset required")
    token = create_access_token(str(user.id), user.role, user.email)
    return {
      "access_token": token,
      "token_type": "bearer",
      "role": user.role,
      "email": user.email,
      "full_name": user.full_name,
    }

  def reset_password(
    self,
    email: str,
    current_password: str,
    new_password: str,
    client_ip: str | None = None,
  ) -> User | None:
    limiter = LoginRateLimiter() if get_settings().app_env != "development" else None
    if limiter:
      limiter.ensure_allowed(email, client_ip)

    if not is_password_strong(new_password):
      raise ValueError("New password must be 12-128 characters and use at least three character classes")

    user = self.authenticate(email, current_password)
    if not user:
      if limiter:
        limiter.record_failure(email, client_ip)
      return None
    if verify_password(new_password, user.hashed_password):
      raise ValueError("New password must differ from the current password")

    user.hashed_password = hash_password(new_password)
    user.password_reset_required = False
    if limiter:
      limiter.clear(email, client_ip)
    self.db.commit()
    self.db.refresh(user)
    return user

  def create_user(
    self,
    email: str,
    password: str,
    full_name: str,
    role: str = "operator",
    tenant_id: str | None = None,
    center_id: str | None = None,
  ) -> User:
    if not is_valid_role(role):
      raise ValueError(f"Invalid role: {role}")
    if not is_password_strong(password):
      raise ValueError("Password must be 12-128 characters and use at least three character classes")
    if not tenant_id:
      if get_settings().app_env != "development":
        raise ValueError("A tenant assignment is required for every non-platform user")
    else:
      tenant = self.db.query(Tenant).filter(Tenant.tenant_id == tenant_id).first()
      if not tenant or tenant.status != "active":
        raise ValueError("Tenant does not exist or is not active")
      if center_id:
        center = self.db.query(Center).filter(
          Center.center_id == center_id,
          Center.tenant_id == tenant_id,
          Center.status == "active",
        ).first()
        if not center:
          raise ValueError("Center does not belong to the selected active tenant")
    user = User(
      email=email,
      hashed_password=hash_password(password),
      full_name=full_name,
      role=canonical_role(role),
      tenant_id=tenant_id,
      center_id=center_id,
    )
    self.db.add(user)
    self.db.commit()
    self.db.refresh(user)
    return user
