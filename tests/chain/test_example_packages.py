"""Both production-package examples through export, falkit plan check and dvr-manifest check."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from .reading import sha256_of
from .suite import requires_programs
from .workshop import Exported, Json, MakeWorkshop, Workshop, example, load

pytestmark = requires_programs

EXAMPLES = ["harbour-morning", "kitchen-recap"]


@dataclass(frozen=True)
class Walked:
    """An example placed in a workshop and exported, with the hash its file had before that."""

    workshop: Workshop
    exported: Exported
    package: Json
    package_sha256: str


def dangling_links(plan: Json, skeleton: Json) -> list[str]:
    """The links of the plan that name no shot or stem of the skeleton, the join bind relies on."""
    shots = {shot["shot_id"] for shot in skeleton["shots"]}
    stems = {stem["stem_id"] for stem in skeleton["stems"]}
    wanted = {"shot_id": shots, "narration_id": stems, "cue_id": stems}
    return [
        f"{request['id']}: {key} {value!r}"
        for request in plan["requests"]
        for key, value in request.get("links", {}).items()
        if key in wanted and value not in wanted[key]
    ]


@pytest.fixture(scope="module", params=EXAMPLES)
def walked(request: pytest.FixtureRequest, make_workshop: MakeWorkshop) -> Walked:
    workshop = make_workshop(request.param)
    package = example(request.param)
    placed = workshop.place(package)
    before = sha256_of(placed)
    return Walked(workshop, workshop.export(placed), package, before)


class TestAnExampleExported:
    def test_falkit_accepts_the_plan(self, walked: Walked) -> None:
        run = walked.workshop.suite.falkit("plan", "check", walked.exported.plan)

        assert run.status == 0, run.report

    def test_dvr_manifest_passes_the_skeleton_strictly(self, walked: Walked) -> None:
        run = walked.workshop.suite.dvr_manifest("check", "--strict", walked.exported.skeleton)

        assert run.status == 0, run.report

    def test_the_plan_and_the_skeleton_name_the_package_they_came_from(
        self, walked: Walked
    ) -> None:
        plan, skeleton = load(walked.exported.plan), load(walked.exported.skeleton)
        package_id = walked.package["package_id"]

        assert plan["project"] == package_id
        assert skeleton["sources"] == {"package_id": package_id, "plan_id": plan["plan_id"]}

    def test_every_link_of_the_plan_names_a_shot_or_stem_of_the_skeleton(
        self, walked: Walked
    ) -> None:
        plan, skeleton = load(walked.exported.plan), load(walked.exported.skeleton)

        assert dangling_links(plan, skeleton) == []

    def test_the_package_file_is_left_as_it_was(self, walked: Walked) -> None:
        assert sha256_of(walked.exported.package) == walked.package_sha256
