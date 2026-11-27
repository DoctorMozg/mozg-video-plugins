"""A manifest without inserts is planned as it was in plan version 1, which is still read."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from conform_docs import Rig
from conform_examples import ExampleFolder
from conform_regression import composite_plan
from dvrkit.conform_model import ConformPlan

GOLDEN = Path(__file__).parent / "plans_v1"
EXAMPLES = ["generated-short", "partial-with-gaps", "generated-skeleton", "footage-skeleton"]
# The shots whose manifest entry says graded, a key version 1 did not have.
GRADED = {"footage-skeleton": ["f01"]}
# Findings of audits made after version 1, which the old plans cannot hold.
LATER_FINDINGS = frozenset({"uncut_stretch"})


def golden(root: Path, name: str) -> str:
    """The text of a plan taken with version 1; `{root}` stands for the folder it was made in."""
    return (GOLDEN / f"{name}.json").read_text(encoding="utf-8").replace("{root}", str(root))


def replanned(root: Path, name: str) -> ConformPlan:
    """The plan of an example now, without the findings of audits that version 1 lacked."""
    folder = root / name
    folder.mkdir()
    plan = (
        composite_plan(Rig(folder)) if name == "composite" else ExampleFolder(folder, name).plan()
    )
    kept = tuple(item for item in plan.findings if item.code not in LATER_FINDINGS)
    return replace(plan, findings=kept)


@pytest.fixture(params=[*EXAMPLES, "composite"])
def name(request: pytest.FixtureRequest) -> str:
    return str(request.param)


class TestMainLineIsUnchanged:
    def test_the_plan_of_a_manifest_without_inserts_is_the_plan_version_1_made(
        self, tmp_path: Path, name: str
    ) -> None:
        old = ConformPlan.from_json(golden(tmp_path, name))
        graded = tuple(GRADED.get(name, ()))

        assert replanned(tmp_path, name) == replace(
            old, project=replace(old.project, graded=graded)
        )

    def test_the_golden_plans_are_plans_of_version_1(self, tmp_path: Path, name: str) -> None:
        assert json.loads(golden(tmp_path, name))["conform_plan_version"] == 1

    def test_the_new_plan_differs_from_the_old_text_in_the_version_inserts_and_graded_only(
        self, tmp_path: Path, name: str
    ) -> None:
        old = json.loads(golden(tmp_path, name))
        new = json.loads(replanned(tmp_path, name).to_json())

        assert new.pop("conform_plan_version") == 2
        assert new.pop("inserts") == []
        assert new["project"].pop("graded", []) == GRADED.get(name, [])
        old.pop("conform_plan_version")
        for entry in new["skipped"]:
            assert entry.pop("insert") is False
        assert [new["totals"].pop(key) for key in ("inserts", "inserts_skipped")] == [0, 0]
        assert new == old


class TestReadingVersionOne:
    def test_a_plan_of_version_1_is_read_with_no_inserts(self, tmp_path: Path, name: str) -> None:
        plan = ConformPlan.from_json(golden(tmp_path, name))

        assert plan.inserts == ()
        assert (plan.totals.inserts, plan.totals.inserts_skipped) == (0, 0)

    def test_it_is_written_again_as_version_2_and_read_back_whole(
        self, tmp_path: Path, name: str
    ) -> None:
        plan = ConformPlan.from_json(golden(tmp_path, name))

        again = ConformPlan.from_json(plan.to_json())

        assert again == plan
        assert json.loads(plan.to_json())["conform_plan_version"] == 2
