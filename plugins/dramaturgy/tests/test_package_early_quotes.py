"""PKG-018: until the script exists, the text a reviewer's finding quotes is text of the package."""

from __future__ import annotations

import pytest
from artifact_docs import make_artifact as make_artifact  # the fixture
from document_edits import Json
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_early_quotes import EARLY_STAND_IN, early_quotes
from dramakit.subject import Unavailable
from package_docs import MakeSubject, judging, one, paths
from quote_docs import NO_REVIEWER_FINDING, REVIEWED, EarlySubject, Judged, recording
from quote_docs import early as early  # the fixture
from quote_docs import judged as judged  # the fixture
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

LOST = "a fisherman mends his net on the quay"
LOST_QUOTE = f'brief.idea reads "{LOST}", and the beats ask for 25 seconds of action'
HELD = '"a fisherman coils his rope"'
BEFORE_THE_SCRIPT = ["brief", "story", "bible"]
LOST_MESSAGE = (
    f"The finding of PKG-009 quotes '{LOST}', which is no text of the package, "
    "and the script is not written yet."
)


def of_rule(report: Json, rule: str) -> list[tuple[str, str, str]]:
    return [
        (each["rule"], each["path"], each["severity"])
        for each in report["findings"]
        if each["rule"] == rule
    ]


class TestAQuoteThePackageHolds:
    @pytest.mark.parametrize("stage", BEFORE_THE_SCRIPT)
    def test_a_sound_finding_passes_before_the_script(
        self, early: EarlySubject, stage: str
    ) -> None:
        assert early_quotes(early(stage)) == []

    def test_text_of_a_part_that_a_stage_has_written_is_text_of_the_package(
        self, early: EarlySubject
    ) -> None:
        quote = 'script.beats[0].state_change is "an empty misty harbour becomes a working morning"'

        subject = early("story", quote=quote, path="script.beats[0].state_change")

        assert early_quotes(subject) == []

    def test_text_of_a_beat_is_found_under_the_id_of_the_beat_too(
        self, early: EarlySubject
    ) -> None:
        quote = (
            'script.beats[b1].state_change is "an empty misty harbour becomes a working morning"'
        )

        subject = early("story", quote=quote, path="script.beats[b1].state_change")

        assert early_quotes(subject) == []

    def test_a_quote_lost_from_the_package_is_found_under_an_id_too(
        self, early: EarlySubject
    ) -> None:
        subject = early("story", quote=LOST_QUOTE, path="script.beats[b1].state_change")

        assert [issue.message for issue in early_quotes(subject)] == [LOST_MESSAGE]

    def test_the_text_is_found_however_the_reviewer_cut_and_cased_it(
        self, early: EarlySubject
    ) -> None:
        quote = 'brief.idea reads "A FISHERMAN coils his   rope ... steps into his Blue boat"'

        assert early_quotes(early("story", quote=quote)) == []

    def test_a_finding_of_a_rule_no_reviewer_decides_is_not_held_to_it(
        self, early: EarlySubject
    ) -> None:
        sound_then_lost = early("story", {"rule": "PKG-003", "quote": LOST_QUOTE})

        assert early_quotes(sound_then_lost) == []


class TestAQuoteThePackageLacks:
    @pytest.mark.parametrize("stage", BEFORE_THE_SCRIPT)
    def test_it_is_a_finding_at_the_quote_of_its_entry_in_the_tail(
        self, early: EarlySubject, stage: str
    ) -> None:
        issue = one(early_quotes(early(stage, quote=LOST_QUOTE)))

        assert (issue.path, issue.message) == ("tail.findings[1].quote", LOST_MESSAGE)

    def test_the_finding_says_what_the_quote_is_held_to(self, early: EarlySubject) -> None:
        issue = one(early_quotes(early("story", quote=LOST_QUOTE)))

        assert issue.quote == (
            f"tail.findings[1].quote quotes '{LOST}', which the package does not hold; "
            f"{EARLY_STAND_IN}"
        )

    def test_the_stand_in_is_said_in_words(self) -> None:
        assert "no script exists yet" in EARLY_STAND_IN

    def test_the_fix_is_for_the_reviewer_to_make(self, early: EarlySubject) -> None:
        issue = one(early_quotes(early("story", quote=LOST_QUOTE)))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Quote the text as the package has it, "
            "or judge the rule again if the text has changed since.",
        )

    def test_text_that_only_the_script_could_hold_is_lost_while_none_exists(
        self, early: EarlySubject
    ) -> None:
        quote = 'script.beats[0].anchor reads "nothing else moves"'

        issue = one(early_quotes(early("story", path="script.beats[0].anchor", quote=quote)))

        assert "quotes 'nothing else moves'" in issue.message

    def test_a_line_of_a_script_that_is_not_written_yet_is_lost(self, early: EarlySubject) -> None:
        quote = 'line 8 reads "coils a wet rope on the pier, slowly"'

        subject = early("story", path="harbour-morning.fountain:8", quote=quote)

        assert paths(early_quotes(subject)) == ["tail.findings[1].quote"]

    def test_the_first_text_the_package_lacks_is_named(self, early: EarlySubject) -> None:
        quote = f'{HELD}, "{LOST}" and "the gulls are gone"'

        issue = one(early_quotes(early("story", quote=quote)))

        assert f"quotes '{LOST}'," in issue.message

    def test_every_lost_quote_is_a_finding_by_its_place_in_the_tail(
        self, early: EarlySubject
    ) -> None:
        sound = {"quote": f"brief.idea reads {HELD}"}
        lost = {"rule": "PKG-010", "quote": LOST_QUOTE}

        subject = early("story", lost, sound, lost)

        assert paths(early_quotes(subject)) == ["tail.findings[2].quote", "tail.findings[4].quote"]

    def test_a_quote_in_another_script_is_named_as_written(self, early: EarlySubject) -> None:
        quote = 'brief.idea reads "рыбак чинит сеть"'

        issue = one(early_quotes(early("story", quote=quote)))

        assert "quotes 'рыбак чинит сеть'," in issue.message


class TestWhatIsLeftToTheQuoteCheck:
    @pytest.mark.parametrize(
        "changes",
        [
            pytest.param({"quote": None}, id="no quote"),
            pytest.param({"quote": ""}, id="an empty quote"),
            pytest.param({"path": None}, id="no path"),
            pytest.param({"quote": "no text in double quotes at all"}, id="no excerpt"),
            pytest.param({"quote": 'brief.idea reads "ab"'}, id="a piece too short to prove"),
            pytest.param(
                {"path": "script.beats[0].anchor"}, id="text that lies under another path"
            ),
        ],
    )
    def test_a_fault_of_the_shape_of_the_finding_is_not_a_lost_quote(
        self, early: EarlySubject, changes: Json
    ) -> None:
        assert early_quotes(early("story", **changes)) == []


class TestWhenThereIsNothingToHold:
    def test_the_examples_of_the_contract_hold_no_reviewer_finding(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            early_quotes(judging(make_subject(), *REVIEWED))

    def test_findings_of_rules_no_reviewer_decides_leave_nothing_to_hold(
        self, early: EarlySubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            early_quotes(early("story", rule="PKG-003", quote=LOST_QUOTE))

    def test_a_run_that_did_not_say_which_rules_a_reviewer_decides_cannot_tell(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="did not say which rules a reviewer decides"):
            early_quotes(make_subject(recording(quote=LOST_QUOTE)))

    def test_a_run_that_did_not_hand_the_artifact_cannot_look_the_text_up(
        self, make_subject: MakeSubject
    ) -> None:
        subject = judging(make_subject(recording(quote=LOST_QUOTE)), *REVIEWED)

        with pytest.raises(Unavailable, match="did not hand the checks what a reviewer reads"):
            early_quotes(subject)

    def test_a_run_with_no_reviewer_finding_needs_no_artifact(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_REVIEWER_FINDING):
            early_quotes(judging(make_subject(), *REVIEWED))

    def test_a_run_that_has_read_the_script_leaves_every_quote_to_the_check_that_reads_both(
        self, judged: Judged
    ) -> None:
        with pytest.raises(Unavailable, match="the script is read, so each quote is held to it"):
            early_quotes(judged(recording(quote=LOST_QUOTE)))

    def test_a_package_that_names_a_script_file_the_run_does_not_read_cannot_tell(
        self, early: EarlySubject
    ) -> None:
        subject = early("story", quote='line 8 reads "coils a wet rope"', whole=True)

        with pytest.raises(Unavailable, match="names a script file that this run does not read"):
            early_quotes(subject)


class TestAtTheStagesOfTheCommand:
    @pytest.mark.parametrize("stage", ["story", "bible"])
    def test_a_lost_quote_blocks_the_stage_before_the_script_and_pkg_011_waits(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        package = write_cut(stage, edits=recording(quote=LOST_QUOTE))

        status, report, _ = check_at(package, "--stage", stage)

        skipped = {entry["rule"]: entry["reason"] for entry in report["skipped"]}
        assert (
            status,
            of_rule(report, "PKG-018"),
            of_rule(report, "PKG-011"),
            "the Fountain script is not read yet" in skipped["PKG-011"],
        ) == (EXIT_FAILED, [("PKG-018", "tail.findings[1].quote", "error")], [], True)

    @pytest.mark.parametrize("stage", ["script", "shots", "package"])
    def test_from_the_script_stage_on_the_same_quote_is_told_by_pkg_011_alone(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        package = write_cut(stage, edits=recording(quote=LOST_QUOTE))

        status, report, _ = check_at(package, "--stage", stage)

        skipped = {entry["rule"]: entry["reason"] for entry in report["skipped"]}
        assert (status, of_rule(report, "PKG-018"), of_rule(report, "PKG-011")) == (
            EXIT_FAILED,
            [],
            [("PKG-011", "tail.findings[1].quote", "error")],
        )
        assert skipped["PKG-018"].startswith("the script is read, so each quote is held")

    def test_a_sound_quote_passes_the_stage_and_the_rule_ran(self, write_cut: WriteCut) -> None:
        package = write_cut("story", edits=recording())

        status, report, _ = check_at(package, "--stage", "story")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (status, "PKG-018" in ran) == (EXIT_OK, True)

    def test_a_complete_package_checked_at_an_early_stage_is_not_told_its_script_lines_are_lost(
        self, write_cut: WriteCut
    ) -> None:
        quote = 'harbour-morning.fountain:3 reads "Mist lies on flat water"'
        package = write_cut(None, edits=recording(path="harbour-morning.fountain:3", quote=quote))

        status, report, _ = check_at(package, "--stage", "story")

        skipped = {entry["rule"]: entry["reason"] for entry in report["skipped"]}
        assert (status, of_rule(report, "PKG-018")) == (EXIT_OK, [])
        assert "names a script file" in skipped["PKG-018"]

    def test_the_rule_is_due_at_the_story_stage_and_still_to_come_at_the_brief(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("story"), "--stage", "story")
        _, earlier, _ = check_at(write_cut("brief"), "--stage", "brief")

        due = {entry["rule"] for entry in (*at["ran"], *at["skipped"])}
        assert ("PKG-018" in due, "PKG-018" in earlier["later"]) == (True, True)
