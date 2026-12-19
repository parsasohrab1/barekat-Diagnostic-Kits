"""Regression tests for authentication throttling and password policy."""

from types import SimpleNamespace

import pytest
from redis.exceptions import RedisError

from parsel_diagnostics.core import auth_rate_limit
from parsel_diagnostics.core.auth_rate_limit import (
  LoginRateLimitExceeded,
  LoginRateLimitUnavailable,
  LoginRateLimiter,
)
from parsel_diagnostics.core.security import is_password_strong


class FakePipeline:
  def __init__(self, client):
    self.client = client
    self.operations = []

  def incr(self, key):
    self.operations.append(("incr", key))
    return self

  def expire(self, key, seconds):
    self.operations.append(("expire", key, seconds))
    return self

  def execute(self):
    for operation in self.operations:
      if operation[0] == "incr":
        key = operation[1]
        self.client.values[key] = int(self.client.values.get(key, 0)) + 1
      elif operation[0] == "expire":
        continue
    return True


class FakeRedis:
  def __init__(self):
    self.values = {}

  def mget(self, keys):
    return [self.values.get(key) for key in keys]

  def pipeline(self, transaction=True):
    return FakePipeline(self)

  def delete(self, *keys):
    for key in keys:
      self.values.pop(key, None)

  def close(self):
    return None


def _production_settings():
  return SimpleNamespace(app_env="production", redis_url="redis://test")


def test_login_rate_limiter_blocks_after_five_failures_and_keeps_ip_bucket(monkeypatch):
  monkeypatch.setattr(auth_rate_limit, "get_settings", _production_settings)
  client = FakeRedis()
  limiter = LoginRateLimiter(client=client)

  for _ in range(5):
    limiter.record_failure("person@example.test", "203.0.113.10")

  with pytest.raises(LoginRateLimitExceeded):
    limiter.ensure_allowed("person@example.test", "203.0.113.10")

  limiter.clear("person@example.test", "203.0.113.10")
  with pytest.raises(LoginRateLimitExceeded):
    limiter.ensure_allowed("another@example.test", "203.0.113.10")


def test_login_rate_limiter_fails_closed_when_redis_is_unavailable(monkeypatch):
  monkeypatch.setattr(auth_rate_limit, "get_settings", _production_settings)

  class BrokenRedis(FakeRedis):
    def mget(self, keys):
      raise RedisError("offline")

  with pytest.raises(LoginRateLimitUnavailable):
    LoginRateLimiter(client=BrokenRedis()).ensure_allowed("person@example.test")


def test_password_policy_requires_twelve_characters_and_three_classes():
  assert is_password_strong("Strong-Passphrase-2026")
  assert not is_password_strong("password123")
  assert not is_password_strong("ONLYLETTERSANDMORE")
  assert not is_password_strong("A1!short")

def test_user_creation_rejects_weak_password_before_database_access():
  from parsel_diagnostics.services.audit_service import AuthService

  with pytest.raises(ValueError, match="Password must be"):
    AuthService(None).create_user(
      email="person@example.test",
      password="password123",
      full_name="Person",
    )


def test_user_create_schema_rejects_short_password():
  from pydantic import ValidationError

  from parsel_diagnostics.schemas import UserCreateRequest

  with pytest.raises(ValidationError):
    UserCreateRequest(
      email="person@example.test",
      password="short",
      full_name="Person",
    )

def test_auth_service_records_failed_attempts_through_rate_limiter(monkeypatch):
  import parsel_diagnostics.services.audit_service as auth_service

  events = []

  class FakeLimiter:
    def ensure_allowed(self, email, client_ip):
      events.append(("check", email, client_ip))

    def record_failure(self, email, client_ip):
      events.append(("failure", email, client_ip))

    def clear(self, email, client_ip):
      events.append(("clear", email, client_ip))

  monkeypatch.setattr(auth_service, "get_settings", _production_settings)
  monkeypatch.setattr(auth_service, "LoginRateLimiter", FakeLimiter)
  service = auth_service.AuthService(None)
  monkeypatch.setattr(service, "authenticate", lambda email, password: None)

  assert service.login("person@example.test", "wrong-password", "203.0.113.10") is None
  assert events == [
    ("check", "person@example.test", "203.0.113.10"),
    ("failure", "person@example.test", "203.0.113.10"),
  ]


def test_password_hashing_supports_long_passphrases_and_legacy_bcrypt():
  from passlib.hash import bcrypt

  from parsel_diagnostics.core.security import hash_password, verify_password

  long_password = "Strong-Passphrase-2026!" * 4
  hashed = hash_password(long_password)
  assert verify_password(long_password, hashed)

  legacy_password = "Legacy-Strong-Password-2024!"
  legacy_hash = bcrypt.hash(legacy_password)
  assert verify_password(legacy_password, legacy_hash)
