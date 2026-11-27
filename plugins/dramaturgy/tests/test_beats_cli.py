"""The `beats compare` command: two package files in, the changed beats out."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.beats_cli import beats_command
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE, CommandLine
from stage_docs import MakeDocument, WriteCut, drop_part
from stage_docs import write_cut as write_cut  # the fixture

Answer = tuple[int, str, str]
RunBeats = Callable[..., Answer]

LATER_START: Json = {"script.beats[0].start_s": 2}


@pytest.fixture
def run_beats() -> RunBeats:
    """Runs `dramakit beats compare` with the arguments given."""

    def run(*argv: str) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        status = CommandLine("dramakit", [beats_command()]).run(
            ["beats", "compare", *argv], out, err
        )
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def pair(write_cut: WriteCut) -> tuple[Path, Path]:
    """The harbour package at the story stage twice; the first beat of the second starts late."""
    return write_cut("story"), write_cut("story", edits=LATER_START)


class TestComparing:
    def test_packages_with_the_same_beats_exit_zero(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        status, out, err = run_beats(str(write_cut("story")), str(write_cut("story")))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[1:] == ["no difference: all 2 beats match field by field"]

    def test_a_package_compared_with_itself_has_no_difference(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        package = write_cut("story")

        assert run_beats(str(package), str(package))[0] == EXIT_OK

    def test_packages_whose_beats_differ_exit_one_and_say_how(
        self, run_beats: RunBeats, pair: tuple[Path, Path]
    ) -> None:
        status, out, err = run_beats(*map(str, pair))

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines()[1:] == [
            "0 added, 0 removed, 1 changed, 1 unchanged",
            "changed b1: 0-8 s -> 2-8 s (start +2 s, end 0 s, length -2 s)",
        ]

    def test_the_order_of_the_arguments_is_before_and_after(
        self, run_beats: RunBeats, pair: tuple[Path, Path]
    ) -> None:
        _, out, _ = run_beats(str(pair[1]), str(pair[0]))

        assert "changed b1: 2-8 s -> 0-8 s (start -2 s, end 0 s, length +2 s)" in out

    def test_neither_package_is_changed(self, run_beats: RunBeats, pair: tuple[Path, Path]) -> None:
        before = [path.read_bytes() for path in pair]

        run_beats(*map(str, pair))

        assert [path.read_bytes() for path in pair] == before

    def test_a_package_id_and_a_beat_id_with_control_characters_stay_on_one_line(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        odd = write_cut("story", edits={"package_id": "x\x1by", "script.beats[0].id": "b\x1b1"})

        _, out, _ = run_beats(str(write_cut("story")), str(odd))

        assert "\x1b" not in out
        assert out.splitlines()[0] == "2 beats in harbour-morning, 2 beats in x?y; runtime 16 s"
        assert "added b?1: 0-8 s (8 s), function hook" in out.splitlines()

    def test_the_answer_in_json_names_the_files_and_the_changes(
        self, run_beats: RunBeats, pair: tuple[Path, Path]
    ) -> None:
        status, out, _ = run_beats(*map(str, pair), "--json")

        report = json.loads(out)
        assert status == EXIT_FAILED
        assert (report["old"]["file"], report["new"]["file"]) == tuple(map(str, pair))
        assert report["identical"] is False
        assert report["changed"][0]["start_s"] == {"before": 0, "after": 2, "delta": 2}

    def test_the_answer_in_json_of_equal_packages_is_identical(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_beats(str(write_cut("story")), str(write_cut("story")), "--json")

        assert (status, json.loads(out)["identical"]) == (EXIT_OK, True)

    def test_a_package_with_an_empty_list_of_beats_has_every_beat_of_the_other_added(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        empty = write_cut("story", edits={"script.beats": []})

        status, out, _ = run_beats(str(empty), str(write_cut("story")))

        assert status == EXIT_FAILED
        assert out.splitlines()[1] == "2 added, 0 removed, 0 changed, 0 unchanged"

    def test_a_package_written_to_the_end_is_compared_by_its_beats_alone(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        status, _, _ = run_beats(str(write_cut("story")), str(write_cut(None)))

        assert status == EXIT_OK


class TestRefusals:
    def test_a_package_without_beats_is_sent_back_to_the_story_stage(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        status, out, err = run_beats(str(write_cut("story")), str(write_cut("brief")))

        assert (status, out) == (EXIT_USAGE, "")
        assert "script.beats is missing: the stage story (skill drama-story) writes it" in err

    def test_a_package_without_a_brief_is_sent_back_to_the_brief_stage(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        headless = drop_part(write_cut("story"), "brief")

        status, _, err = run_beats(str(headless), str(write_cut("story")))

        assert status == EXIT_USAGE
        assert f"{headless}: brief is missing: the stage brief (skill drama-brief)" in err

    def test_the_refusal_names_the_file_it_is_about(
        self, run_beats: RunBeats, write_cut: WriteCut
    ) -> None:
        unwritten = write_cut("brief")

        _, _, err = run_beats(str(write_cut("story")), str(unwritten))

        assert err.startswith(f"dramakit: {unwritten}: ")

    def test_one_id_on_two_beats_is_refused_with_the_file(
        self, run_beats: RunBeats, write_cut: WriteCut, make_document: MakeDocument
    ) -> None:
        beats = make_document()["script"]["beats"]
        twice = write_cut("story", edits={"script.beats": [*beats, beats[0]]})
        once = write_cut("story")

        status, _, err = run_beats(str(once), str(twice))

        assert status == EXIT_USAGE
        assert f"{twice}: the beat id 'b1' is on two beats" in err

    @pytest.mark.parametrize("text", ["", "{", "[]", '{"a": 1, "a": 2}'])
    def test_a_file_that_is_no_package_is_refused(
        self, run_beats: RunBeats, write_cut: WriteCut, tmp_path: Path, text: str
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text(text, encoding="utf-8")

        status, out, err = run_beats(str(write_cut("story")), str(broken))

        assert (status, out) == (EXIT_USAGE, "")
        assert str(broken) in err

    def test_a_file_that_is_not_there_is_refused(
        self, run_beats: RunBeats, write_cut: WriteCut, tmp_path: Path
    ) -> None:
        status, _, err = run_beats(str(tmp_path / "gone.json"), str(write_cut("story")))

        assert status == EXIT_USAGE
        assert "package file not found" in err

    @pytest.mark.parametrize("argv", [[], ["one.json"]])
    def test_two_packages_are_required(self, run_beats: RunBeats, argv: list[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            run_beats(*argv)

        assert stop.value.code == EXIT_USAGE
