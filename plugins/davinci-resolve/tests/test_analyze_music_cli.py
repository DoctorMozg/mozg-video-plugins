"""dvr-analyze-music: the voice map and the beats it carries over, and the status it ends with."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import soundfile
from dvrkit import analyze_music_cli
from dvrkit.analyze_music_cli import build_parser, execute, main, parse_args
from dvrkit.song_analysis import SongAnalysisSchema, Tool

PROG = "dvr-analyze-music"
SOURCE_FOLDER = Path(analyze_music_cli.__file__).resolve().parents[1]
Program = Callable[..., "subprocess.CompletedProcess[str]"]


def shown_help(capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--help"])
    return " ".join(capsys.readouterr().out.split())


class TestParser:
    def test_the_song_and_the_options_are_taken_with_their_types(self) -> None:
        argv = ["--beats", "/m/b.json", "-v", "/m/a.wav", "--out", "/m/o.json"]
        args = build_parser().parse_args(argv)

        assert (args.song, args.beats, args.out, args.verbose) == (
            Path("/m/a.wav"),
            Path("/m/b.json"),
            Path("/m/o.json"),
            True,
        )

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            ([], "the following arguments are required: song"),
            (["a.wav"], "name what to map: --vocals, or --beats FILE"),
            (["a.wav", "--plan", "p", "--bpm", "9"], "unrecognized arguments: --plan p --bpm 9"),
            (["a.wav", "--beats", "b.json", "--json", "n"], "unrecognized arguments: --json n"),
            (["a.wav", "b.wav", "--beats", "b.json"], "unrecognized arguments: b.wav"),
        ],
        ids=["no-song", "nothing-to-map", "plan-retired", "json-retired", "two-songs"],
    )
    def test_a_usage_mistake_exits_two_with_the_usage_line(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args(argv)

        shown = capsys.readouterr()
        assert (stop.value.code, shown.out) == (2, "")
        assert shown.err.startswith(f"usage: {PROG} ")
        assert complaint in shown.err

    def test_the_help_names_what_it_enforces_and_points_to_the_plan_check(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        text = shown_help(capsys)

        assert (
            "A span of voice is within 26 dB of the 95th percentile of the stem's level, within "
            "12 dB of that of the 5 s either side and above -50 dBFS; pauses up to 0.5 s are "
            "joined and spans under 0.8 s dropped (measured on one song, UNTESTED beyond it). "
        ) in text
        assert "A bed measured against its composition plan is `ffkit music check-plan`." in text
        assert (
            "Exit status: 0 the song was mapped, 2 the call failed and nothing was reported."
            in text
        )
        assert (
            "[-h] [--vocals] [--stem STEM] [--separate [MODEL]] [--vocal-out VOCAL_OUT] "
            "[--beats FILE] [--out FILE] [-v] song"
        ) in text


def voice_wav(path: Path) -> Path:
    """A real stereo WAV at 44.1 kHz that sings from 1 to 3 s and from 6 to 8 s of 9 s."""
    rate = 44_100
    time = np.arange(9 * rate) / rate
    tone = (
        0.5
        * np.sin(2 * np.pi * 220 * time)
        * (((time >= 1) & (time < 3)) | ((time >= 6) & (time < 8)))
    )
    soundfile.write(path, np.stack([tone, tone], axis=1), rate, subtype="FLOAT")
    return path


class RecordingSeparators:
    """A separator factory that notes every model it is asked for and gives back the stem."""

    tool = Tool("fake_separator", "0.1", "cd" * 32)

    def __init__(self, vocal: np.ndarray) -> None:
        self.vocal = vocal
        self.asked: list[str] = []

    def __call__(self, name: str) -> RecordingSeparators:
        self.asked.append(name)
        return self

    def vocals(self, song: np.ndarray) -> np.ndarray:
        return self.vocal


class TestVocals:
    @pytest.fixture
    def stem(self, tmp_path: Path) -> Path:
        return voice_wav(tmp_path / "vocal-stem.wav")

    @pytest.fixture
    def song(self, tmp_path: Path) -> Path:
        return voice_wav(tmp_path / "song.wav")

    def vocals_run(
        self, argv: list[str], separators: RecordingSeparators | None = None
    ) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        made = separators or RecordingSeparators(np.zeros((1, 2), dtype=np.float32))
        code = execute(parse_args(argv), out, err, made)
        return code, out.getvalue(), err.getvalue()

    def test_a_supplied_stem_is_mapped_and_no_separator_is_made(
        self, song: Path, stem: Path
    ) -> None:
        separators = RecordingSeparators(np.zeros((1, 2), dtype=np.float32))

        code, out, err = self.vocals_run([str(song), "--vocals", "--stem", str(stem)], separators)

        assert (code, err, separators.asked) == (0, "", [])
        assert out == (
            f"{song}: vocal activity heard in {stem} (the stem)\n"
            "  spans     2: 1.000-3.000, 6.000-8.000 s\n"
            "  levels    loud voice -9.0 dB, threshold -35.0 dB and 12 dB under the loud "
            "voice of the 5 s either side (rule measured on one song)\n"
        )

    def test_a_separation_is_made_only_with_separate_and_writes_the_new_wav(
        self, song: Path, stem: Path, tmp_path: Path
    ) -> None:
        drawn, _ = soundfile.read(stem, dtype="float32")
        separators = RecordingSeparators(drawn)
        written = tmp_path / "drawn.wav"

        code, out, _ = self.vocals_run(
            [str(song), "--vocals", "--separate", "--vocal-out", str(written)], separators
        )

        assert (code, separators.asked) == (0, ["htdemucs"])
        assert out.startswith(f"{song}: vocal activity heard in {written} (a separation by ")
        assert "spans     2: 1.000-3.000, 6.000-8.000 s" in out
        assert soundfile.info(written).samplerate == 44_100

    def test_the_six_stem_model_is_refused_by_name_and_nothing_is_written(
        self, song: Path, tmp_path: Path
    ) -> None:
        written = tmp_path / "drawn.wav"
        out, err = io.StringIO(), io.StringIO()
        argv = [str(song), "--vocals", "--separate", "htdemucs_6s", "--vocal-out", str(written)]

        code = execute(parse_args(argv), out, err)

        assert (code, out.getvalue()) == (2, "")
        assert err.getvalue() == (
            f"{PROG}: htdemucs_6s is never run: its weights are likely under a non-commercial "
            "licence (CC-BY-NC)\n"
        )
        assert not written.exists()

    def test_a_vocal_out_in_the_way_is_refused_before_a_separator_is_made(
        self, song: Path, tmp_path: Path
    ) -> None:
        taken = tmp_path / "taken.wav"
        taken.write_bytes(b"mine")
        separators = RecordingSeparators(np.zeros((1, 2), dtype=np.float32))

        code, _, err = self.vocals_run(
            [str(song), "--vocals", "--separate", "--vocal-out", str(taken)], separators
        )

        assert (code, separators.asked, taken.read_bytes()) == (2, [], b"mine")
        assert "refusing to overwrite existing file" in err

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (
                ["s.mp3", "--vocals"],
                "--vocals needs one vocal: the song's stem with --stem FILE, or --separate to "
                "draw one from the song with htdemucs",
            ),
            (
                ["s.mp3", "--vocals", "--stem", "v.wav", "--separate"],
                "--vocals needs one vocal",
            ),
            (["s.mp3", "--stem", "v.wav", "--beats", "b.json"], "go with --vocals"),
            (
                ["s.mp3", "--vocals", "--stem", "v.wav", "--vocal-out", "o.wav"],
                "--vocal-out names the WAV of a separation",
            ),
            (["s.mp3", "--vocals", "--separate"], "name the new WAV with --vocal-out"),
        ],
        ids=["neither", "both", "no-vocals", "out-with-stem", "no-out"],
    )
    def test_a_combination_that_cannot_run_is_a_usage_mistake(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args(argv)

        shown = capsys.readouterr()
        assert (stop.value.code, shown.out) == (2, "")
        assert complaint in shown.err


FFKIT_BEATS = Path(__file__).parent / "golden" / "ffkit_beats.json"


def beats_file(path: Path, song: Path) -> Path:
    """The file `ffkit beats` wrote, tied to `song` by its sha256 as ffkit ties its own."""
    document = json.loads(FFKIT_BEATS.read_text(encoding="utf-8"))
    document["song"] = {"file": str(song), "sha256": hashlib.sha256(song.read_bytes()).hexdigest()}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestBeats:
    @pytest.fixture
    def song(self, tmp_path: Path) -> Path:
        return voice_wav(tmp_path / "song.wav")

    def beats_run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        made = RecordingSeparators(np.zeros((1, 2), dtype=np.float32))
        return (
            execute(parse_args(argv), out, err, made),
            out.getvalue(),
            err.getvalue(),
        )

    def test_the_beats_read_from_the_file_are_shown_without_measuring_anything(
        self, song: Path, tmp_path: Path
    ) -> None:
        beats = beats_file(tmp_path / "beats.json", song)

        code, out, err = self.beats_run([str(song), "--beats", str(beats)])

        assert (code, err) == (0, "")
        assert out.startswith(f"{song}: beats read from ffkit beats numpy tracker 0.21.0\n")
        assert "  beats     32, from 0.033 to 15.498 s\n" in out
        assert "  hits      1 of 8 bars\n" in out

    def test_with_vocals_both_song_reports_are_printed(self, song: Path, tmp_path: Path) -> None:
        stem = voice_wav(tmp_path / "stem.wav")
        beats = beats_file(tmp_path / "beats.json", song)

        code, out, _ = self.beats_run(
            [str(song), "--vocals", "--stem", str(stem), "--beats", str(beats)]
        )

        assert code == 0
        assert out.startswith(f"{song}: vocal activity heard in {stem} (the stem)\n")
        assert f"\n\n{song}: beats read from ffkit beats numpy tracker 0.21.0\n" in out

    def test_a_file_made_from_another_song_is_refused_and_nothing_is_printed(
        self, song: Path, tmp_path: Path
    ) -> None:
        other = voice_wav(tmp_path / "other.wav")
        other.write_bytes(other.read_bytes() + b"\0")
        beats = beats_file(tmp_path / "beats.json", other)

        code, out, err = self.beats_run([str(song), "--beats", str(beats)])

        assert (code, out) == (2, "")
        assert "was made from another song" in err


class TestSongAnalysisOut:
    @pytest.fixture
    def song(self, tmp_path: Path) -> Path:
        return voice_wav(tmp_path / "song.wav")

    def song_run(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        separators = RecordingSeparators(soundfile.read(argv[0], dtype="float32")[0])
        code = execute(parse_args(argv), out, err, separators)
        return code, out.getvalue(), err.getvalue()

    def test_a_separation_and_the_beats_of_ffkit_are_written_in_the_synced_contract(
        self, song: Path, tmp_path: Path
    ) -> None:
        written, drawn = tmp_path / "song-analysis.json", tmp_path / "drawn.wav"
        beats = beats_file(tmp_path / "beats.json", song)
        argv = [str(song), "--vocals", "--separate", "--vocal-out", str(drawn)]
        argv += ["--beats", str(beats)]

        code, out, err = self.song_run([*argv, "--out", str(written)])

        assert (code, err) == (0, "")
        assert out.endswith(f"\n\nwrote the song analysis to {written}\n")
        document = json.loads(written.read_text(encoding="utf-8"))
        assert SongAnalysisSchema.bundled().problems(document) == ()
        assert document["song"] == {
            "file": str(song),
            "sha256": hashlib.sha256(song.read_bytes()).hexdigest(),
        }
        assert (document["vocal_source"], document["vocal_activity"]) == (
            "separated",
            [{"from_s": 1.0, "to_s": 3.0}, {"from_s": 6.0, "to_s": 8.0}],
        )
        ffkit = json.loads(beats.read_text(encoding="utf-8"))
        for name in ("beats_s", "downbeats_s", "hits_s", "hits_share"):
            assert document[name] == ffkit[name]
        method = document["method"]
        assert method["vocal_activity"]["name"] == "dvrkit vocal intervals"
        assert method["separation"] == {
            "name": "fake_separator",
            "version": "0.1",
            "weights_sha256": "cd" * 32,
        }
        assert method["beats"] == ffkit["method"]["beats"]
        assert method["hits"] == ffkit["method"]["hits"]

    def test_a_stem_alone_is_written_without_a_separation_or_beats(
        self, song: Path, tmp_path: Path
    ) -> None:
        written = tmp_path / "song-analysis.json"

        code, _, _ = self.song_run(
            [str(song), "--vocals", "--stem", str(song), "--out", str(written)]
        )

        document = json.loads(written.read_text(encoding="utf-8"))
        assert code == 0
        assert SongAnalysisSchema.bundled().problems(document) == ()
        assert (document["vocal_source"], list(document["method"])) == ("stem", ["vocal_activity"])
        assert "beats_s" not in document

    def test_a_file_in_the_way_is_refused_before_anything_is_measured_or_printed(
        self, song: Path, tmp_path: Path
    ) -> None:
        taken = tmp_path / "taken.json"
        taken.write_text("mine", encoding="utf-8")

        beats = beats_file(tmp_path / "beats.json", song)

        code, out, err = self.song_run([str(song), "--beats", str(beats), "--out", str(taken)])

        assert (code, out, taken.read_text(encoding="utf-8")) == (2, "", "mine")
        assert "refusing to overwrite existing file" in err

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["s.mp3", "--out", "a.json"], "name what to map: --vocals, or --beats FILE"),
            (
                ["s.mp3", "--vocals", "--separate", "--vocal-out", "a.json", "--out", "a.json"],
                "--vocal-out and --out must name different files",
            ),
        ],
        ids=["nothing-to-map", "one-file-twice"],
    )
    def test_an_out_that_cannot_be_written_is_a_usage_mistake(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit):
            parse_args(argv)

        assert complaint in capsys.readouterr().err


class TestMain:
    @pytest.fixture(autouse=True)
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
        calls: list[dict[str, object]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    @pytest.fixture
    def stem(self, tmp_path: Path) -> Path:
        return voice_wav(tmp_path / "stem.wav")

    def test_it_maps_the_song_and_returns_the_status_of_the_run(
        self, capsys: pytest.CaptureFixture[str], stem: Path
    ) -> None:
        code = main([str(stem), "--vocals", "--stem", str(stem)])
        shown = capsys.readouterr()

        assert (code, shown.err) == (0, "")
        assert "spans     2: 1.000-3.000, 6.000-8.000 s" in shown.out

    def test_a_refusal_goes_to_stderr_and_makes_it_return_two(
        self, capsys: pytest.CaptureFixture[str], stem: Path, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone.mp3"
        code = main([str(gone), "--vocals", "--stem", str(stem)])
        shown = capsys.readouterr()

        assert (code, shown.out) == (2, "")
        assert shown.err == f"{PROG}: media file not found: {gone}\n"

    def test_the_arguments_default_to_the_command_line_but_an_empty_list_is_kept(
        self, monkeypatch: pytest.MonkeyPatch, stem: Path
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, str(stem), "--vocals", "--stem", str(stem)])

        assert main() == 0
        with pytest.raises(SystemExit) as stop:
            main([])
        assert stop.value.code == 2

    def test_only_errors_reach_stderr_unless_verbose_asks_for_every_step(
        self, logging_calls: list[dict[str, object]], stem: Path
    ) -> None:
        main([str(stem), "--vocals", "--stem", str(stem)])
        main([str(stem), "--vocals", "--stem", str(stem), "-v"])

        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]
        assert all(call["stream"] is sys.stderr for call in logging_calls)

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, logging_calls: list[dict[str, object]]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["/music/only-one-file.mp3"])

        assert (stop.value.code, logging_calls) == (2, [])


@pytest.fixture
def run_program(tmp_path: Path) -> Program:
    """Runs the module as a program from the test's own folder, so nothing lands anywhere else."""

    def go(*args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}
        command = [sys.executable, "-B", "-m", analyze_music_cli.__name__, *args]
        return subprocess.run(
            command, capture_output=True, text=True, env=env, timeout=120, check=False, cwd=tmp_path
        )

    return go


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_missing_song_ends_with_status_two_and_the_reason(
        self, tmp_path: Path, run_program: Program
    ) -> None:
        gone, written = tmp_path / "gone.mp3", tmp_path / "n.json"
        done = run_program(str(gone), "--beats", str(tmp_path / "b.json"), "--out", str(written))

        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr.splitlines()[-1] == f"{PROG}: media file not found: {gone}"
        assert list(tmp_path.iterdir()) == []
