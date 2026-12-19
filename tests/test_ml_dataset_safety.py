"""Security boundaries for ML dataset selection and exploratory evaluation."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from parsel_diagnostics.api.routes import ml


def test_dataset_path_is_limited_to_application_data_directory(tmp_path, monkeypatch):
  monkeypatch.chdir(tmp_path)
  data_dir = tmp_path / "data"
  data_dir.mkdir()
  dataset = data_dir / "holdout.csv"
  dataset.write_text("value\\n1\\n", encoding="utf-8")

  assert ml._resolve_dataset_path("data/holdout.csv") == dataset.resolve()

  outside = tmp_path / "private.csv"
  outside.write_text("secret\\n", encoding="utf-8")
  with pytest.raises(HTTPException) as exc:
    ml._resolve_dataset_path(str(outside))
  assert exc.value.status_code == 400


def test_dataset_path_rejects_missing_files(tmp_path, monkeypatch):
  monkeypatch.chdir(tmp_path)
  (tmp_path / "data").mkdir()

  with pytest.raises(HTTPException) as exc:
    ml._resolve_dataset_path("data/missing.csv")
  assert exc.value.status_code == 404


def test_resubstitution_evaluation_is_disabled_in_production(monkeypatch):
  monkeypatch.setattr(ml, "get_settings", lambda: SimpleNamespace(app_env="production"))

  with pytest.raises(HTTPException) as exc:
    ml._require_exploratory_evaluation()
  assert exc.value.status_code == 409


def test_resubstitution_evaluation_remains_available_outside_production(monkeypatch):
  monkeypatch.setattr(ml, "get_settings", lambda: SimpleNamespace(app_env="development"))

  ml._require_exploratory_evaluation()
