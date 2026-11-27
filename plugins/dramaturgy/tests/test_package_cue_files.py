"""PKG-017: only a cue from the user or the library names a file, and the file is there."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest
from cue_docs import Edits, Json, only
from cue_docs import cue_doc as cue
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.footage_files import FileFacts
from dramakit.package_cue_files import cue_files
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import MakeSubject
from stage_docs import MakeDocument, cut, subject_at

NO_FILE = "no audio cue names a file"
NOT_LOOKED_AT = "the cue files on disk were not looked at in this run"
MISSING = "was not found at '/work/bed.wav'"


def cues(*records: Json) -> Edits:
    """The edit that gives the example exactly these cues."""
    return only("audio_cues", *records)


def bed(source: str | None = "user", file: str | None = "bed.wav") -> Json:
    return cue("bed", "music", within={"start_s": 0, "end_s": 16}, source=source, file=file)


def looked_at(subject: Subject, cues_by_name: Mapping[str, str] | None = None) -> Subject:
    """The subject after the file system was asked: these cue files have these problems."""
    return replace(subject, files=FileFacts({}, cues=cues_by_name or {}))


class TestWhatTheCheckNeeds:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_a_package_whose_cues_name_no_file_is_skipped(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert skipped(lambda: cue_files(make_subject(base=base))) == NO_FILE

    def test_a_package_with_no_cue_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: cue_files(make_subject(cues()))) == NO_FILE

    def test_a_run_that_did_not_look_at_the_files_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: cue_files(make_subject(cues(bed())))) == NOT_LOOKED_AT

    def test_before_the_cues_are_written_the_check_says_so(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = subject_at(cut(make_document(), "shots"), "shots", shipped_catalog)

        assert "audio_cues is not written yet" in skipped(lambda: cue_files(subject))


class TestAFileThatIsThere:
    @pytest.mark.parametrize("source", ["user", "library"])
    def test_a_cue_from_outside_with_its_file_holds(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        subject = looked_at(make_subject(cues(bed(source))))

        assert cue_files(subject) == []

    def test_a_problem_of_a_file_no_cue_names_is_no_concern_of_the_cues(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject(cues(bed())), {"other.wav": MISSING})

        assert cue_files(subject) == []


class TestAFileThatCannotBeUsed:
    def test_a_missing_file_is_flagged_at_the_file_of_the_cue(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject(cues(bed())), {"bed.wav": MISSING})

        issue = one(cue_files(subject))

        assert (issue.path, issue.fix_kind) == ("audio_cues[0].file", FixKind.CREATIVE)

    def test_the_finding_names_the_file_the_cue_and_why(self, make_subject: MakeSubject) -> None:
        subject = looked_at(make_subject(cues(bed("library"))), {"bed.wav": MISSING})

        issue = one(cue_files(subject))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The file 'bed.wav' of the cue bed was not found at '/work/bed.wav'.",
            "audio_cues[0].file is 'bed.wav'; the file of a cue from the user or the library "
            "must exist as a file",
            "Point the cue at its file, put the file back, or take the file out of the cue.",
        )

    def test_each_cue_is_flagged_where_it_stands(self, make_subject: MakeSubject) -> None:
        records = cues(
            cue("a", "sfx", shot="s01", source="library", file="a.wav"),
            cue("b", "sfx", shot="s02", source="library", file="b.wav"),
            cue("c", "sfx", shot="s03", source="user", file="c.wav"),
        )
        subject = looked_at(make_subject(records), {"a.wav": MISSING, "c.wav": MISSING})

        assert paths(cue_files(subject)) == ["audio_cues[0].file", "audio_cues[2].file"]

    def test_two_cues_that_name_one_missing_file_are_flagged_each(
        self, make_subject: MakeSubject
    ) -> None:
        records = cues(
            cue("a", "sfx", shot="s01", source="library", file="x.wav"),
            cue("b", "sfx", shot="s02", source="library", file="x.wav"),
        )
        subject = looked_at(make_subject(records), {"x.wav": MISSING})

        assert paths(cue_files(subject)) == ["audio_cues[0].file", "audio_cues[1].file"]


class TestAFileThatItsSourceCannotHave:
    @pytest.mark.parametrize(
        ("source", "said"),
        [("generate", "generate"), (None, "not given")],
    )
    def test_a_generated_cue_or_one_with_no_source_has_no_file_to_name(
        self, make_subject: MakeSubject, source: str | None, said: str
    ) -> None:
        issue = one(cue_files(looked_at(make_subject(cues(bed(source))))))

        assert (issue.path, issue.fix_kind) == ("audio_cues[0].file", FixKind.CREATIVE)
        assert f"but its source is {said}, and only" in issue.message

    def test_the_finding_names_the_cue_the_source_and_the_way_out(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(cue_files(looked_at(make_subject(cues(bed("generate"))))))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The cue bed names a file, but its source is generate, and only a cue from the "
            "user or the library has one.",
            "audio_cues[0].file is 'bed.wav'; audio_cues[0].source is generate",
            "Set the source of the cue to user or library, or take the file out of the cue.",
        )

    def test_it_is_told_without_looking_at_the_files(self, make_subject: MakeSubject) -> None:
        assert paths(cue_files(make_subject(cues(bed("generate"))))) == ["audio_cues[0].file"]

    def test_a_silence_cue_has_no_sound_to_hold_a_file(self, make_subject: MakeSubject) -> None:
        silence = cue("hush", "silence", shot="s01", source=None, file="hush.wav", intent=None)

        assert paths(cue_files(make_subject(cues(silence)))) == ["audio_cues[0].file"]

    def test_a_cue_of_the_wrong_source_is_not_also_asked_for_its_file_on_disk(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject(cues(bed("generate"))), {"bed.wav": MISSING})

        assert len(cue_files(subject)) == 1

    def test_the_faults_in_the_cues_come_in_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        records = cues(
            cue("a", "sfx", shot="s01", source="generate", file="a.wav"),
            cue("b", "sfx", shot="s02", source="library", file="b.wav"),
            cue("c", "sfx", shot="s03", source="user", file="c.wav"),
        )
        subject = looked_at(make_subject(records), {"b.wav": MISSING})

        assert paths(cue_files(subject)) == ["audio_cues[0].file", "audio_cues[1].file"]
