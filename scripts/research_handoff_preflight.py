"""Fail-closed software preflight for research-only model bundles.

This audit checks file integrity and scope invariants. It is not clinical validation,
laboratory testing, production assurance, or TRL certification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

QPCR_FEATURES = [f"Cyc{i}" for i in range(1, 41)]
HIV_FEATURES = ["cq_HIV", "mr_HIV", "fcna_HIV", "cq_IC", "mr_IC", "fcna_IC"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def contained_file(root: Path, name: str) -> Path:
    base = root.resolve()
    candidate = (base / name).resolve()
    if not candidate.is_relative_to(base):
        raise ValueError(f"Artifact path escapes bundle: {name}")
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    return candidate


def check_qpcr(root: Path) -> dict[str, Any]:
    base = root / "data/models/qpcr_curve"
    manifest = load_json(base / "manifest.json")
    errors: list[str] = []
    if manifest.get("intended_use") != "research_only_amplification_curve_analysis":
        errors.append("Incorrect qPCR intended-use boundary")
    if manifest.get("ct_estimate_status") != "exploratory_not_validated":
        errors.append("Ct must remain exploratory_not_validated")
    if manifest.get("ct_use_permitted") is not False:
        errors.append("Operational Ct use must remain prohibited")
    if manifest.get("features") != QPCR_FEATURES:
        errors.append("qPCR feature schema/order mismatch")
    artifacts = []
    for name in ("amplification_classifier", "ct_regressor"):
        item = manifest.get("model_artifacts", {}).get(name, {})
        try:
            path = contained_file(base, str(item["file"]))
            matched = sha256(path) == str(item["sha256"]).casefold()
            artifacts.append({"name": name, "sha256_match": matched})
            if not matched:
                errors.append(f"Checksum mismatch: {name}")
        except (KeyError, TypeError, ValueError, OSError) as exc:
            errors.append(f"{name}: {exc}")
    return {
        "id": "qpcr_research_bundle",
        "status": "PASS" if not errors else "FAIL",
        "details": {"artifacts": artifacts, "ct_use_permitted": manifest.get("ct_use_permitted"), "errors": errors},
    }


def check_hiv(root: Path) -> dict[str, Any]:
    base = root / "data/models/hiv_standard"
    manifest = load_json(base / "manifest.json")
    errors: list[str] = []
    if "standard dilution" not in str(manifest.get("task", "")).casefold():
        errors.append("HIV model is not scoped to standard dilutions")
    if manifest.get("features") != HIV_FEATURES:
        errors.append("HIV feature schema/order mismatch")
    try:
        path = contained_file(base, str(manifest["model_file"]))
        if sha256(path) != str(manifest["model_sha256"]).casefold():
            errors.append("HIV model checksum mismatch")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        errors.append(str(exc))
    return {"id": "hiv_standard_research_bundle", "status": "PASS" if not errors else "FAIL", "details": {"errors": errors}}


def check_main_registry(root: Path) -> dict[str, Any]:
    registry = load_json(root / "data/models/registry.json")
    versions = registry.get("versions", {})
    active = [
        key for key, item in versions.items()
        if str(item.get("status", "")).casefold() in {"production", "locked"}
    ]
    selected = str(registry.get("production_version") or "").strip()
    if not selected and not active:
        return {
            "id": "main_diagnostic_model",
            "status": "BLOCKED_EXPECTED",
            "details": {"reason": "No independently validated production diagnostic artifact is registered.", "fail_closed_required": True},
        }
    if selected not in versions:
        return {"id": "main_diagnostic_model", "status": "FAIL", "details": {"errors": ["Production version is absent from registry"]}}
    record = versions[selected]
    errors = []
    try:
        path = contained_file(root / "data/models", str(record["file"]))
        checksum = str(record.get("file_checksum", "")).casefold()
        if len(checksum) != 64 or sha256(path) != checksum:
            errors.append("Production artifact checksum is missing or invalid")
        if not record.get("validation_protocol_id"):
            errors.append("Production artifact has no validation protocol ID")
        if str(record.get("status", "")).casefold() not in {"production", "locked"}:
            errors.append("Production artifact is not locked")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        errors.append(str(exc))
    return {"id": "main_diagnostic_model", "status": "PASS" if not errors else "FAIL", "details": {"errors": errors}}


def build_report(root: Path) -> dict[str, Any]:
    importer = (root / "src/parsel_diagnostics/api/routes/import_qpcr.py").read_text(encoding="utf-8")
    checks = [check_qpcr(root), check_hiv(root), check_main_registry(root)]
    preview_errors = []
    if '"not_established"' not in importer or '"diagnostic_use_permitted": False' not in importer:
        preview_errors.append("QuantStudio preview fail-closed boundary is missing")
    checks.append({
        "id": "quantstudio_preview_boundary",
        "status": "PASS" if not preview_errors else "FAIL",
        "details": {"inference_enabled": False, "errors": preview_errors},
    })
    evidence_exists = (root / "docs/evidence/hiv_raw_curve_feature_reconstruction_2026-12-16.md").is_file()
    checks.append({
        "id": "hiv_raw_feature_equivalence",
        "status": "BLOCKED_EXTERNAL_OR_METHOD",
        "details": {
            "evidence_file_present": evidence_exists,
            "inference_integration_permitted": False,
            "reason": "FCNA raw-feature equivalence is not established; candidate reconstruction remains disconnected.",
        },
    })
    external_gates = [
        "Actual QuantStudio 5 export and witnessed device execution.",
        "Independent reference results, provenance review, and discordance adjudication.",
        "Approved module-specific Intended Use and pre-specified acceptance criteria.",
        "Independent laboratory/statistical review and signed decision.",
        "Deployment-specific TLS, retention, least-privilege credentials, and witnessed restore.",
        "Load test on the actual deployment topology and edge benchmark on target hardware.",
        "Resolution or formal exclusion of the exploratory Ct estimator before operational use.",
    ]
    failures = [item for item in checks if item["status"] == "FAIL"]
    blocked = [item for item in checks if item["status"].startswith("BLOCKED")]
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = None
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository_commit": commit,
        "scope": "software_integrity_and_research_handoff_only",
        "software_integrity_status": "FAIL" if failures else "PASS",
        "trl5_claim_permitted": False,
        "summary": {
            "checks_passed": sum(item["status"] == "PASS" for item in checks),
            "checks_failed": len(failures),
            "blocked_gates": len(blocked) + len(external_gates),
        },
        "checks": checks,
        "external_gates": external_gates,
        "decision": "Research handoff integrity passed; product TRL 5 is not demonstrated." if not failures else "Software integrity failed; do not distribute this handoff package.",
    }


def to_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Research handoff software preflight",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Commit: {report['repository_commit'] or 'unknown'}",
        f"- Software integrity: **{report['software_integrity_status']}**",
        "- TRL 5 claim permitted: **No**",
        "",
        "## Automated checks",
        "",
        "| Check | Status |",
        "|---|---|",
    ]
    lines.extend(f"| {item['id']} | {item['status']} |" for item in report["checks"])
    lines += ["", "## External or method-dependent gates", ""]
    lines.extend(f"- {item}" for item in report["external_gates"])
    lines += ["", "## Decision", "", report["decision"], "", "This preflight is not laboratory validation, clinical evaluation, production deployment assurance, or TRL certification.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    report = build_report(root)
    json_path = args.json or root / "artifacts/research_handoff_preflight.json"
    md_path = args.markdown or root / "artifacts/research_handoff_preflight.md"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(to_markdown(report), encoding="utf-8")
    print(report["decision"])
    print(f"Software integrity: {report['software_integrity_status']}")
    print(f"Checks passed: {report['summary']['checks_passed']}; failed: {report['summary']['checks_failed']}; blocked/external: {report['summary']['blocked_gates']}")
    return 1 if report["software_integrity_status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
