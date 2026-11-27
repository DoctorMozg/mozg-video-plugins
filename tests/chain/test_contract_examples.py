"""The skeleton the contracts ship, bound with the ledger that ran its plan, goes on to a plan."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from .reading import finding_codes
from .suite import REPO, requires_programs
from .workshop import Bound, Conformed, Json, MakeWorkshop, Wanted, Workshop, load

pytestmark = requires_programs

SKELETON = REPO / "contracts" / "assembly-manifest" / "examples" / "generated-skeleton.json"
LEDGERS = REPO / "contracts" / "generation-ledger" / "examples"


def ledgers_of_the_skeleton() -> list[str]:
    """The ledger examples that ran the plan the skeleton example was made from."""
    plan_id = load(SKELETON)["sources"]["plan_id"]
    return sorted(
        each.stem for each in LEDGERS.glob("*.json") if load(each).get("plan_id") == plan_id
    )


def lengths_of(skeleton: Json) -> dict[str, Wanted]:
    """How long the file of each shot and stem runs, and whether the clip of a shot has sound. A
    shot that plays a window of its take needs the take to run to the end of the window.
    """
    lengths = {
        shot["shot_id"]: Wanted(
            shot.get("out_s", shot["planned_s"]), shot["audio_content"] != "none"
        )
        for shot in skeleton["shots"]
    }
    lengths.update({stem["stem_id"]: Wanted(stem["duration_s"]) for stem in skeleton["stems"]})
    return lengths


@dataclass(frozen=True)
class Shipped:
    """The shipped skeleton after each step, with one of the shipped ledgers."""

    workshop: Workshop
    ledger: Path
    bound: Bound
    conformed: Conformed


@pytest.fixture(scope="module", params=ledgers_of_the_skeleton())
def shipped(request: pytest.FixtureRequest, make_workshop: MakeWorkshop) -> Shipped:
    workshop = make_workshop(f"shipped_{request.param}")
    document = load(SKELETON)
    skeleton = workshop.save(document, "skeleton.json")
    ledger = workshop.supply(load(LEDGERS / f"{request.param}.json"), lengths_of(document))
    bound = workshop.bind(skeleton, ledger)
    return Shipped(workshop, ledger, bound, workshop.conform(bound.manifest))


def test_the_contracts_ship_a_ledger_for_the_plan_of_the_skeleton() -> None:
    assert ledgers_of_the_skeleton() != []


class TestBindingTheShippedExamples:
    def test_every_shot_and_every_stem_is_found_by_the_ids_the_examples_share(
        self, shipped: Shipped
    ) -> None:
        bound = load(shipped.bound.manifest)

        found = {each["status"] for each in (*bound["shots"], *bound["stems"])}

        assert found == {"ok"}, shipped.bound.run.out

    def test_the_bound_manifest_passes_the_checker_with_its_files(self, shipped: Shipped) -> None:
        run = shipped.workshop.suite.dvr_manifest("check", "--files", shipped.bound.manifest)

        assert run.status == 0, run.report
        warned = [line for line in run.out.splitlines() if line.startswith("warn ")]
        assert all("window_length_differs" in line for line in warned), run.report

    def test_a_take_with_less_usable_than_the_plan_keeps_what_is_usable(
        self, shipped: Shipped
    ) -> None:
        shots = {each["shot_id"]: each for each in load(shipped.bound.manifest)["shots"]}

        lengths = {name: round(row["out_s"] - row["in_s"], 3) for name, row in shots.items()}

        assert (lengths["s02"], lengths["s03"]) == (3.4, 3.0)
        assert shots["s02"]["planned_s"] == shots["s03"]["planned_s"] == 4


class TestThePlanOfTheShippedExamples:
    def test_it_is_not_blocked(self, shipped: Shipped) -> None:
        assert shipped.conformed.run.status == 0, shipped.conformed.run.report
        assert shipped.conformed.plan["blocked"] is False
        assert finding_codes(shipped.conformed.plan, "fail") == []

    def test_the_voice_and_the_music_of_the_skeleton_are_laid_on_tracks(
        self, shipped: Shipped
    ) -> None:
        placed = {each["stem_id"]: each["kind"] for each in shipped.conformed.plan["stems"]}

        assert placed == {each["stem_id"]: each["kind"] for each in load(SKELETON)["stems"]}
