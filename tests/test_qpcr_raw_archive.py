"""Tests for content-addressed retention of original qPCR upload bytes."""

from __future__ import annotations

import hashlib

from parsel_diagnostics.api.routes import import_qpcr


def test_archive_qpcr_source_preserves_bytes_and_uses_content_addressed_key(monkeypatch):
  captured = {}

  class FakeStorage:
    def upload_bytes(self, data, object_key, content_type):
      captured.update(data=data, object_key=object_key, content_type=content_type)
      return f"s3://test-bucket/{object_key}"

  monkeypatch.setattr(import_qpcr, "StorageService", FakeStorage)
  source = b"Sample ID,Well,Ct\nS-1,A1,22.4\n"
  digest = hashlib.sha256(source).hexdigest()

  uri = import_qpcr.archive_qpcr_source(source, "csv")

  expected_key = f"qpcr-imports/{digest[:2]}/{digest}.csv"
  assert captured["data"] == source
  assert captured["object_key"] == expected_key
  assert captured["content_type"] == "text/csv"
  assert uri == f"s3://test-bucket/{expected_key}"


def test_rdml_source_uses_xml_content_type(monkeypatch):
  captured = {}

  class FakeStorage:
    def upload_bytes(self, data, object_key, content_type):
      captured.update(data=data, object_key=object_key, content_type=content_type)
      return f"s3://test-bucket/{object_key}"

  monkeypatch.setattr(import_qpcr, "StorageService", FakeStorage)
  source = b"<rdml version='1.0'/>"

  uri = import_qpcr.archive_qpcr_source(source, "rdml")

  assert captured["data"] == source
  assert captured["object_key"].endswith(".rdml")
  assert captured["content_type"] == "application/xml"
  assert uri.startswith("s3://test-bucket/qpcr-imports/")


def test_production_storage_failure_never_falls_back_to_local_disk(monkeypatch, tmp_path):
  from types import SimpleNamespace

  import pytest
  from parsel_diagnostics.core import storage

  class BrokenObjectStore:
    def head_bucket(self, **kwargs):
      raise OSError("unavailable")

    def create_bucket(self, **kwargs):
      raise OSError("unavailable")

    def upload_fileobj(self, *args, **kwargs):
      raise OSError("unavailable")

  service = storage.StorageService.__new__(storage.StorageService)
  service.bucket = "test-bucket"
  service.client = BrokenObjectStore()
  monkeypatch.setattr(storage, "get_settings", lambda: SimpleNamespace(app_env="production"))
  monkeypatch.chdir(tmp_path)

  with pytest.raises(RuntimeError, match="local fallback is disabled in production"):
    service.upload_bytes(b"raw-lab-data", "qpcr-imports/test.csv", "text/csv")

  assert not (tmp_path / "data" / "uploads").exists()

def test_production_storage_download_failure_never_reads_local_fallback(monkeypatch, tmp_path):
  from types import SimpleNamespace

  import pytest
  from parsel_diagnostics.core import storage

  class BrokenObjectStore:
    def download_fileobj(self, *args, **kwargs):
      raise OSError("unavailable")

  service = storage.StorageService.__new__(storage.StorageService)
  service.bucket = "test-bucket"
  service.client = BrokenObjectStore()
  monkeypatch.setattr(storage, "get_settings", lambda: SimpleNamespace(app_env="production"))
  monkeypatch.chdir(tmp_path)
  local_path = tmp_path / "data" / "uploads" / "qpcr-imports" / "test.csv"
  local_path.parent.mkdir(parents=True)
  local_path.write_bytes(b"stale-local-copy")

  with pytest.raises(RuntimeError, match="local fallback is disabled in production"):
    service.download_bytes("qpcr-imports/test.csv")

  assert local_path.read_bytes() == b"stale-local-copy"
