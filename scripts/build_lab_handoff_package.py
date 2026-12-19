"""Build a reproducible RUO lab-handoff ZIP from a clean Git commit and local model bundles."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_BUNDLES = (
    Path("data/models/qpcr_curve/manifest.json"),
    Path("data/models/qpcr_curve/truth_classifier.joblib"),
    Path("data/models/qpcr_curve/ct_regressor.joblib"),
    Path("data/models/hiv_standard/manifest.json"),
    Path("data/models/hiv_standard/model.joblib"),
)
ARCHIVE_EXCLUDES = (".git", ".env", ".venv", "venv", "__pycache__", ".pytest_cache")


def run_git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, timeout=30
    )
    return result.stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_clean_tree(root: Path) -> str:
    status = run_git(root, "status", "--porcelain")
    if status:
        raise RuntimeError(
            "Refusing to package a dirty worktree. Commit or stash changes first:\n" + status
        )
    return run_git(root, "rev-parse", "HEAD")


def extract_git_archive(root: Path, commit: str, destination: Path) -> None:
    archive_path = destination.parent / "source.tar"
    with archive_path.open("wb") as output:
        subprocess.run(
            ["git", "archive", "--format=tar", commit], cwd=root,
            check=True, stdout=output, timeout=120,
        )
    with tarfile.open(archive_path, "r:") as archive:
        for member in archive.getmembers():
            relative = PurePosixPath(member.name)
            if relative.is_absolute() or ".." in relative.parts:
                raise RuntimeError(f"Unsafe Git archive path: {member.name}")
            if any(part in ARCHIVE_EXCLUDES for part in relative.parts):
                continue
            if relative.name == '.env' or (relative.name.startswith('.env.') and relative.name != '.env.example'):
                continue
            if relative.parts[:2] == ('data', 'real') and relative.name != 'README.md':
                continue
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                continue
            source = archive.extractfile(member)
            if source is None:
                raise RuntimeError(f"Unable to read archive member: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            target.chmod(member.mode & 0o755 or 0o644)
    archive_path.unlink(missing_ok=True)


def run_preflight(root: Path, output_dir: Path) -> dict:
    json_path = output_dir / "research_handoff_preflight.json"
    md_path = output_dir / "research_handoff_preflight.md"
    result = subprocess.run(
        [sys.executable, "scripts/research_handoff_preflight.py",
         "--root", str(root), "--json", str(json_path), "--markdown", str(md_path)],
        cwd=root, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0 or not json_path.is_file():
        raise RuntimeError(
            "Research handoff preflight failed.\n" + result.stdout + "\n" + result.stderr
        )
    return json.loads(json_path.read_text(encoding="utf-8"))


def write_checksums(package_root: Path) -> None:
    files = sorted(
        path for path in package_root.rglob("*")
        if path.is_file() and path.name != "SHA256SUMS.txt"
    )
    lines = [f"{sha256(path)}  {path.relative_to(package_root).as_posix()}" for path in files]
    (package_root / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_package(root: Path, models_root: Path, output_dir: Path) -> Path:
    commit = require_clean_tree(root)
    missing = [str(path) for path in REQUIRED_BUNDLES if not (models_root / path.relative_to("data/models")).is_file()]
    if missing:
        raise FileNotFoundError(
            "Runtime research bundles are incomplete under " + str(models_root) + ": "
            + ", ".join(missing)
            + ". Build them with scripts/package_research_models.py first."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    preflight_dir = output_dir / "preflight"
    preflight = run_preflight(root, preflight_dir)
    if preflight.get("software_integrity_status") != "PASS":
        raise RuntimeError("Software preflight did not pass; package creation stopped.")

    short_sha = commit[:12]
    zip_path = output_dir / f"Parsel-Diagnostic-Kits-RUO-handoff-{short_sha}.zip"
    with tempfile.TemporaryDirectory(prefix=".handoff-build-", dir=output_dir) as temporary:
        package_root = Path(temporary) / "package"
        package_root.mkdir()
        extract_git_archive(root, commit, package_root)

        runtime_models = package_root / "data/models"
        runtime_models.mkdir(parents=True, exist_ok=True)
        for module in ("qpcr_curve", "hiv_standard"):
            source = models_root / module
            if not source.is_dir():
                raise FileNotFoundError(f"Missing runtime model directory: {source}")
            shutil.copytree(source, runtime_models / module)

        (package_root / "HANDOFF_SOURCE_COMMIT.txt").write_text(commit + "\n", encoding="utf-8")
        shutil.copy2(preflight_dir / "research_handoff_preflight.json",
                     package_root / "RESEARCH_HANDOFF_PREFLIGHT.json")
        shutil.copy2(preflight_dir / "research_handoff_preflight.md",
                     package_root / "RESEARCH_HANDOFF_PREFLIGHT.md")
        readme = (
            "Parsel Diagnostic Kits — Research Use Only handoff\n"
            f"Source commit: {commit}\n"
            "Scope: QPCR-CURVE amplification-pattern research and HIV-DILUTION standard rows only.\n"
            "Ct is exploratory and prohibited for operational use. HIV-DILUTION is not a patient viral-load model.\n"
            "No disease diagnosis, patient report, or clinical decision is authorized by this package.\n"
            "The included preflight checks software integrity only; it is not laboratory validation or TRL certification.\n"
            "Before any study, the receiving laboratory must approve the protocol, device/assay/lot, reference method,\n"
            "acceptance criteria, sample handling, and independent review. Do not use patient data without the\n"
            "laboratory's governance, consent/authorization, and applicable privacy controls.\n"
            "Configure secrets outside this package using a protected environment-specific .env file.\n"
        )
        (package_root / "HANDOFF_README.txt").write_text(readme, encoding="utf-8")
        write_checksums(package_root)

        temporary_zip = Path(temporary) / zip_path.name
        with zipfile.ZipFile(temporary_zip, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9) as archive:
            for path in sorted(package_root.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(package_root).as_posix())
        temporary_zip.replace(zip_path)

    digest = sha256(zip_path)
    Path(str(zip_path) + ".sha256").write_text(
        f"{digest}  {zip_path.name}\n", encoding="utf-8"
    )
    verifier = subprocess.run(
        [sys.executable, "scripts/verify_lab_handoff_package.py",
         "--zip", str(zip_path), "--expected-commit", commit,
         "--output", str(output_dir / "package_verification.json")],
        cwd=root, capture_output=True, text=True, timeout=120,
    )
    if verifier.returncode != 0:
        raise RuntimeError("Package verifier failed.\n" + verifier.stdout + "\n" + verifier.stderr)
    return zip_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-root", type=Path, default=Path("data/models"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/lab_handoff"))
    args = parser.parse_args()
    models_root = args.models_root if args.models_root.is_absolute() else ROOT / args.models_root
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    try:
        package = build_package(ROOT, models_root.resolve(), output_dir.resolve())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"HANDOFF PACKAGE FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"HANDOFF PACKAGE READY: {package}")
    print(f"SHA-256: {sha256(package)}")
    print(f"Verification report: {output_dir / 'package_verification.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
