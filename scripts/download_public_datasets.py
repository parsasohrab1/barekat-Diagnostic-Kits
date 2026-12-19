#!/usr/bin/env python3
"""Download approved public qPCR research datasets without modifying source files.

Arizona surveillance data is intentionally excluded pending explicit reuse-term review.
Only the GitHub-hosted qPCR-amp-call files and unrestricted CC0 Harvard Dataverse files
are downloaded. SHA-256 hashes and retrieval metadata are recorded locally.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real"
USER_AGENT = "Parsel-Diagnostic-Kits-research-data-ingestion/1.0"

QPCR_FILES = {
    "raw_training.csv": {
        "url": "https://raw.githubusercontent.com/bbrintz/qPCR-amp-call/main/raw_training.csv",
        "bytes": 30_921_212,
    },
    "qpcr_training_data.csv": {
        "url": "https://raw.githubusercontent.com/bbrintz/qPCR-amp-call/main/qpcr_training_data.csv",
        "bytes": 39_852_277,
    },
    "niger_final.csv": {
        "url": "https://raw.githubusercontent.com/bbrintz/qPCR-amp-call/main/niger_final.csv",
        "bytes": 77_948_217,
    },
}
DATAVERSE_METADATA_URL = (
    "https://dataverse.harvard.edu/api/datasets/:persistentId/"
    "?persistentId=doi:10.7910/DVN/0QQNPF"
)
ARTUS_EXPECTED = {"amplificationDataRaw", "dictionary", "viralLoads"}


def _open(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=90)


def _download(url: str, destination: Path, expected_bytes: int | None = None) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    byte_count = 0
    fd, temp_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".part", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as target, _open(url) as response:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                target.write(chunk)
                digest.update(chunk)
                byte_count += len(chunk)
        if expected_bytes is not None and byte_count != expected_bytes:
            raise RuntimeError(
                f"Size mismatch for {destination.name}: expected {expected_bytes}, got {byte_count}"
            )
        os.replace(temp_name, destination)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    return {
        "file": str(destination),
        "source_url": url,
        "bytes": byte_count,
        "sha256": digest.hexdigest(),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def download_qpcr_amp_call(output: Path) -> list[dict[str, Any]]:
    target = output / "qpcr_amp_call"
    results = []
    for filename, info in QPCR_FILES.items():
        results.append(_download(info["url"], target / filename, info["bytes"]))
    return results


def download_artus_hiv(output: Path) -> list[dict[str, Any]]:
    with _open(DATAVERSE_METADATA_URL) as response:
        payload = json.load(response)
    if payload.get("status") != "OK":
        raise RuntimeError(f"Dataverse metadata request failed: {payload.get('status')}")
    files = payload.get("data", {}).get("latestVersion", {}).get("files", [])
    selected: dict[str, tuple[int, str]] = {}
    for item in files:
        data_file = item.get("dataFile", {})
        filename = data_file.get("filename") or item.get("label") or ""
        stem = Path(filename).stem
        if stem not in ARTUS_EXPECTED:
            continue
        if item.get("restricted") or data_file.get("restricted"):
            raise RuntimeError(f"Refusing to download restricted Dataverse file: {filename}")
        file_id = data_file.get("id")
        if file_id is None:
            raise RuntimeError(f"Missing Dataverse file ID for {filename}")
        selected[stem] = (int(file_id), filename)
    missing = ARTUS_EXPECTED - set(selected)
    if missing:
        raise RuntimeError(f"Dataverse metadata did not expose expected files: {sorted(missing)}")

    results = []
    for stem in sorted(selected):
        file_id, filename = selected[stem]
        url = f"https://dataverse.harvard.edu/api/access/datafile/{file_id}"
        results.append(_download(url, output / "artus_hiv" / filename))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("all", "qpcr-amp-call", "artus-hiv"), default="all")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.dry_run:
        print(f"Output directory: {args.output}")
        if args.source in ("all", "qpcr-amp-call"):
            for name, info in QPCR_FILES.items():
                print(f"qPCR-amp-call: {name} ({info['bytes']} bytes) <- {info['url']}")
        if args.source in ("all", "artus-hiv"):
            print(f"artus HIV-1: resolve public file IDs from {DATAVERSE_METADATA_URL}")
        print("Arizona surveillance: intentionally excluded pending reuse-term review.")
        return

    results: list[dict[str, Any]] = []
    if args.source in ("all", "qpcr-amp-call"):
        results.extend(download_qpcr_amp_call(args.output))
    if args.source in ("all", "artus-hiv"):
        results.extend(download_artus_hiv(args.output))

    manifest_dir = args.output / "metadata"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "download_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "files": results,
                "note": "Source files are preserved byte-for-byte; SHA-256 hashes identify retrieved copies.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Downloaded {len(results)} files. Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
