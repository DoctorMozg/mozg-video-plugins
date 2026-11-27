"""Fixtures shared by the ffkit tests."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from ffkit.manifest import Manifest, load_manifest

# The repository's pytest settings leave this folder off the path, and the tests share helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from builders import Document


@pytest.fixture
def write_manifest(tmp_path: Path) -> Callable[[Document], Manifest]:
    def write(doc: Document) -> Manifest:
        path = tmp_path / "manifest.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return load_manifest(path)

    return write
