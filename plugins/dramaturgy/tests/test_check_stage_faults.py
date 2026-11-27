"""Every mistake that a skill once looked for by hand is a finding of `dramakit check`."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.cli import EXIT_OK, EXIT_USAGE
from fault_docs import BIBLE, SHOTS, STORY, Fault, Finding, left_out
from frame_docs import WITH_FRAME
from seal_docs import put_files
from stage_docs import STAGE_NAMES, WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

WhatItAdds = Callable[[Fault, str], tuple[int, list[Finding]]]

FAULTS = [
    pytest.param(fault, id=f"{fault.stage}: {fault.summary}") for fault in (*STORY, *BIBLE, *SHOTS)
]
# What each rule of the two hand checks is held at: the stage of its skill.
DUE_AT = [
    ("SCR-036", "story"),
    ("SCR-038", "story"),
    ("CHR-002", "bible"),
    ("CHR-004", "bible"),
    *[(f"CHR-0{number}", "bible") for number in range(12, 22)],
    *[(f"SHT-0{number}", "shots") for number in range(29, 33)],
    ("TIM-013", "shots"),
]
NEW_RULES = [rule for rule, _ in DUE_AT if rule not in ("CHR-002", "CHR-004")]
SUPPLIED: Json = {"assets[0].source": "library", "assets[0].file": "plate.png"}
STOCK_REFUSAL = "assets[0].source must be one of ['generate', 'user', 'library'], got 'stock'"


def findings_of(report: Json) -> list[Finding]:
    return [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]


@pytest.fixture
def what_it_adds(write_cut: WriteCut) -> WhatItAdds:
    """The findings and the exit status that a fault brings to an example at a stage."""

    def run(fault: Fault, stage: str) -> tuple[int, list[Finding]]:
        cut_at = None if stage == "package" else stage
        argv = ("--stage", stage, *fault.flags)
        _, clean, _ = check_at(write_cut(cut_at, base=fault.base), *argv)
        broken = left_out(write_cut(cut_at, base=fault.base, edits=fault.edits), *fault.unset)
        status, report, _ = check_at(broken, *argv)
        known = findings_of(clean)
        return status, [each for each in findings_of(report) if each not in known]

    return run


class TestAMistakeAtTheStageOfItsSkill:
    @pytest.mark.parametrize("fault", FAULTS)
    def test_it_is_one_finding_of_the_rule_at_the_place_that_the_hand_check_named(
        self, what_it_adds: WhatItAdds, fault: Fault
    ) -> None:
        status, added = what_it_adds(fault, fault.stage)

        assert (status, added) == (fault.status, list(fault.expect))


class TestTheSameMistakeAtThePackageStage:
    @pytest.mark.parametrize("fault", FAULTS)
    def test_it_is_told_once_by_the_rule_of_its_stage_and_not_again_by_another(
        self, what_it_adds: WhatItAdds, fault: Fault
    ) -> None:
        status, added = what_it_adds(fault, "package")

        assert (status, added) == (fault.status, [*fault.expect, *fault.later])


class TestEveryNewRuleHasAMistakeThatShowsIt:
    @pytest.mark.parametrize("rule", NEW_RULES)
    def test_a_package_in_the_table_is_found_by_it(self, rule: str) -> None:
        told = {found[0] for fault in (*STORY, *BIBLE, *SHOTS) for found in fault.expect}

        assert rule in told


class TestTheStageThatOwesARule:
    @pytest.mark.parametrize(("rule", "stage"), DUE_AT)
    def test_it_is_due_at_the_stage_of_its_skill_and_still_to_come_before(
        self, write_cut: WriteCut, rule: str, stage: str
    ) -> None:
        before = STAGE_NAMES[STAGE_NAMES.index(stage) - 1]

        _, at, _ = check_at(write_cut(stage), "--stage", stage)
        _, earlier, _ = check_at(write_cut(before), "--stage", before)

        due = {entry["rule"] for entry in (*at["ran"], *at["skipped"])}
        assert (rule in due, rule in earlier["later"]) == (True, True)


class TestAFirstFrameBeforeTheShots:
    def test_it_is_no_plate_that_reaches_nothing_while_no_shot_can_open_on_it(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("bible", edits=WITH_FRAME), "--stage", "bible")

        assert [each for each in findings_of(report) if each[0] == "CHR-016"] == []

    def test_it_is_found_once_the_shots_are_written_and_none_opens_on_it(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("shots", edits=WITH_FRAME), "--stage", "shots")

        assert [each for each in findings_of(report) if each[0] == "CHR-016"] == [
            ("CHR-016", "assets[2]", "warning")
        ]


class TestTheFilesOfSuppliedAssets:
    def test_a_file_that_the_folder_has_is_no_finding(self, write_cut: WriteCut) -> None:
        package = write_cut("bible", edits=SUPPLIED)
        put_files(package.parent, "plate.png")

        status, report, _ = check_at(package, "--stage", "bible", "--files")

        assert (status, findings_of(report)) == (EXIT_OK, [])

    def test_a_folder_in_the_place_of_the_file_is_not_the_file(self, write_cut: WriteCut) -> None:
        package = write_cut("bible", edits=SUPPLIED)
        (package.parent / "plate.png").mkdir()

        _, report, _ = check_at(package, "--stage", "bible", "--files")

        assert [each[:2] for each in findings_of(report)] == [("CHR-014", "assets[0].file")]

    def test_the_disk_is_not_looked_at_unless_the_option_asks_for_it(
        self, write_cut: WriteCut
    ) -> None:
        status, report, _ = check_at(write_cut("bible", edits=SUPPLIED), "--stage", "bible")

        skipped = [entry["rule"] for entry in report["skipped"]]
        assert (status, findings_of(report), "CHR-014" in skipped) == (EXIT_OK, [], True)


class TestAnAssetSourceNobodyKnows:
    @pytest.mark.parametrize("stage", ["bible", "package"])
    def test_the_package_is_refused_before_any_check_runs(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        cut_at = None if stage == "package" else stage

        status, report, err = check_at(
            write_cut(cut_at, edits={"assets[0].source": "stock"}), "--stage", stage
        )

        assert (status, report, err.strip().endswith(STOCK_REFUSAL)) == (EXIT_USAGE, {}, True)
