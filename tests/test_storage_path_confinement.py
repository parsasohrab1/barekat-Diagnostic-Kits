"""Confinement tests for development-only local object-storage fallback."""

import pytest

from parsel_diagnostics.core.storage import StorageService


def test_local_fallback_allows_nested_object_keys():
    path = StorageService._local_fallback_path("qpcr-imports/ab/cd.csv")

    assert path.name == "cd.csv"
    assert "qpcr-imports" in path.parts


def test_local_fallback_rejects_directory_traversal():
    with pytest.raises(ValueError, match="escapes the local upload directory"):
        StorageService._local_fallback_path("../../outside/secret.txt")
