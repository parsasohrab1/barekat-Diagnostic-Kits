"""Fail the build when a non-public API route lacks OAuth2 security metadata."""

from parsel_diagnostics.api.main import create_app


PUBLIC_ENDPOINTS = {
  ("/api/v1/health/live", "get"),
  ("/api/v1/health/ready", "get"),
  ("/api/v1/health/research-ready", "get"),
  ("/api/v1/health", "get"),
  ("/api/v1/auth/login", "post"),
  ("/api/v1/auth/password-reset", "post"),
}


def test_all_non_public_api_operations_declare_authentication():
  schema = create_app().openapi()
  unprotected = []

  for path, path_item in schema["paths"].items():
    for method, operation in path_item.items():
      if method.lower() not in {"get", "post", "put", "patch", "delete"}:
        continue
      if (path, method.lower()) in PUBLIC_ENDPOINTS:
        continue
      if not operation.get("security"):
        unprotected.append(f"{method.upper()} {path}")

  assert unprotected == []
