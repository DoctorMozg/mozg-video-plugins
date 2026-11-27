"""The example manifests: the checker finds nothing, and together they show every shot variant."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from dvrkit.manifest import ManifestChecker

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "contracts" / "assembly-manifest" / "examples"
SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "contracts" / "assembly-manifest.schema.json"
)
NAMES = sorted(path.name for path in EXAMPLES_DIR.glob("*.json"))
SKELETONS = [name for name in NAMES if "skeleton" in name]
SHOT_FIELDS = (
    "status",
    "origin",
    "transition_in",
    "audio_content",
    "criticality",
    "fallback",
)

Doc = dict[str, Any]


def _load(path: Path) -> Doc:
    document: Doc = json.loads(path.read_text(encoding="utf-8"))
    return document


def _shots(name: str) -> list[Doc]:
    shots: list[Doc] = _load(EXAMPLES_DIR / name)["shots"]
    return shots


def _allowed(schema: Doc, field: str) -> set[object]:
    """The enum of a shot field, which the schema may keep in a shared definition."""
    defs: Doc = schema["$defs"]
    definition: Doc = defs["shot"]["properties"][field]
    if "$ref" in definition:
        definition = defs[definition["$ref"].rsplit("/", 1)[1]]
    return set(definition["enum"])


@pytest.fixture(scope="module")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


@pytest.fixture(scope="module")
def schema() -> Doc:
    return _load(SCHEMA_PATH)


class TestExampleManifests:
    def test_the_folder_holds_examples(self) -> None:
        assert len(NAMES) >= 4

    @pytest.mark.parametrize("name", NAMES)
    def test_the_checker_finds_nothing_in_an_example(
        self, checker: ManifestChecker, name: str
    ) -> None:
        text = (EXAMPLES_DIR / name).read_text(encoding="utf-8")

        report = checker.check_text(text, base=EXAMPLES_DIR, verify_files=False)

        assert report.findings == ()

    def test_every_example_is_a_different_manifest(self) -> None:
        ids = [_load(EXAMPLES_DIR / name)["manifest_id"] for name in NAMES]

        assert len(set(ids)) == len(ids)

    @pytest.mark.parametrize("field", SHOT_FIELDS)
    def test_together_the_examples_use_every_value_a_shot_field_allows(
        self, schema: Doc, field: str
    ) -> None:
        used = {shot[field] for name in NAMES for shot in _shots(name) if field in shot}

        assert used == _allowed(schema, field)


class TestSkeletons:
    def test_there_are_skeleton_examples(self) -> None:
        assert len(SKELETONS) >= 2

    @pytest.mark.parametrize("name", SKELETONS)
    def test_a_skeleton_plans_every_shot_and_names_no_file(self, name: str) -> None:
        shots = _shots(name)

        assert {shot["status"] for shot in shots} == {"planned"}
        assert [key for shot in shots for key in ("file", "sha256") if key in shot] == []
