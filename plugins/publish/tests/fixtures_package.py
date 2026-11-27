"""Fixtures for the example packages and contract examples the listing is held to."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

import pytest
from document_edits import Json, edited
from pubkit.strict_json import read_json_file

# The contract examples belong to the whole suite, so the tests read them from the checkout.
CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"

SuiteExample = Callable[[str, str], Json]
MakeDocument = Callable[..., Json]
WritePackage = Callable[..., Path]


@pytest.fixture
def examples_dir() -> Path:
    return CONTRACTS_DIR / "production-package" / "examples"


@pytest.fixture
def suite_example() -> SuiteExample:
    """Reads an example of any contract; every call decodes it afresh, so a test may edit it."""

    def load(contract: str, name: str) -> Json:
        path = CONTRACTS_DIR / contract / "examples" / f"{name}.json"
        return cast(Json, read_json_file(path, f"the {contract} example {name}"))

    return load


@pytest.fixture
def make_document(suite_example: SuiteExample) -> MakeDocument:
    """The harbour package example, edited by paths such as `{"brief.runtime_s": 6}`."""

    def make(edits: Mapping[str, object] | None = None) -> Json:
        return edited(suite_example("production-package", "harbour-morning"), edits or {})

    return make


@pytest.fixture
def write_package(make_document: MakeDocument, examples_dir: Path, tmp_path: Path) -> WritePackage:
    """Writes the harbour package, with edits, and its script beside it; gives the package path."""

    def write(edits: Mapping[str, object] | None = None, *, script: str | None = None) -> Path:
        document = make_document(edits)
        name = document["script"]["file"]
        text = script if script is not None else (examples_dir / name).read_text(encoding="utf-8")
        named = Path(name)
        # A test may name a script outside the folder to see it refused; nothing is written there.
        if not named.is_absolute() and ".." not in named.parts:
            (tmp_path / named).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / named).write_text(text, encoding="utf-8")
        path = tmp_path / f"{document['package_id']}.json"
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    return write
