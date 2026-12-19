"""Path confinement for legacy ONNX export model loading."""

import pytest
from fastapi import HTTPException

from parsel_diagnostics.api.routes.edge import _resolve_configured_classifier_path


def test_export_resolves_model_only_inside_configured_directory(tmp_path):
    model_root = tmp_path / "models"
    model_root.mkdir()
    model = model_root / "classifier.pkl"
    model.write_bytes(b"test-model")

    assert _resolve_configured_classifier_path(str(model_root), "classifier.pkl") == model.resolve()


def test_export_rejects_classifier_path_traversal(tmp_path):
    model_root = tmp_path / "models"
    model_root.mkdir()
    outside = tmp_path / "outside.pkl"
    outside.write_bytes(b"not-allowed")

    with pytest.raises(HTTPException) as exc:
        _resolve_configured_classifier_path(str(model_root), "../outside.pkl")

    assert exc.value.status_code == 404


def test_export_rejects_missing_configured_model(tmp_path):
    with pytest.raises(HTTPException) as exc:
        _resolve_configured_classifier_path(str(tmp_path), "missing.pkl")

    assert exc.value.status_code == 404
