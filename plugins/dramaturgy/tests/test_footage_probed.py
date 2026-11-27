"""PKG-008: every clip of the inventory has a probed duration and a file on disk."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from dramakit.findings import FixKind, Issue
from dramakit.footage_files import gather_file_facts
from dramakit.footage_probed import inventory_probed
from dramakit.subject import Subject, Unavailable
from footage_docs import lasting, looked_at, put_clips
from issue_docs import one, paths

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# The kitchen example lists A001_C003.mov and A001_C007.mov, and its clips last 41.2 and 18.5 s.
FIRST_MISSING = {"A001_C003.mov": "was not found at '/shoot/A001_C003.mov'"}
BOTH_MISSING = FIRST_MISSING | {"A001_C007.mov": "was not found at '/shoot/A001_C007.mov'"}
NOT_PROBED = lasting(0, 0)
FIRST, SECOND = "A001_C003.mov", "A001_C007.mov"


def unchanged(subject: Subject) -> Subject:
    return subject


def seen(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    problems: Mapping[str, str] | None = None,
) -> list[Issue]:
    """What the check finds once the file system has been asked."""
    return inventory_probed(looked_at(make_subject(edits, base="kitchen"), problems))


def unseen(make_subject: MakeSubject, edits: Mapping[str, object] | None = None) -> list[Issue]:
    """What the check finds when nobody has looked at the files."""
    return inventory_probed(make_subject(edits, base="kitchen"))


def findings_of_the_rule(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [each for each in report["findings"] if each["rule"] == "PKG-008"]


class TestTheDuration:
    def test_the_kitchen_example_has_probed_clips_whose_files_are_there(
        self, make_subject: MakeSubject
    ) -> None:
        assert seen(make_subject) == []

    def test_a_clip_that_lasts_nothing_was_not_probed(self, make_subject: MakeSubject) -> None:
        issue = one(seen(make_subject, NOT_PROBED))

        assert (issue.path, issue.message, issue.quote) == (
            "footage[0].duration_s",
            "The clip 'A001_C003' has no probed duration, for it lasts 0 s.",
            "footage[0].duration_s is 0; a probed clip lasts more than 0 s",
        )

    def test_the_fix_sends_the_file_to_the_probe(self, make_subject: MakeSubject) -> None:
        issue = one(seen(make_subject, NOT_PROBED))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.MECHANICAL,
            "Probe the file with `dvr-probe --json` and take the clip record from "
            "`dramakit footage inventory`.",
        )

    def test_a_clip_that_lasts_less_than_nothing_was_not_probed_either(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(seen(make_subject, lasting(1, -3)))

        assert (issue.path, "lasts -3 s" in issue.message) == ("footage[1].duration_s", True)

    def test_a_clip_of_a_single_frame_is_probed(self, make_subject: MakeSubject) -> None:
        assert seen(make_subject, lasting(0, 0.04)) == []

    def test_every_clip_without_a_duration_is_reported_in_the_order_of_the_inventory(
        self, make_subject: MakeSubject
    ) -> None:
        issues = seen(make_subject, lasting(0, 0) | lasting(1, 0))

        assert paths(issues) == ["footage[0].duration_s", "footage[1].duration_s"]


class TestTheFile:
    def test_a_file_that_is_not_there_is_reported_with_what_the_look_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(seen(make_subject, problems=FIRST_MISSING))

        assert (issue.path, issue.message, issue.quote) == (
            "footage[0].file",
            "The file 'A001_C003.mov' of the clip 'A001_C003' "
            "was not found at '/shoot/A001_C003.mov'.",
            "footage[0].file is 'A001_C003.mov'; every clip of the inventory must exist as a file",
        )

    def test_the_fix_is_for_a_person_to_choose(self, make_subject: MakeSubject) -> None:
        issue = one(seen(make_subject, problems=FIRST_MISSING))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Point the clip at its file, put the file back, or take the clip out of the inventory.",
        )

    def test_the_file_of_the_second_clip_is_placed_at_the_second_clip(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(seen(make_subject, problems={"A001_C007.mov": "was not found at '/x'"}))

        assert issue.path == "footage[1].file"

    def test_a_problem_with_a_file_that_no_clip_names_is_not_a_fault_of_the_inventory(
        self, make_subject: MakeSubject
    ) -> None:
        assert seen(make_subject, problems={"B002_C001.mov": "was not found at '/x'"}) == []

    def test_every_clip_that_names_the_file_is_reported(self, make_subject: MakeSubject) -> None:
        edits = {"footage[1].file": "A001_C003.mov"}

        issues = seen(make_subject, edits, FIRST_MISSING)

        assert paths(issues) == ["footage[0].file", "footage[1].file"]

    def test_a_clip_without_a_duration_and_a_file_gets_both_faults_before_the_next_clip(
        self, make_subject: MakeSubject
    ) -> None:
        issues = seen(make_subject, NOT_PROBED, BOTH_MISSING)

        assert paths(issues) == ["footage[0].duration_s", "footage[0].file", "footage[1].file"]


class TestTheTextOfAMessage:
    def test_a_name_from_the_package_cannot_steer_the_terminal(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"footage[0].id": "A\x1b[2J", "footage[0].file": "B\x1b[2J.mov"}

        issue = one(seen(make_subject, edits, {"B\x1b[2J.mov": "was not found at '/x'"}))

        assert issue.message == ("The file 'B?[2J.mov' of the clip 'A?[2J' was not found at '/x'.")

    def test_a_very_long_name_is_cut_short(self, make_subject: MakeSubject) -> None:
        name = "n" * 300 + ".mov"

        issue = one(seen(make_subject, {"footage[0].file": name}, {name: "was not found"}))

        assert ("n" * 300 in issue.message, "...' of the clip" in issue.message) == (False, True)


class TestWithoutTheFiles:
    def test_clean_durations_are_not_a_clean_answer_when_the_files_were_not_looked_at(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="clip files on disk were not looked at"):
            unseen(make_subject)

    def test_a_duration_fault_stands_whether_or_not_the_files_were_looked_at(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(unseen(make_subject, NOT_PROBED)) == ["footage[0].duration_s"]

    def test_a_look_that_found_nothing_wrong_is_a_clean_answer(
        self, make_subject: MakeSubject
    ) -> None:
        assert seen(make_subject, problems={}) == []


class TestWithoutClips:
    @pytest.mark.parametrize("prepare", [unchanged, looked_at], ids=["unseen", "seen"])
    def test_a_package_that_lists_no_clips_is_unavailable(
        self, make_subject: MakeSubject, prepare: Callable[[Subject], Subject]
    ) -> None:
        with pytest.raises(Unavailable, match="lists no footage clips"):
            inventory_probed(prepare(make_subject()))


class TestWithTheFilesOnDisk:
    def test_only_the_clip_whose_file_is_missing_is_reported(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        subject = make_subject(base="kitchen")
        facts = gather_file_facts(subject.package, put_clips(tmp_path, FIRST))

        issues = inventory_probed(looked_at(subject, facts.problems))

        assert paths(issues) == ["footage[1].file"]
        assert str(tmp_path / "A001_C007.mov") in issues[0].message

    def test_with_every_file_in_place_the_example_is_clean(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        subject = make_subject(base="kitchen")

        facts = gather_file_facts(subject.package, put_clips(tmp_path, FIRST, SECOND))

        assert inventory_probed(looked_at(subject, facts.problems)) == []


class TestInTheCheckRun:
    def test_the_run_cannot_look_at_files_so_the_rule_is_skipped_and_says_why(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(base="kitchen")

        skipped = [each for each in report["skipped"] if each["rule"] == "PKG-008"]
        assert (status, findings_of_the_rule(report)) == (0, [])
        assert [(each["check"], "not looked at" in each["reason"]) for each in skipped] == [
            ("footage.inventory_probed", True)
        ]

    def test_a_clip_without_a_duration_is_a_blocking_error_even_so(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(NOT_PROBED, base="kitchen")

        assert (status, [each["severity"] for each in findings_of_the_rule(report)]) == (
            1,
            ["error"],
        )

    def test_the_finding_quotes_the_field_and_the_condition(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(NOT_PROBED, base="kitchen")

        [finding] = findings_of_the_rule(report)
        assert finding["quote"] == "footage[0].duration_s is 0; a probed clip lasts more than 0 s"

    def test_a_generated_package_is_not_asked_at_all(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package()

        listed = [each["rule"] for each in report["ran"] + report["skipped"]]
        assert "PKG-008" not in listed
