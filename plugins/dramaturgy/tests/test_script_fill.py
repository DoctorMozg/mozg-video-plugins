"""The `script fill` command: the script fields of a package from its Fountain file."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE, CommandLine
from dramakit.script_cli import script_command
from seal_docs import Answer, MakeSources, Run, WriteWhole, sha256_of, stored
from seal_docs import write_whole as write_whole  # the fixture
from stage_docs import MakeDocument, run_command, without

HARBOUR_SCRIPT_WORDS = 81
STALE: Json = {"script.sha256": "0" * 64, "script.words": 3}
LATE_WORDS = "\nA late addition here.\n"


@pytest.fixture
def run_fill(make_sources: MakeSources) -> Run:
    """Runs `dramakit script fill`, over the small data files of the tests."""

    def run(*argv: str) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        command = script_command(make_sources())
        status = CommandLine("dramakit", [command]).run(["script", "fill", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def stale(make_document: MakeDocument, write_whole: WriteWhole) -> Path:
    """The harbour package whose script fields are wrong."""
    return write_whole(make_document(STALE))


def with_inline_constraints(document: Json) -> str:
    """The document in indent 2, but for one list written on a single line, which json would
    spread over several; a layout that no call of `json.dumps` writes.
    """
    constraints = document["brief"]["constraints"]
    spread = '"constraints": ' + json.dumps(constraints, indent=2).replace("\n", "\n    ")
    text = json.dumps(document, indent=2).replace(
        spread, '"constraints": ' + json.dumps(constraints)
    )
    assert spread in json.dumps(document, indent=2), "the list is not spread over lines"
    return text + "\n"


def script_of(package: Path) -> Path:
    return package.parent / str(stored(package)["script"]["file"])


def fields(package: Path) -> tuple[str, int]:
    script = stored(package)["script"]
    return script["sha256"], script["words"]


class TestFilling:
    def test_the_fields_are_the_hash_of_the_file_and_the_words_of_the_text(
        self, run_fill: Run, stale: Path
    ) -> None:
        status, out, err = run_fill(str(stale))

        assert (status, err) == (EXIT_OK, "")
        assert fields(stale) == (sha256_of(script_of(stale)), HARBOUR_SCRIPT_WORDS)
        assert out.splitlines()[0].startswith(
            "harbour-morning: filled script.sha256 and script.words (sha256 "
        )

    def test_the_hash_is_that_of_the_bytes_and_not_of_the_text(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document(STALE), script="One line.\r\nTwo lines.\r\n")

        run_fill(str(package))

        assert fields(package) == (sha256_of(script_of(package)), 4)

    def test_only_the_two_fields_change_in_the_file(self, run_fill: Run, stale: Path) -> None:
        before = stale.read_text(encoding="utf-8").splitlines()

        run_fill(str(stale))

        after = stale.read_text(encoding="utf-8").splitlines()
        assert len(after) == len(before)
        assert [(old, new) for old, new in zip(before, after, strict=True) if old != new] == [
            (f'    "sha256": "{"0" * 64}",', f'    "sha256": "{fields(stale)[0]}",'),
            ('    "words": 3,', f'    "words": {HARBOUR_SCRIPT_WORDS},'),
        ]

    def test_every_other_member_of_the_package_is_as_it_was(
        self, run_fill: Run, stale: Path, make_document: MakeDocument
    ) -> None:
        run_fill(str(stale))

        assert edited(stored(stale), {"script.sha256": None, "script.words": None}) == edited(
            make_document(), {"script.sha256": None, "script.words": None}
        )

    def test_a_script_edited_after_the_fill_is_followed_by_the_next_one(
        self, run_fill: Run, stale: Path
    ) -> None:
        run_fill(str(stale))
        first = fields(stale)

        with script_of(stale).open("a", encoding="utf-8") as script:
            script.write(LATE_WORDS)
        run_fill(str(stale))

        assert fields(stale) == (sha256_of(script_of(stale)), HARBOUR_SCRIPT_WORDS + 4)
        assert fields(stale)[0] != first[0]

    def test_a_package_that_is_right_is_not_written_again(self, run_fill: Run, stale: Path) -> None:
        run_fill(str(stale))
        written = stale.read_bytes(), stale.stat().st_mtime_ns

        status, out, _ = run_fill(str(stale))

        assert status == EXIT_OK
        assert out.splitlines()[0] == (
            "harbour-morning: script.sha256 and script.words already match the script"
        )
        assert (stale.read_bytes(), stale.stat().st_mtime_ns) == written

    def test_the_package_checks_find_nothing_wrong_with_the_two_fields_after_the_fill(
        self, run_fill: Run, stale: Path
    ) -> None:
        with script_of(stale).open("a", encoding="utf-8") as script:
            script.write(LATE_WORDS)
        run_fill(str(stale))

        _, out, _ = run_command("check", str(stale), "--json", "--group", "package")

        paths = {finding["path"] for finding in json.loads(out)["findings"]}
        assert not {"script.sha256", "script.words"} & paths

    def test_a_package_id_with_a_control_character_is_shown_on_one_line(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({**STALE, "package_id": "x\x1by"}))

        _, out, _ = run_fill(str(package))

        assert out.splitlines()[0].startswith("x?y: filled script.sha256 and script.words (")


class TestFieldsNotThereYet:
    def test_the_hash_and_the_words_are_put_where_the_contract_lists_them(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "script.sha256", "script.words"))

        run_fill(str(package))

        assert list(stored(package)["script"]) == [
            "format",
            "file",
            "sha256",
            "words",
            "beats",
            "facts",
        ]
        assert fields(package) == (sha256_of(script_of(package)), HARBOUR_SCRIPT_WORDS)

    def test_a_missing_hash_goes_behind_the_file_and_before_the_words(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "script.sha256"))

        run_fill(str(package))

        assert list(stored(package)["script"]) == [
            "format",
            "file",
            "sha256",
            "words",
            "beats",
            "facts",
        ]

    def test_missing_words_go_behind_the_hash(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "script.words"))

        run_fill(str(package))

        assert list(stored(package)["script"]) == [
            "format",
            "file",
            "sha256",
            "words",
            "beats",
            "facts",
        ]

    def test_a_script_object_that_holds_the_beats_first_keeps_them_first(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document()
        script = document["script"]
        document["script"] = {
            "beats": script["beats"],
            "format": "fountain",
            "file": script["file"],
        }
        package = write_whole(document)

        run_fill(str(package))

        assert list(stored(package)["script"]) == ["beats", "format", "file", "sha256", "words"]


class TestLayout:
    def test_a_package_in_another_indent_is_written_in_it(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(STALE)
        package = write_whole(document, text=json.dumps(document, indent=4) + "\n")

        run_fill(str(package))

        assert package.read_text(encoding="utf-8").startswith('{\n    "contract_version"')

    def test_words_of_other_alphabets_stay_as_they_were_written(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document({**STALE, "brief.idea": "Гавань просыпается"})
        package = write_whole(document, text=json.dumps(document, indent=2, ensure_ascii=False))

        run_fill(str(package))

        text = package.read_text(encoding="utf-8")
        assert "Гавань просыпается" in text
        assert not text.endswith("\n")

    def test_a_layout_json_cannot_write_again_is_said_and_the_content_kept(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(STALE)
        package = write_whole(document, text=with_inline_constraints(document))

        status, out, _ = run_fill(str(package))

        assert status == EXIT_OK
        assert "note: the package file is now in the usual layout" in out
        assert edited(stored(package), {"script.sha256": None, "script.words": None}) == edited(
            document, {"script.sha256": None, "script.words": None}
        )

    def test_the_answer_in_json_says_whether_the_layout_was_kept(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        document = make_document(STALE)
        spread = write_whole(document)
        inline = write_whole(document, text=with_inline_constraints(document))

        kept = [
            json.loads(run_fill(str(each), "--json")[1])["layout_kept"] for each in (spread, inline)
        ]

        assert kept == [True, False]


class TestAnchors:
    def test_every_anchor_found_in_order_is_a_pass(self, run_fill: Run, stale: Path) -> None:
        status, out, _ = run_fill(str(stale))

        assert status == EXIT_OK
        assert out.splitlines()[-1] == (
            "anchors: all 2 beats are found in harbour-morning.fountain, in order"
        )

    def test_an_anchor_that_is_not_in_the_script_is_named_and_the_exit_is_one(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({**STALE, "script.beats[1].anchor": "He rows to sea"}))

        status, out, _ = run_fill(str(package))

        assert status == EXIT_FAILED
        assert out.splitlines()[-2:] == [
            "1 anchor of 2 beats do not fit harbour-morning.fountain:",
            "  script.beats[1].anchor: The anchor of beat b2, 'He rows to sea', is not in "
            "the script",
        ]

    def test_the_fields_are_written_though_an_anchor_does_not_fit(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({**STALE, "script.beats[0].anchor": "No such words"}))

        run_fill(str(package))

        assert fields(package) == (sha256_of(script_of(package)), HARBOUR_SCRIPT_WORDS)

    def test_anchors_that_come_in_another_order_than_the_beats_are_named(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        swapped = make_document()["script"]["beats"]
        package = write_whole(
            make_document(
                {
                    "script.beats[0].anchor": swapped[1]["anchor"],
                    "script.beats[1].anchor": swapped[0]["anchor"],
                }
            )
        )

        status, out, _ = run_fill(str(package))

        assert status == EXIT_FAILED
        assert "script.beats[1].anchor: The anchor of beat b2" in out
        assert "is not further on in the script than the anchor of beat b1" in out

    @pytest.mark.parametrize("anchor", [None, "", "   "])
    def test_a_beat_without_anchor_words_is_named(
        self,
        run_fill: Run,
        make_document: MakeDocument,
        write_whole: WriteWhole,
        anchor: str | None,
    ) -> None:
        package = write_whole(make_document({"script.beats[0].anchor": anchor}))

        status, out, _ = run_fill(str(package))

        assert status == EXIT_FAILED
        assert "script.beats[0].anchor: Beat b1 has no anchor words" in out

    def test_a_package_with_no_beats_has_no_anchor_to_fail(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({**STALE, "script.beats": []}))

        status, out, _ = run_fill(str(package))

        assert (status, out.splitlines()[-1]) == (EXIT_OK, "anchors: the package lists no beats")


class TestJson:
    def test_the_answer_gives_the_fields_what_changed_and_the_anchors(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(make_document({**STALE, "script.beats[1].anchor": "He rows to sea"}))

        status, out, _ = run_fill(str(package), "--json")

        assert status == EXIT_FAILED
        assert json.loads(out) == {
            "package_id": "harbour-morning",
            "script_file": "harbour-morning.fountain",
            "sha256": sha256_of(script_of(package)),
            "words": HARBOUR_SCRIPT_WORDS,
            "changed": ["sha256", "words"],
            "layout_kept": True,
            "beats": 2,
            "anchor_problems": [
                {
                    "path": "script.beats[1].anchor",
                    "message": "The anchor of beat b2, 'He rows to sea', is not in the script",
                }
            ],
        }


class TestRefusals:
    def test_a_package_that_names_no_script_file_is_sent_back_to_its_stage(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "script.file"))
        before = package.read_bytes()

        status, out, err = run_fill(str(package))

        assert (status, out) == (EXIT_USAGE, "")
        assert "script.file is missing: the stage script (skill drama-script) writes it" in err
        assert package.read_bytes() == before

    def test_a_package_without_beats_is_sent_back_to_the_story_stage(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "script.beats"))

        status, _, err = run_fill(str(package))

        assert status == EXIT_USAGE
        assert "script.beats is missing: the stage story (skill drama-story) writes it" in err

    def test_a_package_without_a_brief_is_sent_back_to_the_brief_stage(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole
    ) -> None:
        package = write_whole(without(make_document(), "brief"))

        status, _, err = run_fill(str(package))

        assert status == EXIT_USAGE
        assert "brief is missing: the stage brief (skill drama-brief) writes it" in err

    def test_a_script_file_that_is_not_there_is_named_and_nothing_is_written(
        self, run_fill: Run, stale: Path
    ) -> None:
        script_of(stale).unlink()
        before = stale.read_bytes()

        status, out, err = run_fill(str(stale))

        assert (status, out) == (EXIT_USAGE, "")
        assert "cannot read the script of harbour-morning" in err
        assert stale.read_bytes() == before

    @pytest.mark.parametrize("name", ["/etc/hostname", "../outside.fountain"])
    def test_a_script_outside_the_folder_of_the_package_is_refused(
        self, run_fill: Run, make_document: MakeDocument, write_whole: WriteWhole, name: str
    ) -> None:
        package = write_whole(make_document({"script.file": name}))

        status, _, err = run_fill(str(package))

        assert status == EXIT_USAGE
        assert "not a path below the folder of the package file" in err

    def test_a_script_that_is_not_utf_8_is_refused(self, run_fill: Run, stale: Path) -> None:
        script_of(stale).write_bytes(b"INT. HARBOUR - DAWN\n\xff\xfe\n")

        status, _, err = run_fill(str(stale))

        assert status == EXIT_USAGE
        assert "not UTF-8 text" in err

    @pytest.mark.parametrize("text", ["", "{", "[]", '"package"'])
    def test_a_package_file_that_is_no_package_is_refused_with_its_name(
        self, run_fill: Run, tmp_path: Path, text: str
    ) -> None:
        path = tmp_path / "package.json"
        path.write_text(text, encoding="utf-8")

        status, out, err = run_fill(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert str(path) in err

    def test_a_package_file_that_is_not_there_is_refused(
        self, run_fill: Run, tmp_path: Path
    ) -> None:
        status, _, err = run_fill(str(tmp_path / "gone.json"))

        assert status == EXIT_USAGE
        assert "package file not found" in err

    def test_the_mode_of_the_package_file_is_kept(self, run_fill: Run, stale: Path) -> None:
        stale.chmod(0o640)

        run_fill(str(stale))

        assert os.stat(stale).st_mode & 0o777 == 0o640
