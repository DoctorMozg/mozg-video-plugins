"""The exporter-output examples of the contracts are what `package export` writes."""

from __future__ import annotations

import io
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK
from fixtures_package import CONTRACTS_DIR, SuiteExample

HARBOUR_MADE = datetime(2026, 10, 18, 16, 20, tzinfo=UTC)
KITCHEN_MADE = datetime(2026, 10, 19, 10, 0, tzinfo=UTC)

# The package, the option that asks for the document, the example of the contract, its time.
WRITTEN = [
    pytest.param(
        "harbour-morning",
        "--assembly-manifest",
        "assembly-manifest/examples/generated-skeleton.json",
        HARBOUR_MADE,
        id="the skeleton of the generated package",
    ),
    pytest.param(
        "kitchen-recap",
        "--assembly-manifest",
        "assembly-manifest/examples/footage-skeleton.json",
        KITCHEN_MADE,
        id="the skeleton of the footage package",
    ),
    pytest.param(
        "harbour-morning",
        "--generation-plan",
        "generation-plan/examples/harbour-morning.json",
        HARBOUR_MADE,
        id="the plan of the generated package",
    ),
]


# What a ledger link names in the skeleton: a shot, or a stem.
LINKED_IN_THE_SKELETON = {"shot_id": "shots", "narration_id": "stems", "cue_id": "stems"}
SKELETON_KEYS = {"shots": "shot_id", "stems": "stem_id"}


def exported_in_a_film(
    examples_dir: Path, tmp_path: Path, package: str, option: str, moment: datetime
) -> Path:
    """Exports a package example laid out as a film is, the package in drama/ and the document in
    drama/export/r1, so that a folder the document names reads the same on every machine.
    """
    drama = tmp_path / "drama"
    written = drama / "export" / "r1" / "document.json"
    written.parent.mkdir(parents=True)
    for suffix in (".json", ".fountain"):
        shutil.copy(examples_dir / f"{package}{suffix}", drama / f"{package}{suffix}")
    argv = ["package", "export", str(drama / f"{package}.json"), option, str(written)]
    status = build_command_line(now=lambda: moment).run(argv, io.StringIO(), io.StringIO())
    assert status == EXIT_OK
    return written


class TestWhatTheExamplesAre:
    @pytest.mark.parametrize(("package", "option", "example", "moment"), WRITTEN)
    def test_the_example_is_the_file_the_command_writes_for_its_package(
        self,
        examples_dir: Path,
        tmp_path: Path,
        package: str,
        option: str,
        example: str,
        moment: datetime,
    ) -> None:
        written = exported_in_a_film(examples_dir, tmp_path, package, option, moment)
        assert written.read_text(encoding="utf-8") == (CONTRACTS_DIR / example).read_text(
            encoding="utf-8"
        )


class TestTheHarbourExamplesShareTheirIds:
    def test_every_link_of_the_ledger_names_a_shot_or_stem_of_the_skeleton(
        self, suite_example: SuiteExample
    ) -> None:
        skeleton = suite_example("assembly-manifest", "generated-skeleton")
        known = {
            link: {each[SKELETON_KEYS[section]] for each in skeleton[section]}
            for link, section in LINKED_IN_THE_SKELETON.items()
        }
        entries = suite_example("generation-ledger", "harbour-morning")["entries"]
        assert [
            (entry["tool_use_id"], link, name)
            for entry in entries
            for link, name in entry.get("links", {}).items()
            if link in known and name not in known[link]
        ] == []
