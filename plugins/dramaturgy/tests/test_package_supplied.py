"""SCR-035: the script of the package keeps the words of the script that the user supplied."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.findings import FixKind, Issue
from dramakit.package_source import SuppliedScript, UnreadScript
from dramakit.package_supplied import supplied_script
from dramakit.rules import Override, RuleRegistry, Tier
from dramakit.subject import Unavailable
from fixtures_package import WritePackage
from issue_docs import one, paths, skipped
from package_docs import Json, MakeDocument, MakeSourced, MakeSubject, sourced_maker

Judge = Callable[..., list[Issue]]

FILE = "source_script.txt"
SMALL = "EXT. PIER - DAWN\n\nA fisherman coils the rope.\n\nHe steps into the boat.\n"
WRONG_HASH = "0" * 64
NO_SOURCE_SCRIPT = "the brief records no supplied script, so none is kept as it came"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read(text: str) -> SuppliedScript:
    return SuppliedScript(FILE, digest(text), text)


@pytest.fixture
def make_sourced(
    make_subject: MakeSubject, make_document: MakeDocument, examples_dir: Path
) -> MakeSourced:
    return sourced_maker(make_subject, make_document, examples_dir)


@pytest.fixture
def script_text(examples_dir: Path) -> str:
    return (examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8")


@pytest.fixture
def judge(make_sourced: MakeSourced) -> Judge:
    """Runs the check on a package whose script is `script` and whose supplied script is `source`
    (the same text unless said otherwise), recorded with its own hash unless `recorded` says.
    """

    def run(
        source: str,
        script: str | None = None,
        *,
        recorded: str | None = None,
        supplied: SuppliedScript | UnreadScript | None = None,
    ) -> list[Issue]:
        kept = source if script is None else script
        read_back = read(source) if supplied is None else supplied
        hashed = recorded if recorded is not None else digest(source)
        record = {"brief.source_script": {"file": FILE, "sha256": hashed}}
        subject = make_sourced(record, script=kept)
        assert subject.source is not None
        return supplied_script(replace(subject, source=replace(subject.source, supplied=read_back)))

    return run


class TestAScriptKeptAsItCame:
    def test_the_script_that_is_the_supplied_one_passes(
        self, judge: Judge, script_text: str
    ) -> None:
        assert judge(script_text) == []

    @pytest.mark.parametrize(
        "change",
        [
            pytest.param(lambda text: text.upper(), id="upper case"),
            pytest.param(lambda text: text.replace("The harbour", "the HARBOUR"), id="mixed case"),
            pytest.param(lambda text: "Title: Harbour\n\n" + text, id="a title page"),
            pytest.param(lambda text: "# Act one\n\n= the pier\n\n" + text, id="a section"),
            pytest.param(lambda text: text.replace("flat water", "*flat* water"), id="italics"),
            pytest.param(
                lambda text: text.replace("flat water", "flat [[soft]] water"), id="a note"
            ),
            pytest.param(
                lambda text: text.replace("wet rope", "wet /* old */ rope"), id="a boneyard"
            ),
            pytest.param(lambda text: text.replace("pier, slowly", "pier slowly"), id="a comma"),
            pytest.param(
                lambda text: text.replace("HARBOUR WATER - DAWN", ".HARBOUR WATER - DAWN #2#"),
                id="a forced heading",
            ),
            pytest.param(lambda text: text.replace("\n", "\r\n"), id="windows line ends"),
        ],
    )
    def test_markup_case_and_punctuation_do_not_change_the_words(
        self, judge: Judge, script_text: str, change: Callable[[str], str]
    ) -> None:
        assert judge(script_text, change(script_text)) == []

    def test_the_markup_may_be_in_the_supplied_script_instead(
        self, judge: Judge, script_text: str
    ) -> None:
        marked = script_text.replace("flat water", "*flat* water [[check]]")

        assert judge(marked, script_text) == []

    def test_a_supplied_script_in_plain_text_gives_the_words_of_the_fountain_one(
        self, judge: Judge
    ) -> None:
        plain = "A fisherman coils the rope.\nHe steps into the boat.\n"
        fountain = "A fisherman coils the rope.\n\nHe steps into the boat.\n"

        assert judge(plain, fountain) == []

    def test_a_script_in_any_alphabet_is_kept_by_the_same_rule(self, judge: Judge) -> None:
        source = "Лодка качается на воде.\n"

        assert (judge(source), paths(judge(source, "Лодка качается на земле.\n"))) == (
            [],
            ["harbour-morning.fountain:1"],
        )


class TestAChangedScript:
    def test_a_changed_word_is_found_at_the_line_of_the_script_where_it_stands(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, SMALL.replace("the rope", "his rope")))

        assert (issue.path, issue.fix_kind) == ("harbour-morning.fountain:3", FixKind.CREATIVE)

    def test_the_finding_names_the_word_number_both_words_and_both_places(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, SMALL.replace("the rope", "his rope")))

        assert (issue.message, issue.quote) == (
            "The script departs from the supplied script at word 7: it has 'his' where the "
            "supplied script has 'the'.",
            "harbour-morning.fountain:3 reads 'A fisherman coils his rope He' where "
            "source_script.txt:3 reads 'A fisherman coils the rope He'",
        )

    def test_the_fix_asks_to_restore_the_words_or_to_record_the_new_script(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, SMALL.replace("the rope", "his rope")))

        assert issue.suggested_fix == (
            "Restore the words of the supplied script at this place; if the user changed their "
            "script, record the new file and its hash in brief.source_script first."
        )

    def test_only_the_first_place_where_the_words_part_is_reported(self, judge: Judge) -> None:
        changed = SMALL.replace("coils", "winds").replace("steps", "jumps")

        assert paths(judge(SMALL, changed)) == ["harbour-morning.fountain:3"]

    def test_an_added_word_is_found_where_it_was_added(self, judge: Judge) -> None:
        issue = one(judge(SMALL, SMALL.replace("coils the", "slowly coils the")))

        assert issue.message.startswith("The script departs from the supplied script at word 6: ")
        assert "it has 'slowly' where the supplied script has 'coils'" in issue.message

    def test_a_dropped_word_is_found_where_it_was_dropped(self, judge: Judge) -> None:
        issue = one(judge(SMALL, SMALL.replace("coils the", "the")))

        assert "it has 'the' where the supplied script has 'coils'" in issue.message

    def test_a_changed_first_word_has_nothing_before_it_to_show(self, judge: Judge) -> None:
        issue = one(judge(SMALL, SMALL.replace("EXT.", "INT.")))

        assert issue.quote == (
            "harbour-morning.fountain:1 reads 'INT PIER DAWN' where source_script.txt:1 reads "
            "'EXT PIER DAWN'"
        )

    def test_a_changed_number_is_a_changed_word(self, judge: Judge) -> None:
        issue = one(judge("He counts 10 boats.\n", "He counts ten boats.\n"))

        assert "it has 'ten' where the supplied script has '10'" in issue.message

    def test_a_word_typed_with_an_apart_accent_is_the_same_word(self, judge: Judge) -> None:
        assert judge("A caf\u00e9 opens.\n", "A cafe\u0301 opens.\n") == []

    def test_a_curly_apostrophe_is_the_same_apostrophe(self, judge: Judge) -> None:
        assert judge("He doesn't wait.\n", "He doesn\u2019t wait.\n") == []


class TestHeadingOpenersAndCueExtensions:
    """What is form and what is a word: the INT or EXT of a heading, and the extension of a cue."""

    PLAIN = SMALL.replace("EXT. PIER - DAWN", "PIER - DAWN")

    def test_an_opener_added_to_a_heading_the_user_wrote_plain_is_markup(
        self, judge: Judge
    ) -> None:
        assert judge(self.PLAIN, SMALL) == []

    def test_a_heading_forced_with_a_period_keeps_the_plain_words_as_before(
        self, judge: Judge
    ) -> None:
        assert judge(self.PLAIN, SMALL.replace("EXT. PIER", ".PIER")) == []

    def test_an_opener_the_user_wrote_and_the_script_dropped_is_a_dropped_word(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, self.PLAIN))

        assert "it has 'PIER' where the supplied script has 'EXT'" in issue.message

    def test_an_added_opener_does_not_hide_a_changed_word_after_it(self, judge: Judge) -> None:
        issue = one(judge(self.PLAIN, SMALL.replace("coils the", "coils a")))

        assert issue.message.startswith("The script departs from the supplied script at word 6: ")
        assert "it has 'a' where the supplied script has 'the'" in issue.message

    def test_the_extension_of_a_cue_the_user_wrote_is_not_a_word(self, judge: Judge) -> None:
        source = "MARA (V.O.)\nHe never says goodbye.\n"

        assert judge(source, "MARA\nHe never says goodbye.\n") == []

    def test_an_extension_added_to_a_cue_is_not_a_word_either(self, judge: Judge) -> None:
        source = "MARA\nHe never says goodbye.\n"

        assert judge(source, "MARA (O.S.)\nHe never says goodbye.\n") == []

    def test_the_same_extension_on_a_line_that_is_no_cue_is_made_of_words(
        self, judge: Judge
    ) -> None:
        # A blank line after the name makes it action, where V and O are words of the user.
        source = "MARA (V.O.)\n\nHe never says goodbye.\n"
        issue = one(judge(source, "MARA\nHe never says goodbye.\n"))

        assert "it has 'He' where the supplied script has 'V'" in issue.message


class TestAScriptThatStopsOrGoesOn:
    def test_a_script_that_ends_early_is_flagged_at_its_last_printed_line(
        self, judge: Judge
    ) -> None:
        cut = SMALL.replace("\nHe steps into the boat.\n", "")

        issue = one(judge(SMALL, cut))

        assert (issue.path, issue.message, issue.quote) == (
            "harbour-morning.fountain:3",
            "The script ends after word 8, and the supplied script goes on with 'He steps into'.",
            "harbour-morning.fountain:3 is where the script stops, and source_script.txt:5 has "
            "'He steps into' after it",
        )

    def test_a_script_that_prints_no_word_is_told_what_the_supplied_one_begins_with(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, "# Only a section\n"))

        assert (issue.path, issue.message) == (
            "harbour-morning.fountain",
            "The script prints no words, and the supplied script begins with 'EXT PIER DAWN'.",
        )

    def test_a_script_that_goes_on_is_flagged_at_the_first_word_that_is_not_the_users(
        self, judge: Judge
    ) -> None:
        longer = SMALL + "\nThe mist closes behind it.\n"

        issue = one(judge(SMALL, longer))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "harbour-morning.fountain:7",
            "The script goes on with 'The mist closes' after the supplied script ends at word 13.",
            "harbour-morning.fountain:7 has 'The mist closes' after word 13, the last word of "
            "source_script.txt",
            "Take out the words that the user did not write; if the user added them, record the "
            "new file and its hash in brief.source_script first.",
        )

    def test_two_scripts_with_no_words_keep_each_other(self, judge: Judge) -> None:
        assert judge("# One\n", "= Two\n") == []


class TestTheFileTheBriefRecords:
    def test_a_file_that_is_not_the_one_recorded_is_flagged_at_the_hash(self, judge: Judge) -> None:
        issue = one(judge(SMALL, recorded=WRONG_HASH))

        assert (issue.path, issue.fix_kind) == ("brief.source_script.sha256", FixKind.CREATIVE)

    def test_the_finding_gives_both_hashes_and_asks_for_a_look_at_the_script_first(
        self, judge: Judge
    ) -> None:
        issue = one(judge(SMALL, recorded=WRONG_HASH))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The brief records the hash 000000000000... for the supplied script, but "
            f"'source_script.txt' hashes to {digest(SMALL)[:12]}...",
            f"brief.source_script.sha256 is {WRONG_HASH}; the sha256 of the bytes of {FILE} is "
            f"{digest(SMALL)}",
            "Check the script against the words of the file as it is now, "
            f"then record {digest(SMALL)} as its hash.",
        )

    def test_a_hash_written_in_upper_case_is_the_same_hash_and_left_to_the_schema(
        self, judge: Judge
    ) -> None:
        assert judge(SMALL, recorded=digest(SMALL).upper()) == []

    def test_a_changed_file_and_a_changed_script_are_both_reported_hash_first(
        self, judge: Judge
    ) -> None:
        issues = judge(SMALL, SMALL.replace("the rope", "his rope"), recorded=WRONG_HASH)

        assert paths(issues) == ["brief.source_script.sha256", "harbour-morning.fountain:3"]

    def test_a_file_that_could_not_be_read_is_flagged_at_the_file_with_the_reason(
        self, judge: Judge
    ) -> None:
        unread = UnreadScript(FILE, "supplied script file not found: /x/source_script.txt")

        issue = one(judge(SMALL, supplied=unread))

        assert (issue.path, issue.message, issue.quote) == (
            "brief.source_script.file",
            "The supplied script 'source_script.txt' cannot be read: "
            "supplied script file not found: /x/source_script.txt",
            "brief.source_script.file is 'source_script.txt', and the command could not read it",
        )

    def test_a_file_that_could_not_be_read_gives_no_word_comparison(self, judge: Judge) -> None:
        unread = UnreadScript(FILE, "not found")

        assert paths(judge(SMALL, SMALL.upper().replace("ROPE", "LINE"), supplied=unread)) == [
            "brief.source_script.file"
        ]


class TestWhatTheCheckNeeds:
    def test_a_brief_that_records_no_supplied_script_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: supplied_script(make_subject())) == NO_SOURCE_SCRIPT

    def test_a_run_that_handed_over_no_source_cannot_check_a_recorded_script(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"brief.source_script": {"file": FILE, "sha256": WRONG_HASH}})

        with pytest.raises(Unavailable, match="did not hand the checks the package file"):
            supplied_script(subject)

    def test_a_run_that_read_no_supplied_file_cannot_check_a_recorded_script(
        self, make_sourced: MakeSourced
    ) -> None:
        subject = make_sourced({"brief.source_script": {"file": FILE, "sha256": WRONG_HASH}})

        with pytest.raises(Unavailable, match="did not read the supplied script file"):
            supplied_script(subject)

    def test_a_run_that_stops_before_the_script_has_no_script_to_hold_to_the_words(
        self, make_sourced: MakeSourced
    ) -> None:
        subject = make_sourced({"brief.source_script": {"file": FILE, "sha256": digest(SMALL)}})
        assert subject.source is not None
        staged = replace(
            subject, fountain=None, source=replace(subject.source, supplied=read(SMALL))
        )

        with pytest.raises(Unavailable, match="Fountain script is not read yet"):
            supplied_script(staged)


class TestWhereTheRuleApplies:
    def test_it_is_a_structural_invariant_of_drama_script_for_every_family(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [rule] = [each for each in shipped_registry.rules if each.id == "SCR-035"]

        assert (rule.tier, rule.override, rule.skill, rule.applies_to) == (
            Tier.STRUCTURAL,
            Override.NEVER,
            "drama-script",
            (),
        )


class TestThroughTheCommand:
    @staticmethod
    def run_check(
        write_package: WritePackage,
        source: str | None,
        *,
        script: str | None = None,
        recorded: str | None = None,
        argv: tuple[str, ...] = ("--group", "package"),
        file: str = FILE,
    ) -> tuple[int, Json]:
        """Writes the package with a supplied script recorded and the file beside it (none when
        `source` is None), runs `dramakit check --json` and gives the status and the report.
        """
        hashed = recorded if recorded is not None else digest(source or "")
        record = {"brief.source_script": {"file": file, "sha256": hashed}}
        path = write_package(record, script=script)
        if source is not None:
            (path.parent / FILE).write_text(source, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        status = main(["check", str(path), "--json", *argv], out, err)
        return status, json.loads(out.getvalue()) if out.getvalue() else {}

    @staticmethod
    def ours(report: Json) -> list[Json]:
        return [finding for finding in report["findings"] if finding["rule"] == "SCR-035"]

    def test_a_script_that_is_the_supplied_one_passes_and_the_rule_ran(
        self, write_package: WritePackage, script_text: str
    ) -> None:
        status, report = self.run_check(write_package, script_text, script=script_text)

        assert (
            status,
            self.ours(report),
            "SCR-035" in {each["rule"] for each in report["ran"]},
        ) == (
            0,
            [],
            True,
        )

    def test_a_changed_word_is_a_blocking_finding_at_the_line_of_the_script(
        self, write_package: WritePackage, script_text: str
    ) -> None:
        changed = script_text.replace("wet rope", "dry rope")

        status, report = self.run_check(write_package, script_text, script=changed)

        [finding] = self.ours(report)
        assert (status, finding["severity"], finding["tier"], finding["path"]) == (
            1,
            "error",
            "structural_invariant",
            "harbour-morning.fountain:8",
        )

    def test_a_file_that_is_missing_is_a_finding_not_a_failed_command(
        self, write_package: WritePackage
    ) -> None:
        status, report = self.run_check(write_package, None)

        [finding] = self.ours(report)
        assert (status, finding["path"], "not found" in finding["message"]) == (
            1,
            "brief.source_script.file",
            True,
        )

    @pytest.mark.parametrize("named", ["/etc/passwd", "../source_script.txt"])
    def test_a_file_outside_the_folder_is_a_finding_and_is_not_opened(
        self, write_package: WritePackage, named: str
    ) -> None:
        _, report = self.run_check(write_package, None, file=named)

        [finding] = self.ours(report)
        assert "which is not a path below the folder" in finding["message"]

    def test_a_recorded_hash_that_is_not_the_files_is_a_finding_at_the_hash(
        self, write_package: WritePackage, script_text: str
    ) -> None:
        _, report = self.run_check(
            write_package, script_text, script=script_text, recorded=WRONG_HASH
        )

        assert [finding["path"] for finding in self.ours(report)] == ["brief.source_script.sha256"]

    def test_before_the_script_stage_the_file_is_not_looked_for(
        self, write_package: WritePackage
    ) -> None:
        status, report = self.run_check(write_package, None, argv=("--stage", "story"))

        assert (status, self.ours(report), "SCR-035" in report["later"]) == (0, [], True)

    def test_the_script_stage_looks_for_it(self, write_package: WritePackage) -> None:
        _, report = self.run_check(write_package, None, argv=("--stage", "script"))

        assert [finding["path"] for finding in self.ours(report)] == ["brief.source_script.file"]
