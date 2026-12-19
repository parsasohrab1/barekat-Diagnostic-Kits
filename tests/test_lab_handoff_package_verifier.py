from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

from scripts.verify_lab_handoff_package import verify_package


def make_package(tmp_path: Path, commit: str = "abc123") -> Path:
    files = {
        "README.txt": b"handoff",
        "HANDOFF_SOURCE_COMMIT.txt": commit.encode(),
        ".env.example": b"APP_ENV=development\n",
        "data/model.bin": b"model",
    }
    manifest = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    target = tmp_path / "handoff.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("SHA256SUMS.txt", manifest)
    Path(str(target) + ".sha256").write_text(f"{hashlib.sha256(target.read_bytes()).hexdigest()}  handoff.zip\n")
    return target


def test_package_verifier_accepts_valid_zip(tmp_path: Path):
    report = verify_package(make_package(tmp_path), "abc123")
    assert report["status"] == "PASS"
    assert report["checks"]["manifest_hashes_pass"] is True
    assert report["checks"]["no_secrets"] is True


def test_package_verifier_rejects_stale_commit(tmp_path: Path):
    report = verify_package(make_package(tmp_path), "new-commit")
    assert report["status"] == "FAIL"
    assert any("source commit" in error for error in report["errors"])


def test_package_verifier_rejects_internal_tampering(tmp_path: Path):
    source = make_package(tmp_path)
    altered = tmp_path / "altered.zip"
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(altered, "w") as target:
        for name in original.namelist():
            data = original.read(name)
            if name == "README.txt":
                data = b"tampered"
            target.writestr(name, data)
    Path(str(altered) + ".sha256").write_text(f"{hashlib.sha256(altered.read_bytes()).hexdigest()}  altered.zip\n")
    report = verify_package(altered, "abc123")
    assert report["status"] == "FAIL"
    assert report["checks"]["internal_hash_failures"] == ["README.txt"]


def test_package_verifier_rejects_secret_env_file(tmp_path: Path):
    source = make_package(tmp_path)
    altered = tmp_path / "secret.zip"
    with zipfile.ZipFile(source) as original:
        payload = {name: original.read(name) for name in original.namelist()}
    payload[".env"] = b"SECRET=value"
    payload["SHA256SUMS.txt"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in payload.items() if name != "SHA256SUMS.txt"
    ).encode()
    with zipfile.ZipFile(altered, "w") as target:
        for name, data in payload.items():
            target.writestr(name, data)
    Path(str(altered) + ".sha256").write_text(f"{hashlib.sha256(altered.read_bytes()).hexdigest()}  secret.zip\n")
    report = verify_package(altered, "abc123")
    assert report["status"] == "FAIL"
    assert report["checks"]["secret_env_files"] == [".env"]

def test_package_verifier_rejects_path_traversal_entry(tmp_path: Path):
    source = make_package(tmp_path)
    altered = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(altered, "w") as target:
        for name in original.namelist():
            target.writestr(name, original.read(name))
        target.writestr("../outside.txt", b"must not escape extraction root")
    Path(str(altered) + ".sha256").write_text(
        f"{hashlib.sha256(altered.read_bytes()).hexdigest()}  unsafe.zip\\n"
    )
    report = verify_package(altered, "abc123")
    assert report["status"] == "FAIL"
    assert report["checks"]["zip_paths_safe"] is False
    assert report["checks"]["unsafe_zip_paths"] == ["../outside.txt"]


def test_package_verifier_rejects_symlink_entry(tmp_path: Path):
    source = make_package(tmp_path)
    altered = tmp_path / "symlink.zip"
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(altered, "w") as target:
        for name in original.namelist():
            target.writestr(name, original.read(name))
        link = zipfile.ZipInfo("data/model-link")
        link.create_system = 3
        link.external_attr = (0o120777 << 16)
        target.writestr(link, b"../../outside")
    Path(str(altered) + ".sha256").write_text(
        f"{hashlib.sha256(altered.read_bytes()).hexdigest()}  symlink.zip\\n"
    )
    report = verify_package(altered, "abc123")
    assert report["status"] == "FAIL"
    assert report["checks"]["no_symlinks"] is False
    assert report["checks"]["symlink_entries"] == ["data/model-link"]
