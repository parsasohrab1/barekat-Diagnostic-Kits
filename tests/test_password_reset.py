"""Mandatory password rotation regression tests."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from parsel_diagnostics.core.database import Base
from parsel_diagnostics.core.security import hash_password, verify_password
from parsel_diagnostics.models.fleet import Center, Tenant
from parsel_diagnostics.models.user import User
from parsel_diagnostics.services.audit_service import (
  AuthService,
  PasswordResetRequiredError,
)


@pytest.fixture
def db_session():
  assert Tenant.__tablename__ == "tenants"
  assert Center.__tablename__ == "centers"
  engine = create_engine("sqlite:///:memory:")
  Base.metadata.create_all(engine)
  session = sessionmaker(bind=engine)()
  try:
    yield session
  finally:
    session.close()
    engine.dispose()


def _legacy_user(db, *, reset_required=True):
  user = User(
    email="existing@example.test",
    hashed_password=hash_password("legacy-password"),
    full_name="Existing User",
    role="admin",
    password_reset_required=reset_required,
  )
  db.add(user)
  db.commit()
  db.refresh(user)
  return user


def test_existing_account_cannot_login_until_password_rotation(db_session, monkeypatch):
  import parsel_diagnostics.services.audit_service as auth_module

  _legacy_user(db_session)
  monkeypatch.setattr(
    auth_module,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )

  with pytest.raises(PasswordResetRequiredError):
    AuthService(db_session).login("existing@example.test", "legacy-password")


def test_password_reset_changes_hash_and_unblocks_account(db_session, monkeypatch):
  import parsel_diagnostics.services.audit_service as auth_module

  user = _legacy_user(db_session)
  monkeypatch.setattr(
    auth_module,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )

  updated = AuthService(db_session).reset_password(
    email=user.email,
    current_password="legacy-password",
    new_password="New-Strong-Password-2026!",
  )

  assert updated is not None
  assert updated.password_reset_required is False
  assert verify_password("New-Strong-Password-2026!", updated.hashed_password)
  assert not verify_password("legacy-password", updated.hashed_password)
  assert AuthService(db_session).login(user.email, "New-Strong-Password-2026!") is not None


def test_password_reset_rejects_wrong_current_password(db_session, monkeypatch):
  import parsel_diagnostics.services.audit_service as auth_module

  _legacy_user(db_session)
  monkeypatch.setattr(
    auth_module,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )

  assert AuthService(db_session).reset_password(
    email="existing@example.test",
    current_password="wrong-password",
    new_password="New-Strong-Password-2026!",
  ) is None


def test_password_reset_rejects_reusing_current_password(db_session, monkeypatch):
  import parsel_diagnostics.services.audit_service as auth_module

  user = _legacy_user(db_session)
  strong_current_password = "New-Strong-Password-2026!"
  user.hashed_password = hash_password(strong_current_password)
  db_session.commit()
  monkeypatch.setattr(
    auth_module,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )

  with pytest.raises(ValueError, match="must differ"):
    AuthService(db_session).reset_password(
      email=user.email,
      current_password=strong_current_password,
      new_password=strong_current_password,
    )


def test_existing_password_reset_flag_blocks_old_access_tokens(db_session, monkeypatch):
  import parsel_diagnostics.api.deps as deps

  user = _legacy_user(db_session)
  monkeypatch.setattr(
    deps,
    "get_settings",
    lambda: SimpleNamespace(auth_enabled=True, app_env="production"),
  )
  monkeypatch.setattr(deps, "verify_access_token", lambda _token: {"sub": str(user.id)})

  with pytest.raises(HTTPException) as error:
    asyncio.run(deps.get_current_user(token="old-access-token", db=db_session))

  assert error.value.status_code == 403
  assert "Password reset required" in error.value.detail


def test_new_account_model_default_does_not_require_password_rotation(db_session):
  user = User(
    email="new@example.test",
    hashed_password=hash_password("New-Strong-Password-2026!"),
    full_name="New User",
    role="operator",
  )
  db_session.add(user)
  db_session.commit()
  db_session.refresh(user)

  assert user.password_reset_required is False


def test_login_endpoint_returns_password_reset_required_status(db_session, monkeypatch):
  from fastapi import HTTPException
  from fastapi.security import OAuth2PasswordRequestForm
  from starlette.requests import Request

  import parsel_diagnostics.api.routes.auth as auth_route
  import parsel_diagnostics.services.audit_service as auth_module

  _legacy_user(db_session)
  monkeypatch.setattr(
    auth_module,
    "get_settings",
    lambda: SimpleNamespace(app_env="development"),
  )

  request = Request({
    "type": "http",
    "http_version": "1.1",
    "method": "POST",
    "scheme": "http",
    "path": "/api/v1/auth/login",
    "raw_path": b"/api/v1/auth/login",
    "query_string": b"",
    "headers": [],
    "client": ("127.0.0.1", 1234),
    "server": ("testserver", 80),
  })
  form = OAuth2PasswordRequestForm(
    username="existing@example.test",
    password="legacy-password",
  )

  with pytest.raises(HTTPException) as error:
    auth_route.login(request=request, form=form, db=db_session)

  assert error.value.status_code == 403
  assert "password-reset" in error.value.detail
