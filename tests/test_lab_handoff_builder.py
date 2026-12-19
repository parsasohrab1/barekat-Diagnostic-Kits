from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from scripts.build_lab_handoff_package import (
    extract_git_archive,
    require_clean_tree,
    write_checksums,
)


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def test_require_clean_tree_rejects_uncommitted_changes(tmp_path: Path) -> None:
    git(tmp_path, "init")
    git(tmp_path, "config", "user.email", "ci@example.invalid")
    git(tmp_path, "config", "user.name", "CI")
    (tmp_path / "README.md").write_text("committed\n", encoding="utf-8")
    git(tmp_path, "add", "README.md")
    git(tmp_path, "commit", "-m", "initial")
    commit = require_clean_tree(tmp_path)
    assert len(commit) == 40

    (tmp_path / "README.md").write_text("uncommitted\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="dirty worktree"):
        require_clean_tree(tmp_path)


def test_git_archive_uses_requested_commit_snapshot(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.email", "ci@example.invalid")
    git(repo, "config", "user.name", "CI")
    (repo / "README.md").write_text("committed snapshot\n", encoding="utf-8")
    git(repo, "add", "README.md")
    git(repo, "commit", "-m", "snapshot")
    commit = git(repo, "rev-parse", "HEAD")
    (repo / "README.md").write_text("dirty worktree content\n", encoding="utf-8")

    destination = tmp_path / "extracted"
    destination.mkdir()
    extract_git_archive(repo, commit, destination)

    assert (destination / "README.md").read_text(encoding="utf-8") == "committed snapshot\n"


def test_checksum_manifest_covers_all_package_files(tmp_path: Path) -> None:
    nested = tmp_path / "docs"
    nested.mkdir()
    source = nested / "handoff.md"
    source.write_text("RUO handoff\n", encoding="utf-8")

    write_checksums(tmp_path)

    line = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").strip()
    expected = hashlib.sha256(source.read_bytes()).hexdigest()
    assert line == f"{expected}  docs/handoff.md"
