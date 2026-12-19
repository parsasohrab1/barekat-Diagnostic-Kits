"""JWT implementation regression tests."""

from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest

from parsel_diagnostics.core import security


def test_jwt_round_trip_uses_explicit_hs256_allow_list(monkeypatch):
  monkeypatch.setattr(
    security,
    "get_settings",
    lambda: SimpleNamespace(
      secret_key="test-only-secret-that-is-long-and-unique",
      access_token_expire_minutes=15,
    ),
  )

  token = security.create_access_token("user-123", "admin", "admin@example.test")
  payload = security.verify_access_token(token)

  assert payload["sub"] == "user-123"
  assert payload["role"] == "admin"
  assert payload["email"] == "admin@example.test"


def test_jwt_rejects_unsigned_and_tampered_tokens(monkeypatch):
  monkeypatch.setattr(
    security,
    "get_settings",
    lambda: SimpleNamespace(
      secret_key="test-only-secret-that-is-long-and-unique",
      access_token_expire_minutes=15,
    ),
  )

  unsigned = jwt.encode({"sub": "user-123"}, key="", algorithm="none")
  with pytest.raises(security.TokenDecodeError):
    security.verify_access_token(unsigned)

  signed = security.create_access_token("user-123", "admin", "admin@example.test")
  with pytest.raises(security.TokenDecodeError):
    security.verify_access_token(signed + "tampered")


def test_dependency_manifest_uses_pyjwt_not_python_jose():
  manifest = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
  assert '"PyJWT[crypto]>=2.10.1"' in manifest
  assert "python-jose" not in manifest
