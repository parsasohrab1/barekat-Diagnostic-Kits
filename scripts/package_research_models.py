"""Package research-only QPCR-CURVE and HIV-DILUTION bundles for local/lab deployment.

Model binaries are generated artifacts and intentionally are not committed to Git.
Bundles are staged and verified before replacing an existing runtime bundle.
qPCR estimators are reserialized during packaging to refresh legacy XGBoost pickle state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import joblib

from parsel_diagnostics.ml.hiv_dilution import (
    HIV_STANDARD_FEATURES,
    HIV_STANDARD_PREPROCESSING_VERSION,
    HIVStandardPredictor,
)
from parsel_diagnostics.ml.qpcr_curve import (
    QPCR_CYCLE_FEATURES,
    QPCR_PREPROCESSING_VERSION,
    QPCRCurvePredictor,
)

QPCR_INTENDED_USE = "research_only_amplification_curve_analysis"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _create_staging_directory(destination: Path, *, overwrite: bool) -> Path:
    """Create a sibling staging directory without touching a valid current bundle."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing bundle: {destination}")
    return Path(
        tempfile.mkdtemp(
            prefix=f".{destination.name}.staging-",
            dir=destination.parent,
        )
    )


def _publish_staged_bundle(staging: Path, destination: Path, *, overwrite: bool) -> None:
    """Publish a fully verified directory, restoring the previous one on failure."""
    backup: Path | None = None
    if destination.exists():
        if not overwrite:
            raise FileExistsError(f"Refusing to overwrite existing bundle: {destination}")
        backup = Path(
            tempfile.mkdtemp(
                prefix=f".{destination.name}.backup-",
                dir=destination.parent,
            )
        )
        backup.rmdir()
        destination.replace(backup)

    try:
        staging.replace(destination)
    except Exception:
        if backup is not None and backup.exists() and not destination.exists():
            backup.replace(destination)
        raise
    else:
        if backup is not None and backup.exists():
            shutil.rmtree(backup)


def package_qpcr(source: Path, destination: Path, *, overwrite: bool) -> dict:
    provenance_path = source / "manifest.json"
    if not provenance_path.is_file():
        raise FileNotFoundError(f"Missing qPCR source manifest: {provenance_path}")
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if not isinstance(provenance, dict):
        raise ValueError("qPCR source manifest must contain a JSON object")

    candidates = (
        ("truth_classifier.joblib", "ct_regressor.joblib"),
        ("truth_xgboost_tuned.joblib", "ct_xgboost_tuned.joblib"),
    )
    selected = next(
        (
            pair for pair in candidates
            if (source / pair[0]).is_file() and (source / pair[1]).is_file()
        ),
        None,
    )
    if selected is None:
        raise FileNotFoundError(
            "No supported qPCR classifier/regressor pair found in " + str(source)
        )

    staging = _create_staging_directory(destination, overwrite=overwrite)
    try:
        classifier_source = source / selected[0]
        regressor_source = source / selected[1]
        classifier = staging / classifier_source.name
        regressor = staging / regressor_source.name

        # Re-pickle with the active training/runtime stack. This refreshes legacy
        # XGBoost Booster serialization and avoids carrying stale pickle state forward.
        joblib.dump(joblib.load(classifier_source), classifier)
        joblib.dump(joblib.load(regressor_source), regressor)

        manifest = {
            "intended_use": QPCR_INTENDED_USE,
            "ct_estimate_status": "exploratory_not_validated",
            "ct_use_permitted": False,
            "preprocessing_version": QPCR_PREPROCESSING_VERSION,
            "features": list(QPCR_CYCLE_FEATURES),
            "normalization": "curve - min(curve) + 1",
            "classifier_threshold_default": float(
                provenance.get("classifier_threshold_default", 0.5)
            ),
            "source_provenance": provenance,
            "source_manifest_sha256": sha256(provenance_path),
            "model_serialization": "joblib-reserialized-during-packaging",
            "model_artifacts": {
                "amplification_classifier": {
                    "file": classifier.name,
                    "source_sha256": sha256(classifier_source),
                    "sha256": sha256(classifier),
                },
                "ct_regressor": {
                    "file": regressor.name,
                    "source_sha256": sha256(regressor_source),
                    "sha256": sha256(regressor),
                },
            },
        }
        manifest_path = staging / "manifest.json"
        write_json(manifest_path, manifest)
        predictor = QPCRCurvePredictor.from_manifest(manifest_path)
        _publish_staged_bundle(staging, destination, overwrite=overwrite)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    return {
        "module": "QPCR-CURVE",
        "manifest": str(destination / "manifest.json"),
        "preprocessing_version": predictor.preprocessing_version,
        "ct_use_permitted": False,
        "classifier_sha256": predictor.classifier_sha256,
        "ct_regressor_sha256": predictor.ct_regressor_sha256,
    }


def package_hiv(source: Path, destination: Path, *, overwrite: bool) -> dict:
    model_source = source / "model.joblib"
    manifest_source = source / "manifest.json"
    for required in (model_source, manifest_source):
        if not required.is_file():
            raise FileNotFoundError(f"Missing HIV standard artifact: {required}")

    manifest = json.loads(manifest_source.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("HIV source manifest must contain a JSON object")
    if manifest.get("model_sha256") != sha256(model_source):
        raise ValueError("HIV source manifest checksum does not match model.joblib")

    staging = _create_staging_directory(destination, overwrite=overwrite)
    try:
        model = staging / model_source.name
        shutil.copy2(model_source, model)
        manifest["preprocessing_version"] = HIV_STANDARD_PREPROCESSING_VERSION
        manifest["features"] = list(HIV_STANDARD_FEATURES)
        manifest["model_file"] = model.name
        manifest["model_sha256"] = sha256(model)
        manifest_path = staging / "manifest.json"
        write_json(manifest_path, manifest)
        predictor = HIVStandardPredictor.from_manifest(manifest_path)
        _publish_staged_bundle(staging, destination, overwrite=overwrite)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    return {
        "module": "HIV-DILUTION",
        "manifest": str(destination / "manifest.json"),
        "preprocessing_version": predictor.preprocessing_version,
        "model_sha256": predictor.model_sha256,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path("artifacts"),
        help="Root containing qpcr_curves_public_eval and hiv_standard",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("data/models"),
        help="Runtime model directory consumed by API settings",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace only the two research-model bundle directories",
    )
    args = parser.parse_args()

    source_root = args.source_root.resolve()
    output_root = args.output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    results = [
        package_qpcr(
            source_root / "qpcr_curves_public_eval",
            output_root / "qpcr_curve",
            overwrite=args.overwrite,
        ),
        package_hiv(
            source_root / "hiv_standard",
            output_root / "hiv_standard",
            overwrite=args.overwrite,
        ),
    ]
    print(json.dumps({"status": "verified", "bundles": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
