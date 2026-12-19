"""Redis-backed, fail-closed login rate limiting."""

from __future__ import annotations

import hashlib

import redis

from parsel_diagnostics.core.config import get_settings


class LoginRateLimitExceeded(Exception):
  """Raised when an email or source address exceeds the login failure threshold."""


class LoginRateLimitUnavailable(Exception):
  """Raised when the rate-limit backend cannot be reached safely."""


class LoginRateLimiter:
  max_attempts = 5
  window_seconds = 900

  def __init__(self, client=None) -> None:
    self._provided_client = client

  @staticmethod
  def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

  def _keys(self, email: str, client_ip: str | None) -> list[str]:
    email_digest = self._digest(email.strip().casefold())
    keys = [f"auth:login:failed:email:{email_digest}"]
    if client_ip:
      keys.append(f"auth:login:failed:ip:{self._digest(client_ip)}")
    return keys

  def _open_client(self):
    if self._provided_client is not None:
      return self._provided_client, False
    settings = get_settings()
    return redis.Redis.from_url(
      settings.redis_url,
      decode_responses=True,
      socket_connect_timeout=1,
      socket_timeout=1,
    ), True

  @staticmethod
  def _close_client(client, owned: bool) -> None:
    if owned:
      try:
        client.close()
      except redis.RedisError:
        pass

  def ensure_allowed(self, email: str, client_ip: str | None = None) -> None:
    if get_settings().app_env == "development":
      return
    client, owned = self._open_client()
    try:
      counts = client.mget(self._keys(email, client_ip))
      if any(int(count or 0) >= self.max_attempts for count in counts):
        raise LoginRateLimitExceeded("Too many failed login attempts")
    except LoginRateLimitExceeded:
      raise
    except redis.RedisError as exc:
      raise LoginRateLimitUnavailable("Login rate-limit service is unavailable") from exc
    finally:
      self._close_client(client, owned)

  def record_failure(self, email: str, client_ip: str | None = None) -> None:
    if get_settings().app_env == "development":
      return
    client, owned = self._open_client()
    try:
      pipe = client.pipeline(transaction=True)
      for key in self._keys(email, client_ip):
        pipe.incr(key)
        pipe.expire(key, self.window_seconds)
      pipe.execute()
    except redis.RedisError as exc:
      raise LoginRateLimitUnavailable("Login rate-limit service is unavailable") from exc
    finally:
      self._close_client(client, owned)

  def clear(self, email: str, client_ip: str | None = None) -> None:
    if get_settings().app_env == "development":
      return
    client, owned = self._open_client()
    try:
      client.delete(*self._keys(email, None))
    except redis.RedisError as exc:
      raise LoginRateLimitUnavailable("Login rate-limit service is unavailable") from exc
    finally:
      self._close_client(client, owned)
