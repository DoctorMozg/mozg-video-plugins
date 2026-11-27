"""PKG-004: the recorded hashes of the script and of the files against the bytes they hash."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from dramakit.findings import FixKind
from dramakit.footage_files import FileFacts, gather_file_facts
from dramakit.package_chain import hash_chain
from dramakit.subject import Subject, Unavailable
from footage_docs import put_clips
from package_docs import (
    MakeDocument,
    MakeSourced,
    MakeSubject,
    dropping,
    one,
    paths,
    sourced_maker,
)

OTHER = "0" * 64
NOW = "1" * 64
SCRIPT_PATH = "script.sha256"
INPUT_PATH = "tail.provenance.input_hashes.script"
NO_INPUT = dropping("tail.provenance.input_hashes", "script")
CLIP, PHOTO = "A001_C003.mov", "after-photo.jpg"
CLIP_PATH = f"tail.provenance.input_hashes.{CLIP}"
PHOTO_PATH = f"tail.provenance.input_hashes.{PHOTO}"


def listing(hashes: Mapping[str, str]) -> dict[str, object]:
    """The edit that has the provenance list these hashes for these names beside the script."""
    return {"tail.provenance.input_hashes": lambda old: {**old, **hashes}}


def looked_at(
    subject: Subject,
    hashes: Mapping[str, str] | None = None,
    unhashed: Mapping[str, str] | None = None,
) -> Subject:
    """The subject of a run that looked at the files and found these hashes and these troubles."""
    return replace(subject, files=FileFacts({}, hashes or {}, unhashed or {}))


@pytest.fixture
def make_sourced(
    make_subject: MakeSubject, make_document: MakeDocument, examples_dir: Path
) -> MakeSourced:
    return sourced_maker(make_subject, make_document, examples_dir)


@pytest.fixture
def script_text(examples_dir: Path) -> str:
    return (examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8")


class TestAScriptThatMatches:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_record_the_hash_of_their_script(
        self, make_sourced: MakeSourced, base: str
    ) -> None:
        assert hash_chain(make_sourced(base=base)) == []

    def test_a_hash_written_in_capitals_is_the_same_hash_and_left_to_the_schema(
        self, make_sourced: MakeSourced
    ) -> None:
        actual = make_sourced().source.script_sha256  # type: ignore[union-attr]

        assert hash_chain(make_sourced({SCRIPT_PATH: actual.upper()})) == []

    @pytest.mark.parametrize(
        "path",
        [
            "tail.provenance.input_hashes.brief",
            "tail.provenance.input_hashes.beats",
            "tail.provenance.input_hashes.shots",
            "tail.provenance.doctrine_hash",
        ],
    )
    def test_a_hash_the_contract_gives_no_recipe_for_is_not_recomputed(
        self, make_sourced: MakeSourced, path: str
    ) -> None:
        assert hash_chain(make_sourced({path: OTHER})) == []

    def test_a_package_that_lists_no_script_input_is_held_to_its_script_section_only(
        self, make_sourced: MakeSourced
    ) -> None:
        assert hash_chain(make_sourced(NO_INPUT)) == []


class TestAScriptThatChanged:
    def test_an_edited_script_makes_both_records_stale(
        self, make_sourced: MakeSourced, script_text: str
    ) -> None:
        subject = make_sourced(script=script_text + "\nA gull lands.\n")

        assert paths(hash_chain(subject)) == [SCRIPT_PATH, INPUT_PATH]

    @pytest.mark.parametrize(
        "edit",
        [
            pytest.param(lambda text: text + "\n", id="a blank line at the end"),
            pytest.param(lambda text: text.replace("\n", "\r\n"), id="windows line ends"),
            pytest.param(lambda text: text.rstrip("\n"), id="no final newline"),
            pytest.param(lambda text: " " + text, id="a space at the start"),
            pytest.param(lambda text: text.replace("harbour", "Harbour", 1), id="one capital"),
        ],
    )
    def test_a_change_of_a_single_byte_counts(
        self, make_sourced: MakeSourced, script_text: str, edit: object
    ) -> None:
        assert hash_chain(make_sourced(script=edit(script_text))) != []  # type: ignore[operator]

    def test_a_wrong_hash_in_the_script_section_alone_is_one_finding_there(
        self, make_sourced: MakeSourced
    ) -> None:
        issue = one(hash_chain(make_sourced({SCRIPT_PATH: OTHER})))

        assert issue.path == SCRIPT_PATH

    def test_a_wrong_hash_in_the_provenance_alone_is_one_finding_there(
        self, make_sourced: MakeSourced
    ) -> None:
        issue = one(hash_chain(make_sourced({INPUT_PATH: OTHER})))

        assert issue.path == INPUT_PATH

    def test_both_records_wrong_in_the_same_way_are_two_findings(
        self, make_sourced: MakeSourced
    ) -> None:
        issues = hash_chain(make_sourced({SCRIPT_PATH: OTHER, INPUT_PATH: OTHER}))

        assert paths(issues) == [SCRIPT_PATH, INPUT_PATH]

    def test_the_message_names_the_record_the_file_and_both_hashes_in_part(
        self, make_sourced: MakeSourced
    ) -> None:
        actual = make_sourced().source.script_sha256  # type: ignore[union-attr]

        issue = one(hash_chain(make_sourced({SCRIPT_PATH: OTHER})))

        assert issue.message == (
            "The script section records the hash 000000000000..., "
            f"but harbour-morning.fountain hashes to {actual[:12]}..."
        )

    def test_the_message_of_the_provenance_says_it_is_the_script_input(
        self, make_sourced: MakeSourced
    ) -> None:
        issue = one(hash_chain(make_sourced({INPUT_PATH: OTHER})))

        assert issue.message.startswith(
            "The provenance lists the hash 000000000000... as its script input, but"
        )

    def test_the_quote_has_both_hashes_whole(self, make_sourced: MakeSourced) -> None:
        actual = make_sourced().source.script_sha256  # type: ignore[union-attr]

        issue = one(hash_chain(make_sourced({SCRIPT_PATH: OTHER})))

        assert issue.quote == (
            f"script.sha256 is {OTHER}; the sha256 of the bytes of harbour-morning.fountain "
            f"is {actual}"
        )

    def test_the_fix_asks_for_a_look_at_what_was_built_from_the_script(
        self, make_sourced: MakeSourced
    ) -> None:
        actual = make_sourced().source.script_sha256  # type: ignore[union-attr]

        issue = one(hash_chain(make_sourced({SCRIPT_PATH: OTHER})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Check that the beats and the shots still fit the script as it is now, "
            f"then record {actual} as its hash.",
        )


class TestTheFilesTheProvenanceLists:
    @pytest.fixture
    def listed(self, make_sourced: MakeSourced) -> Subject:
        """The footage example whose provenance lists a hash for a clip and for a photo."""
        return make_sourced(listing({CLIP: OTHER, PHOTO: NOW}), base="kitchen")

    def test_files_that_hash_as_listed_hold(self, listed: Subject) -> None:
        assert hash_chain(looked_at(listed, {CLIP: OTHER, PHOTO: NOW})) == []

    def test_a_hash_written_in_capitals_is_the_same_hash_and_left_to_the_schema(
        self, make_sourced: MakeSourced
    ) -> None:
        subject = make_sourced(listing({CLIP: OTHER.replace("0", "A")}), base="kitchen")

        assert hash_chain(looked_at(subject, {CLIP: OTHER.replace("0", "a")})) == []

    def test_a_file_that_changed_is_one_finding_at_its_listed_hash(self, listed: Subject) -> None:
        issue = one(hash_chain(looked_at(listed, {CLIP: NOW, PHOTO: NOW})))

        assert issue.path == CLIP_PATH

    def test_the_message_names_the_file_and_both_hashes_in_part(self, listed: Subject) -> None:
        issue = one(hash_chain(looked_at(listed, {CLIP: NOW, PHOTO: NOW})))

        assert issue.message == (
            "The provenance lists the hash 000000000000... for 'A001_C003.mov', "
            "but 'A001_C003.mov' hashes to 111111111111..."
        )

    def test_the_quote_has_both_hashes_whole(self, listed: Subject) -> None:
        issue = one(hash_chain(looked_at(listed, {CLIP: NOW, PHOTO: NOW})))

        assert issue.quote == (
            f"{CLIP_PATH} is {OTHER}; the sha256 of the bytes of 'A001_C003.mov' is {NOW}"
        )

    def test_the_fix_asks_for_a_look_at_what_was_built_from_the_file(self, listed: Subject) -> None:
        issue = one(hash_chain(looked_at(listed, {CLIP: NOW, PHOTO: NOW})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Check that the package still fits 'A001_C003.mov' as it is now, "
            f"then record {NOW} as its hash.",
        )

    def test_every_changed_file_is_a_finding_in_the_order_of_the_provenance(
        self, listed: Subject
    ) -> None:
        issues = hash_chain(looked_at(listed, {CLIP: NOW, PHOTO: OTHER}))

        assert paths(issues) == [CLIP_PATH, PHOTO_PATH]

    def test_a_file_that_cannot_be_hashed_is_a_finding_that_says_why(self, listed: Subject) -> None:
        subject = looked_at(listed, {PHOTO: NOW}, {CLIP: "was not found at '/media/A001_C003.mov'"})

        issue = one(hash_chain(subject))

        assert (issue.path, issue.message, issue.quote) == (
            CLIP_PATH,
            "The provenance lists the hash 000000000000... for 'A001_C003.mov', "
            "but 'A001_C003.mov' was not found at '/media/A001_C003.mov'",
            f"{CLIP_PATH} is {OTHER}; a file with a listed hash has to be there to be hashed",
        )

    def test_a_missing_file_is_to_be_put_back_or_taken_out_of_the_package(
        self, listed: Subject
    ) -> None:
        subject = looked_at(listed, {PHOTO: NOW}, {CLIP: "was not found at '/media/x'"})

        issue = one(hash_chain(subject))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Put 'A001_C003.mov' back where the package names it, "
            "or take it out of the package and seal the package again.",
        )

    def test_a_run_that_did_not_look_at_the_files_leaves_their_hashes_alone(
        self, listed: Subject
    ) -> None:
        assert listed.files is None
        assert hash_chain(listed) == []

    def test_a_name_the_facts_know_nothing_of_is_a_part_of_the_package_and_is_left_alone(
        self, listed: Subject
    ) -> None:
        assert hash_chain(looked_at(listed, {})) == []

    def test_the_script_is_held_to_the_script_file_only(self, make_sourced: MakeSourced) -> None:
        subject = make_sourced(base="kitchen")

        assert hash_chain(looked_at(subject, {"script": NOW})) == []

    def test_a_stale_script_comes_before_a_changed_file(self, make_sourced: MakeSourced) -> None:
        subject = make_sourced({SCRIPT_PATH: OTHER, **listing({CLIP: OTHER})}, base="kitchen")

        issues = hash_chain(looked_at(subject, {CLIP: NOW}))

        assert paths(issues) == [SCRIPT_PATH, CLIP_PATH]


class TestTheFilesOnDisk:
    def test_a_file_that_is_what_it_was_when_hashed_holds_and_a_changed_one_is_found(
        self, make_sourced: MakeSourced, tmp_path: Path
    ) -> None:
        put_clips(tmp_path, CLIP)
        recorded = hashlib.sha256(b"clip").hexdigest()
        subject = make_sourced(listing({CLIP: recorded}), base="kitchen")
        package = subject.package

        before = hash_chain(replace(subject, files=gather_file_facts(package, tmp_path)))
        (tmp_path / CLIP).write_bytes(b"clip, edited")
        after = hash_chain(replace(subject, files=gather_file_facts(package, tmp_path)))

        assert (before, paths(after)) == ([], [CLIP_PATH])

    def test_a_file_taken_away_is_found_with_the_place_the_look_went_to(
        self, make_sourced: MakeSourced, tmp_path: Path
    ) -> None:
        subject = make_sourced(listing({CLIP: OTHER}), base="kitchen")

        issue = one(
            hash_chain(replace(subject, files=gather_file_facts(subject.package, tmp_path)))
        )

        assert issue.message.endswith(f"but 'A001_C003.mov' was not found at '{tmp_path / CLIP}'")


class TestWithoutTheSource:
    def test_a_run_that_did_not_read_the_script_cannot_compare_its_hash(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="did not hand the checks the package file"):
            hash_chain(make_subject())
