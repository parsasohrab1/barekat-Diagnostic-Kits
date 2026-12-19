"""Raw file storage service on MinIO/S3."""

import io
import json
from pathlib import Path

import boto3
from botocore.client import Config

from parsel_diagnostics.core.config import get_settings


class StorageService:
  """Manage curves and calibration files."""

  def __init__(self) -> None:
    settings = get_settings()
    self.bucket = settings.s3_bucket
    self.client = boto3.client(
      "s3",
      endpoint_url=settings.s3_endpoint,
      aws_access_key_id=settings.s3_access_key,
      aws_secret_access_key=settings.s3_secret_key,
      region_name=settings.s3_region,
      config=Config(signature_version="s3v4"),
    )

  @staticmethod
  def _local_fallback_path(object_key: str) -> Path:
    """Resolve development fallback paths without allowing directory traversal."""
    root = Path("data/uploads").resolve()
    target = (root / object_key).resolve()
    if not target.is_relative_to(root):
      raise ValueError("Storage object key escapes the local upload directory")
    return target

  def ensure_bucket(self) -> None:
    try:
      self.client.head_bucket(Bucket=self.bucket)
    except Exception:
      try:
        self.client.create_bucket(Bucket=self.bucket)
      except Exception:
        pass

  def upload_bytes(self, data: bytes, object_key: str, content_type: str = "application/octet-stream") -> str:
    try:
      self.ensure_bucket()
      self.client.upload_fileobj(
        io.BytesIO(data),
        self.bucket,
        object_key,
        ExtraArgs={"ContentType": content_type},
      )
      return f"s3://{self.bucket}/{object_key}"
    except Exception as exc:
      # A production import may contain sensitive laboratory data. Never silently
      # downgrade its retention destination to an application-local filesystem.
      if get_settings().app_env != "development":
        raise RuntimeError("Object storage upload failed; local fallback is disabled in production and staging") from exc
      local_path = self._local_fallback_path(object_key)
      local_path.parent.mkdir(parents=True, exist_ok=True)
      local_path.write_bytes(data)
      return str(local_path.resolve())

  def upload_json(self, payload: dict | list, object_key: str) -> str:
    return self.upload_bytes(
      json.dumps(payload, ensure_ascii=False).encode("utf-8"),
      object_key,
      content_type="application/json",
    )

  def download_bytes(self, object_key: str) -> bytes:
    try:
      buffer = io.BytesIO()
      self.client.download_fileobj(self.bucket, object_key, buffer)
      return buffer.getvalue()
    except Exception as exc:
      # Never silently read a potentially stale local copy in production.
      if get_settings().app_env != "development":
        raise RuntimeError("Object storage download failed; local fallback is disabled in production and staging") from exc
      local_path = self._local_fallback_path(object_key)
      return local_path.read_bytes()

  def download_json(self, object_key: str) -> dict | list:
    return json.loads(self.download_bytes(object_key).decode("utf-8"))

  def curve_key(self, sample_id: str) -> str:
    return f"curves/{sample_id}.json"

  def calibration_key(self, lot_number: str) -> str:
    return f"calibration/{lot_number}/standard_curve.json"

  def report_key(self, sample_id: str, report_id: int) -> str:
    return f"reports/{sample_id}/{report_id}.pdf"


def get_storage() -> StorageService:
  return StorageService()
