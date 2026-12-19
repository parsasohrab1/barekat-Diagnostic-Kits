"""Path confinement and publication checks for edge model downloads."""

import pytest
from fastapi import HTTPException

from parsel_diagnostics.api.routes.fleet import _resolve_published_model_path


def test_model_download_accepts_only_published_onnx_inside_bundle_root(tmp_path):
    bundle_root = tmp_path / "edge-bundles"
    bundle = bundle_root / "kiosk-v1"
    bundle.mkdir(parents=True)
    model = bundle / "model_v1.onnx"
    model.write_bytes(b"onnx-test")

    resolved = _resolve_published_model_path(
        str(model),
        bundle_root,
        [str(model)],
    )

    assert resolved == model.resolve()


def test_model_download_rejects_path_traversal_outside_bundle_root(tmp_path):
    bundle_root = tmp_path / "edge-bundles"
    bundle_root.mkdir()
    outside_model = tmp_path / "private.onnx"
    outside_model.write_bytes(b"not-for-download")

    with pytest.raises(HTTPException) as exc:
        _resolve_published_model_path(
            str(outside_model),
            bundle_root,
            [str(outside_model)],
        )

    assert exc.value.status_code == 404


def test_model_download_rejects_unpublished_or_non_onnx_files(tmp_path):
    bundle_root = tmp_path / "edge-bundles"
    bundle_root.mkdir()
    staged_model = bundle_root / "staged.onnx"
    staged_model.write_bytes(b"staged")

    with pytest.raises(HTTPException) as unpublished:
        _resolve_published_model_path(str(staged_model), bundle_root, [])

    assert unpublished.value.status_code == 404

    metadata = bundle_root / "model.lock.json"
    metadata.write_text("{}", encoding="utf-8")
    with pytest.raises(HTTPException) as wrong_extension:
        _resolve_published_model_path(str(metadata), bundle_root, [str(metadata)])

    assert wrong_extension.value.status_code == 404
