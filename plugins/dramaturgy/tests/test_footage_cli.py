"""The `footage` command: footage files and the clip use of a package, as text or as JSON."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from footage_docs import (
    Json,
    Media,
    PutFile,
    RunFootage,
    probe_text,
    segment_json,
    unprobed,
    word_json,
)
from footage_docs import put_file as put_file  # the fixture
from footage_docs import run_footage as run_footage  # the fixture
from stage_docs import WriteCut, drop_part
from stage_docs import write_cut as write_cut  # the fixture

PROBE = probe_text(
    Media("/footage/A001_C003.mov").entry(),
    Media("/footage/A001_C007.mov", duration_s=12.5, audio=False).entry(),
    unprobed("/footage/broken.mov", "moov atom not found"),
    Media("/footage/still.png", kind="image", duration_s=None, audio=False).entry(),
)
PATH_LIST = "/footage/a.mov\n/footage/b.mov\n"
SRT = "1\n00:00:01,000 --> 00:00:02,500\nHello there.\n\n2\n00:00:03,000 --> 00:00:04,000\nBye.\n"
VTT = "WEBVTT\n\n00:01.000 --> 00:02.500\nHello there.\n"
TRANSCRIBED = json.dumps(
    [
        segment_json(
            0.0, 1.5, "Hello there", word_json("Hello", 0, 0.7), word_json("there", 0.8, 1.5)
        )
    ]
)
ACTIONS = ["inventory", "transcript"]


def report_of(run_footage: RunFootage, action: str, path: Path) -> Json:
    status, out, err = run_footage(action, str(path), "--json")
    assert (status, err) == (EXIT_OK, "")
    return dict(json.loads(out))


class TestInventoryText:
    def test_the_clips_are_listed_and_the_command_succeeds(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, err = run_footage("inventory", str(put_file("clips.json", PROBE)))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines() == [
            "clips.json: dvr-probe inventory, 2 clips, 1 not probed, 1 not footage",
            "",
            "clips:",
            "  A001_C003  41.2 s  30 fps  audio     /footage/A001_C003.mov",
            "  A001_C007  12.5 s  30 fps  no audio  /footage/A001_C007.mov",
            "",
            "not probed, so not a clip:",
            "  /footage/broken.mov: not probed: moov atom not found",
            "",
            "not footage, so not a clip:",
            "  /footage/still.png: a still picture",
        ]

    def test_the_answer_ends_with_one_line_break(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("inventory", str(put_file("clips.json", PROBE)))

        assert out.endswith("a still picture\n")

    def test_a_plain_list_of_paths_is_read_but_gives_no_clip(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, err = run_footage("inventory", str(put_file("list.txt", PATH_LIST)))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == (
            "list.txt: plain list inventory, 0 clips, 2 not probed, 0 not footage"
        )

    def test_a_byte_order_mark_does_not_hide_the_probe_output(
        self, tmp_path: Path, run_footage: RunFootage
    ) -> None:
        path = tmp_path / "bom.json"
        path.write_bytes(b"\xef\xbb\xbf" + PROBE.encode("utf-8"))

        status, out, _ = run_footage("inventory", str(path))

        assert (status, out.splitlines()[0]) == (
            EXIT_OK,
            "bom.json: dvr-probe inventory, 2 clips, 1 not probed, 1 not footage",
        )


class TestInventoryJson:
    def test_the_report_names_its_source_and_format(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        report = report_of(run_footage, "inventory", put_file("clips.json", PROBE))

        assert (report["source"], report["format"]) == ("clips.json", "dvr-probe")

    def test_the_clips_come_as_package_records(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        report = report_of(run_footage, "inventory", put_file("clips.json", PROBE))

        assert report["footage"] == [
            {
                "id": "A001_C003",
                "file": "/footage/A001_C003.mov",
                "duration_s": 41.2,
                "fps": 30.0,
                "has_audio": True,
            },
            {
                "id": "A001_C007",
                "file": "/footage/A001_C007.mov",
                "duration_s": 12.5,
                "fps": 30.0,
                "has_audio": False,
            },
        ]

    def test_the_files_left_out_come_with_their_reasons(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        report = report_of(run_footage, "inventory", put_file("clips.json", PROBE))

        assert (report["not_probed"], report["not_footage"]) == (
            [{"file": "/footage/broken.mov", "reason": "not probed: moov atom not found"}],
            [{"file": "/footage/still.png", "reason": "a still picture"}],
        )

    def test_the_report_is_indented_and_ends_with_one_line_break(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("inventory", str(put_file("clips.json", PROBE)), "--json")

        assert out == json.dumps(json.loads(out), indent=2) + "\n"

    def test_the_flag_may_come_before_the_file(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, _ = run_footage("inventory", "--json", str(put_file("clips.json", PROBE)))

        assert (status, json.loads(out)["format"]) == (EXIT_OK, "dvr-probe")


class TestTranscriptText:
    def test_an_srt_file_is_listed_by_segment(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, err = run_footage("transcript", str(put_file("talk.srt", SRT)))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines() == [
            "talk.srt: srt, 2 segments, 0 timed words, ends at 4 s",
            "",
            "1  1.000 - 2.500  Hello there.",
            "2  3.000 - 4.000  Bye.",
        ]

    def test_a_webvtt_file_is_read_by_its_header(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("transcript", str(put_file("talk.vtt", VTT)))

        assert out.splitlines()[0] == "talk.vtt: vtt, 1 segment, 0 timed words, ends at 2.5 s"

    def test_the_json_of_dvr_transcribe_counts_its_timed_words(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("transcript", str(put_file("talk.json", TRANSCRIBED)))

        assert out.splitlines()[0] == "talk.json: json, 1 segment, 2 timed words, ends at 1.5 s"

    def test_a_file_with_no_speech_says_so_and_succeeds(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, _ = run_footage("transcript", str(put_file("empty.vtt", "WEBVTT\n")))

        assert (status, out.splitlines()[-1]) == (EXIT_OK, "the file holds no speech")

    def test_the_answer_ends_with_one_line_break(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("transcript", str(put_file("talk.srt", SRT)))

        assert out.endswith("Bye.\n")


class TestTranscriptJson:
    def test_the_segments_come_with_their_numbers_times_and_words(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        report = report_of(run_footage, "transcript", put_file("talk.json", TRANSCRIBED))

        assert report["segments"] == [
            {
                "index": 1,
                "start": 0.0,
                "end": 1.5,
                "text": "Hello there",
                "words": [
                    {"text": "Hello", "start": 0.0, "end": 0.7, "probability": 0.9},
                    {"text": "there", "start": 0.8, "end": 1.5, "probability": 0.9},
                ],
            }
        ]

    def test_the_summary_counts_segments_words_and_the_end(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        report = report_of(run_footage, "transcript", put_file("talk.srt", SRT))

        assert (report["source"], report["format"], report["summary"]) == (
            "talk.srt",
            "srt",
            {"segments": 2, "words": 0, "end_s": 4.0},
        )

    def test_the_report_is_indented_and_ends_with_one_line_break(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        _, out, _ = run_footage("transcript", str(put_file("talk.srt", SRT)), "--json")

        assert out == json.dumps(json.loads(out), indent=2) + "\n"

    def test_the_flag_may_come_before_the_file(
        self, put_file: PutFile, run_footage: RunFootage
    ) -> None:
        status, out, _ = run_footage("transcript", "--json", str(put_file("talk.srt", SRT)))

        assert (status, json.loads(out)["format"]) == (EXIT_OK, "srt")


class TestRefusals:
    @pytest.mark.parametrize("action", ACTIONS)
    def test_a_file_that_is_not_there_is_refused_by_name(
        self, tmp_path: Path, run_footage: RunFootage, action: str
    ) -> None:
        status, out, err = run_footage(action, str(tmp_path / "nope.txt"))

        assert (status, out) == (EXIT_USAGE, "")
        assert (err.startswith("dramakit: "), "nope.txt" in err) == (True, True)

    @pytest.mark.parametrize("action", ACTIONS)
    def test_a_folder_is_refused(
        self, tmp_path: Path, run_footage: RunFootage, action: str
    ) -> None:
        status, out, err = run_footage(action, str(tmp_path))

        assert (status, out, "is not a file" in err) == (EXIT_USAGE, "", True)

    @pytest.mark.parametrize("action", ACTIONS)
    def test_a_file_that_is_not_utf8_text_is_refused(
        self, tmp_path: Path, run_footage: RunFootage, action: str
    ) -> None:
        path = tmp_path / "latin.txt"
        path.write_bytes(b"caf\xe9\n")

        status, out, err = run_footage(action, str(path))

        assert (status, out, "is not UTF-8 text" in err) == (EXIT_USAGE, "", True)

    @pytest.mark.parametrize(
        ("action", "text", "why"),
        [
            ("inventory", "", "the inventory lists no files"),
            ("inventory", "{}", "the inventory is not the output of `dvr-probe --json`"),
            ("inventory", '{"files": 3}', "the inventory is not the output of `dvr-probe --json`"),
            ("transcript", "", "the transcript is empty"),
            ("transcript", "[3]", "the JSON transcript is not what `dvr-transcribe` writes"),
            ("transcript", "1\n00:00:01,000 --> nonsense\nHi\n", "line 2: cannot read the timing"),
        ],
    )
    def test_text_that_is_not_what_it_should_be_is_refused_with_the_reason(
        self, put_file: PutFile, run_footage: RunFootage, action: str, text: str, why: str
    ) -> None:
        path = put_file("odd.txt", text)

        status, out, err = run_footage(action, str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith(f"dramakit: {action} file {path}: ")
        assert why in err

    @pytest.mark.parametrize(
        "argv", [[], ["inventory"], ["transcript"], ["coverage"], ["frames", "a.txt"]]
    )
    def test_a_missing_action_or_file_is_a_usage_error(self, argv: list[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["footage", *argv], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_USAGE


class TestTheFileIsKept:
    @pytest.mark.parametrize(
        ("action", "name", "text"),
        [("inventory", "clips.json", PROBE), ("transcript", "talk.srt", SRT)],
    )
    def test_the_file_is_not_changed_and_nothing_is_written_beside_it(
        self, put_file: PutFile, run_footage: RunFootage, action: str, name: str, text: str
    ) -> None:
        path = put_file(name, text)
        before = path.read_bytes()
        folder = sorted(path.parent.iterdir())

        run_footage(action, str(path))
        run_footage(action, str(path), "--json")

        assert (path.read_bytes(), sorted(path.parent.iterdir())) == (before, folder)


# The kitchen-recap example keeps its two footage shots and its first beat: nothing lacks footage.
FOOTAGE_ONLY: Json = {"shots": lambda old: old[:2], "script.beats": lambda old: old[:1]}


@pytest.fixture
def kitchen_cut(write_cut: WriteCut) -> Callable[..., Path]:
    """The kitchen-recap package cut at the stage of the shots, with edits."""

    def write(stage: str = "shots", edits: Json | None = None) -> Path:
        return write_cut(stage, base="kitchen", edits=edits)

    return write


class TestCoverage:
    def test_a_package_with_gaps_exits_one_and_lists_them(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        status, out, err = run_footage("coverage", str(kitchen_cut()))

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines() == [
            "kitchen-recap (footage): 2 clips supplied (59.7 s), 10 s of the 15 s runtime cut "
            "from them",
            "A001_C003  41.2 s  5 s used: f01 12-17 s",
            "A001_C007  18.5 s  5 s used: f02 3-8 s",
            "gap: beat b2 (10-15 s) has no footage; shots f03, f04",
            "gap: shot f03 (still, 3 s) shows no footage",
            "gap: shot f04 (title, 2 s) shows no footage",
            "3 gaps",
        ]

    def test_a_package_without_a_gap_exits_zero(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        status, out, err = run_footage("coverage", str(kitchen_cut(edits=FOOTAGE_ONLY)))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[-1] == "no gaps"

    def test_the_package_may_be_written_to_the_end(
        self, run_footage: RunFootage, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_footage("coverage", str(write_cut(None, base="kitchen")))

        assert (status, out.splitlines()[-1]) == (EXIT_FAILED, "3 gaps")

    def test_the_answer_in_json_follows_the_same_status(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        failed = run_footage("coverage", str(kitchen_cut()), "--json")
        covered = run_footage("coverage", str(kitchen_cut(edits=FOOTAGE_ONLY)), "--json")

        assert (failed[0], json.loads(failed[1])["gaps"]) == (EXIT_FAILED, 3)
        assert (covered[0], json.loads(covered[1])["gaps"]) == (EXIT_OK, 0)

    def test_the_answer_in_json_names_the_clips_and_what_lacks_footage(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        _, out, _ = run_footage("coverage", str(kitchen_cut()), "--json")

        report = json.loads(out)
        assert [clip["id"] for clip in report["clips"]] == ["A001_C003", "A001_C007"]
        assert [beat["id"] for beat in report["beats_without_footage"]] == ["b2"]
        assert [shot["id"] for shot in report["shots_without_footage"]] == ["f03", "f04"]

    def test_the_package_is_not_changed_and_nothing_is_written_beside_it(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        package = kitchen_cut()
        before, folder = package.read_bytes(), sorted(package.parent.iterdir())

        run_footage("coverage", str(package))
        run_footage("coverage", str(package), "--json")

        assert (package.read_bytes(), sorted(package.parent.iterdir())) == (before, folder)

    def test_a_package_whose_shots_are_not_written_is_sent_to_that_stage(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        package = kitchen_cut("story")

        status, out, err = run_footage("coverage", str(package))

        assert (status, out) == (EXIT_USAGE, "")
        assert f"{package}: shots is missing: the stage shots (skill drama-shots) writes it" in err

    def test_a_footage_piece_without_its_clips_is_sent_to_the_brief_stage(
        self, run_footage: RunFootage, kitchen_cut: Callable[..., Path]
    ) -> None:
        package = drop_part(kitchen_cut(), "footage")

        status, _, err = run_footage("coverage", str(package))

        assert status == EXIT_USAGE
        assert f"{package}: footage is missing: the stage brief (skill drama-brief)" in err

    def test_a_generated_package_has_no_footage_to_cover(
        self, run_footage: RunFootage, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots")

        status, out, err = run_footage("coverage", str(package))

        assert (status, out) == (EXIT_USAGE, "")
        assert f"{package}: the brief is generated, so there is no footage to cover" in err

    def test_a_file_that_is_not_there_is_refused(
        self, run_footage: RunFootage, tmp_path: Path
    ) -> None:
        status, _, err = run_footage("coverage", str(tmp_path / "gone.json"))

        assert status == EXIT_USAGE
        assert "package file not found" in err

    @pytest.mark.parametrize("text", ["", "{", "[]"])
    def test_a_file_that_is_no_package_is_refused_with_its_name(
        self, put_file: PutFile, run_footage: RunFootage, text: str
    ) -> None:
        broken = put_file("broken.json", text)

        status, out, err = run_footage("coverage", str(broken))

        assert (status, out) == (EXIT_USAGE, "")
        assert str(broken) in err
