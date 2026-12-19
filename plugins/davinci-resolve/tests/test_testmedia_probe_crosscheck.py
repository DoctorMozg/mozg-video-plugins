"""The findings a dataset documents are the ones dvr-probe prints for its clips.

This is the only place where dvr-testmedia reaches into dvr-probe (`probe` and `probe_rules`),
so a change there that moves a finding shows up here and nowhere else.
"""

from __future__ import annotations

from typing import Any

import pytest
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import Expectation, ProbeRules
from testmedia_dataset_docs import DatasetShelf, read_document
from testmedia_docs import requires_render

AI_CLIPS = ("s01.mp4", "s02.mp4", "s03.mp4", "s04.mp4", "s05.mp4", "s06_a1.mp4", "s06_a2.mp4")
FOOTAGE_CLIPS = ("cam_a01.mp4", "cam_a02.mp4", "cam_b01.mp4", "cam_b02.mp4")
CASES = [("ai-batch", name) for name in AI_CLIPS] + [("footage", name) for name in FOOTAGE_CLIPS]


@pytest.fixture(scope="module")
def shelf(tmp_path_factory: pytest.TempPathFactory) -> DatasetShelf:
    return DatasetShelf(tmp_path_factory.mktemp("crosscheck"))


def documented_row(shelf: DatasetShelf, dataset: str, name: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = read_document(shelf.dataset(dataset), "dataset.json")["rows"]
    return next(item for item in rows if item["file"] == name)


def expectation_of(shelf: DatasetShelf, dataset: str, row: dict[str, Any]) -> Expectation:
    """What the shot of a row expects; a footage clip is judged by the project, not by a range."""
    skeleton = read_document(shelf.dataset(dataset), "skeleton.json")
    project = skeleton["project"]
    shots = {shot["shot_id"]: shot for shot in skeleton["shots"]}
    shot = shots[row["shot_id"].split(",")[0]]
    generated = shot["origin"] == "generated"
    return Expectation(
        planned_s=shot["planned_s"] if generated else None,
        fps=project["timeline_fps"],
        size=(project["width"], project["height"]),
        audio_rate=project["audio_rate"],
        audio_content=shot["audio_content"],
        origin=shot["origin"],
    )


def probe_findings(shelf: DatasetShelf, dataset: str, name: str) -> list[tuple[str, str]]:
    row = documented_row(shelf, dataset, name)
    facts = MediaProber().probe(shelf.dataset(dataset) / name)
    found = ProbeRules().findings_for(facts, expectation_of(shelf, dataset, row))
    return [(item.level, item.code) for item in found]


@requires_render
class TestDocumentedFindings:
    @pytest.mark.parametrize(("dataset", "name"), CASES)
    def test_dvr_probe_finds_what_the_index_says_it_finds(
        self, shelf: DatasetShelf, dataset: str, name: str
    ) -> None:
        documented = documented_row(shelf, dataset, name)["expect"]["probe"]

        assert probe_findings(shelf, dataset, name) == [
            (item["level"], item["code"]) for item in documented
        ]

    @pytest.mark.parametrize(("dataset", "name"), CASES)
    def test_a_clip_fails_the_gate_only_when_it_is_the_damaged_one(
        self, shelf: DatasetShelf, dataset: str, name: str
    ) -> None:
        levels = {level for level, _ in probe_findings(shelf, dataset, name)}

        assert ("fail" in levels) is (name == "s06_a1.mp4")
