from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts import research_handoff_preflight as preflight


def test_artifact_path_rejects_path_traversal(tmp_path: Path):
    with pytest.raises(ValueError, match="escapes bundle"):
        preflight.contained_file(tmp_path, "../escape.joblib")


def test_artifact_path_requires_existing_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        preflight.contained_file(tmp_path, "missing.joblib")


def test_empty_registry_is_an_expected_fail_closed_block(tmp_path: Path):
    model_dir = tmp_path / "data/models"
    model_dir.mkdir(parents=True)
    (model_dir / "registry.json").write_text(
        json.dumps({"production_version": "", "versions": {}}), encoding="utf-8"
    )
    result = preflight.check_main_registry(tmp_path)
    assert result["status"] == "BLOCKED_EXPECTED"
    assert result["details"]["fail_closed_required"] is True


def test_registry_rejects_missing_checksum(tmp_path: Path):
    model_dir = tmp_path / "data/models"
    model_dir.mkdir(parents=True)
    (model_dir / "model.joblib").write_bytes(b"test artifact")
    (model_dir / "registry.json").write_text(
        json.dumps({
            "production_version": "v1",
            "versions": {"v1": {"file": "model.joblib", "status": "locked", "file_checksum": "", "validation_protocol_id": "P-1"}},
        }), encoding="utf-8"
    )
    assert preflight.check_main_registry(tmp_path)["status"] == "FAIL"


def test_registry_accepts_checksum_and_protocol_link(tmp_path: Path):
    model_dir = tmp_path / "data/models"
    model_dir.mkdir(parents=True)
    artifact = model_dir / "model.joblib"
    artifact.write_bytes(b"approved test fixture")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    (model_dir / "registry.json").write_text(
        json.dumps({
            "production_version": "v1",
            "versions": {"v1": {"file": artifact.name, "status": "locked", "file_checksum": digest, "validation_protocol_id": "P-1"}},
        }), encoding="utf-8"
    )
    assert preflight.check_main_registry(tmp_path)["status"] == "PASS"


def test_qpcr_ct_policy_must_remain_prohibited(tmp_path: Path):
    base = tmp_path / "data/models/qpcr_curve"
    base.mkdir(parents=True)
    classifier, regressor = base / "classifier.joblib", base / "regressor.joblib"
    classifier.write_bytes(b"classifier")
    regressor.write_bytes(b"regressor")
    manifest = {
        "intended_use": "research_only_amplification_curve_analysis",
        "ct_estimate_status": "exploratory_not_validated",
        "ct_use_permitted": False,
        "features": preflight.QPCR_FEATURES,
        "model_artifacts": {
            "amplification_classifier": {"file": classifier.name, "sha256": hashlib.sha256(classifier.read_bytes()).hexdigest()},
            "ct_regressor": {"file": regressor.name, "sha256": hashlib.sha256(regressor.read_bytes()).hexdigest()},
        },
    }
    (base / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert preflight.check_qpcr(tmp_path)["status"] == "PASS"
    manifest["ct_use_permitted"] = True
    (base / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert preflight.check_qpcr(tmp_path)["status"] == "FAIL"
