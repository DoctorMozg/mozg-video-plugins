"""Contract compatibility at the two film input boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fixtures_package import SuiteExample
from pubkit.errors import PubError
from pubkit.listing_corpus import read_package
from pubkit.listing_cuts import cut_of_manifest


@pytest.mark.parametrize(
    ("contract", "example"),
    [("production-package", "harbour-morning"), ("assembly-manifest", "generated-short")],
)
@pytest.mark.parametrize("version", [None, "latest", "99.0.0", "older", "newer"])
def test_input_version(
    suite_example: SuiteExample, tmp_path: Path, contract: str, example: str, version: str | None
) -> None:
    document = suite_example(contract, example)
    major = document.pop("contract_version").split(".")[0]
    if version is not None:
        document["contract_version"] = {"older": f"{major}.0.0", "newer": f"{major}.999.0"}.get(
            version, version
        )
    path = tmp_path / "input.json"
    path.write_text(json.dumps(document))
    read = read_package if contract == "production-package" else cut_of_manifest
    if version == "older":
        assert read(path)
    else:
        with pytest.raises(PubError, match=r"contract_version|another major|newer than"):
            read(path)
