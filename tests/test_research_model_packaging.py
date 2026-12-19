"""Safety tests for atomic publication of research-model bundles."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts import package_research_models


def test_qpcr_invalid_source_manifest_preserves_existing_bundle(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text("{invalid-json", encoding="utf-8")

    destination = tmp_path / "models" / "qpcr_curve"
    destination.mkdir(parents=True)
    sentinel = destination / "previous-valid-bundle.txt"
    sentinel.write_text("keep-this-bundle", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        package_research_models.package_qpcr(source, destination, overwrite=True)

    assert sentinel.read_text(encoding="utf-8") == "keep-this-bundle"


def test_hiv_source_checksum_mismatch_preserves_existing_bundle(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "model.joblib").write_bytes(b"not-a-real-model")
    (source / "manifest.json").write_text(
        json.dumps({"model_sha256": "0" * 64}),
        encoding="utf-8",
    )

    destination = tmp_path / "models" / "hiv_standard"
    destination.mkdir(parents=True)
    sentinel = destination / "previous-valid-bundle.txt"
    sentinel.write_text("keep-this-bundle", encoding="utf-8")

    with pytest.raises(ValueError, match="checksum"):
        package_research_models.package_hiv(source, destination, overwrite=True)

    assert sentinel.read_text(encoding="utf-8") == "keep-this-bundle"


def test_qpcr_loader_failure_preserves_existing_bundle_and_cleans_staging(
    tmp_path,
    monkeypatch,
):
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text("{}", encoding="utf-8")
    (source / "truth_classifier.joblib").write_bytes(b"classifier")
    (source / "ct_regressor.joblib").write_bytes(b"regressor")

    destination = tmp_path / "models" / "qpcr_curve"
    destination.mkdir(parents=True)
    sentinel = destination / "previous-valid-bundle.txt"
    sentinel.write_text("keep-this-bundle", encoding="utf-8")

    def reject_manifest(_manifest_path):
        raise ValueError("simulated loader rejection")

    monkeypatch.setattr(package_research_models.joblib, "load", lambda _path: object())
    monkeypatch.setattr(
        package_research_models.joblib,
        "dump",
        lambda _model, target: target.write_bytes(b"serialized-model"),
    )
    monkeypatch.setattr(
        package_research_models.QPCRCurvePredictor,
        "from_manifest",
        reject_manifest,
    )

    with pytest.raises(ValueError, match="simulated loader rejection"):
        package_research_models.package_qpcr(source, destination, overwrite=True)

    assert sentinel.read_text(encoding="utf-8") == "keep-this-bundle"
    assert not list(destination.parent.glob(".qpcr_curve.staging-*"))


def test_qpcr_packager_reserializes_models_and_pins_both_hashes(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text("{}", encoding="utf-8")
    classifier_source = source / "truth_classifier.joblib"
    regressor_source = source / "ct_regressor.joblib"
    classifier_source.write_bytes(b"old-classifier")
    regressor_source.write_bytes(b"old-regressor")

    dumped = []

    def fake_load(path):
        return path.name

    def fake_dump(model, path):
        path.write_bytes(f"reserialized:{model}".encode("utf-8"))
        dumped.append(path.name)

    def fake_from_manifest(manifest_path):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        artifacts = manifest["model_artifacts"]
        return SimpleNamespace(
            preprocessing_version=manifest["preprocessing_version"],
            classifier_sha256=artifacts["amplification_classifier"]["sha256"],
            ct_regressor_sha256=artifacts["ct_regressor"]["sha256"],
        )

    monkeypatch.setattr(package_research_models.joblib, "load", fake_load)
    monkeypatch.setattr(package_research_models.joblib, "dump", fake_dump)
    monkeypatch.setattr(
        package_research_models.QPCRCurvePredictor,
        "from_manifest",
        fake_from_manifest,
    )

    result = package_research_models.package_qpcr(
        source,
        tmp_path / "models" / "qpcr_curve",
        overwrite=False,
    )

    manifest = json.loads(
        (tmp_path / "models" / "qpcr_curve" / "manifest.json").read_text(encoding="utf-8")
    )
    assert dumped == ["truth_classifier.joblib", "ct_regressor.joblib"]
    assert manifest["model_serialization"] == "joblib-reserialized-during-packaging"
    assert manifest["model_artifacts"]["amplification_classifier"]["source_sha256"]
    assert manifest["model_artifacts"]["ct_regressor"]["source_sha256"]
    assert result["ct_use_permitted"] is False
