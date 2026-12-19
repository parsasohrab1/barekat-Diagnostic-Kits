"""Verify a research handoff ZIP, manifest, sidecar, and source commit."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def current_commit(root: Path) -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, check=True,
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def verify_package(zip_path: Path, expected_commit: str | None = None) -> dict:
    zip_path = zip_path.resolve()
    errors: list[str] = []
    checks: dict[str, object] = {}
    if not zip_path.is_file():
        return {"status": "FAIL", "errors": [f"ZIP is missing: {zip_path}"], "checks": {}}

    digest = sha256(zip_path.read_bytes())
    checks["zip_sha256"] = digest
    sidecar = Path(str(zip_path) + ".sha256")
    sidecar_match = False
    if sidecar.is_file():
        text = sidecar.read_text(encoding="utf-8", errors="replace").strip()
        match = re.match(r"^([0-9a-fA-F]{64})(?:\s+.*)?$", text)
        sidecar_match = bool(match and match.group(1).casefold() == digest)
    if not sidecar_match:
        errors.append("ZIP SHA-256 sidecar is missing or mismatched")
    checks["sidecar_match"] = sidecar_match

    try:
        with zipfile.ZipFile(zip_path) as archive:
            names = [name for name in archive.namelist() if not name.endswith("/")]
            unsafe_zip_paths: list[str] = []
            symlink_entries: list[str] = []
            for info in archive.infolist():
                normalized = info.filename.replace("\\", "/")
                path = PurePosixPath(normalized)
                if (not normalized or path.is_absolute()
                        or ".." in path.parts or (path.parts and path.parts[0].endswith(":"))):
                    unsafe_zip_paths.append(info.filename)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    symlink_entries.append(info.filename)
            if unsafe_zip_paths:
                errors.append("ZIP contains unsafe entry paths")
            if symlink_entries:
                errors.append("ZIP contains symbolic-link entries")
            if len(names) != len(set(names)):
                errors.append("ZIP contains duplicate entry paths")
            if "SHA256SUMS.txt" not in names or "HANDOFF_SOURCE_COMMIT.txt" not in names:
                errors.append("Required internal manifest or source commit file is missing")
                manifest_text = ""
                package_commit = ""
            else:
                manifest_text = archive.read("SHA256SUMS.txt").decode("utf-8-sig")
                package_commit = archive.read("HANDOFF_SOURCE_COMMIT.txt").decode("utf-8-sig").strip()
            entries: dict[str, str] = {}
            for number, line in enumerate(manifest_text.splitlines(), 1):
                if not line.strip():
                    continue
                match = re.match(r"^([0-9a-fA-F]{64})\s+[*]?(.+?)\s*$", line)
                if not match:
                    errors.append(f"Invalid manifest line {number}")
                    continue
                file_hash, filename = match.groups()
                filename = filename.replace("\\", "/")
                path = PurePosixPath(filename)
                if path.is_absolute() or ".." in path.parts:
                    errors.append(f"Unsafe manifest path: {filename}")
                    continue
                if filename in entries:
                    errors.append(f"Duplicate manifest path: {filename}")
                    continue
                entries[filename] = file_hash.casefold()

            missing = [name for name in entries if name not in names]
            bad_hashes = [
                name for name, wanted in entries.items()
                if name in names and sha256(archive.read(name)) != wanted
            ]
            uncovered = [
                name for name in names
                if name != "SHA256SUMS.txt" and name not in entries
            ]
            secrets = [
                name for name in names
                if PurePosixPath(name).name == ".env"
                or (PurePosixPath(name).name.startswith(".env.") and PurePosixPath(name).name != ".env.example")
            ]
            checks.update({
                "zip_entries": len(names),
                "manifest_entries": len(entries),
                "missing_manifest_entries": missing,
                "internal_hash_failures": bad_hashes,
                "uncovered_files": uncovered,
                "secret_env_files": secrets,
                "unsafe_zip_paths": unsafe_zip_paths,
                "symlink_entries": symlink_entries,
                "zip_paths_safe": not unsafe_zip_paths,
                "no_symlinks": not symlink_entries,
                "package_commit": package_commit,
                "manifest_hashes_pass": not missing and not bad_hashes and not uncovered,
                "no_secrets": not secrets,
            })
            if missing:
                errors.append(f"{len(missing)} manifest entries are missing")
            if bad_hashes:
                errors.append(f"{len(bad_hashes)} internal checksums are invalid")
            if uncovered:
                errors.append(f"{len(uncovered)} files are not covered by the manifest")
            if secrets:
                errors.append("ZIP contains a secret .env file")
            if expected_commit and package_commit != expected_commit:
                errors.append("Handoff package source commit does not match expected commit")
    except (OSError, zipfile.BadZipFile, UnicodeError) as exc:
        errors.append(f"Unable to inspect ZIP: {exc}")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "zip_path": str(zip_path),
        "status": "PASS" if not errors else "FAIL",
        "checks": checks,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=Path("artifacts/lab_prevalidation_2026-12-16/Parsel-Diagnostic-Kits-lab-prevalidation-2026-12-16.zip"))
    parser.add_argument("--expected-commit", default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    zip_path = args.zip if args.zip.is_absolute() else root / args.zip
    expected = args.expected_commit or current_commit(root)
    report = verify_package(zip_path, expected)
    output = args.output or root / "artifacts/lab_handoff_package_verification.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Status: {report['status']}")
    print(f"Expected commit: {expected or 'unknown'}")
    for key, value in report.get("checks", {}).items():
        print(f"{key}: {value}")
    for error in report.get("errors", []):
        print(f"ERROR: {error}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
