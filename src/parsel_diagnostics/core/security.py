"""Security: JWT and password hashing."""

from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from parsel_diagnostics.core.config import get_settings

# bcrypt_sha256 pre-hashes long passphrases; legacy bcrypt hashes remain verifiable.
pwd_context = CryptContext(schemes=["bcrypt_sha256", "bcrypt"], deprecated="auto")
ALGORITHM = "HS256"


def is_password_strong(password: str) -> bool:
  """Require a long password with at least three character classes."""
  if len(password) < 12 or len(password) > 128:
    return False
  classes = (
    any(char.islower() for char in password),
    any(char.isupper() for char in password),
    any(char.isdigit() for char in password),
    any(not char.isalnum() for char in password),
  )
  return sum(classes) >= 3


def hash_password(password: str) -> str:
  return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
  return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: str, role: str, email: str) -> str:
  settings = get_settings()
  expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
  payload = {"sub": user_id, "role": role, "email": email, "exp": expire}
  return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


class TokenDecodeError(Exception):
  pass


def verify_access_token(token: str) -> dict:
  settings = get_settings()
  try:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
  except jwt.PyJWTError as exc:
    raise TokenDecodeError("Invalid or expired token") from exc
