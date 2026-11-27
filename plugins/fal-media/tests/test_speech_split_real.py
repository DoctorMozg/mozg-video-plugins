"""Splitting a voice line against the real ffmpeg: the parts, their fades and the files written."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_media_cli_docs import run_media
from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.fetch_files import PathTakenError
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.media_cli import MediaCommand
from falkit.speech_split import LineSplitter, SplitError, read_alignment

pytestmark = requires_ffmpeg

RUNNER = SubprocessRunner()
# 4 s long: "aa" is said from 0 to 1.5 s and "bb" from 2.3 to 4 s, so the cut falls at 1.9 s.
LINE = {
    "characters": ["a", "a", " ", "b", "b"],
    "character_start_times_seconds": [0.0, 0.75, 1.5, 2.3, 3.15],
    "character_end_times_seconds": [0.75, 1.5, 2.3, 3.15, 4.0],
}
CUT = 1.9
EDGE_SAMPLES = 5
SLACK = 0.05


@pytest.fixture
def line(tmp_path: Path) -> Path:
    """A 4 s MP3 tone; 437 Hz does not start a whole cycle at the cut, so an unfaded edge clicks."""
    path = tmp_path / "line.mp3"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=f=437:d=4"]
    subprocess.run([*command, str(path)], check=True, stdin=subprocess.DEVNULL, timeout=60)
    return path


@pytest.fixture
def stamps(tmp_path: Path) -> Path:
    path = tmp_path / "line.timestamps.json"
    path.write_text(json.dumps([LINE]), encoding="utf-8")
    return path


@pytest.fixture
def splitter() -> LineSplitter:
    return LineSplitter(RUNNER)


def samples(path: Path) -> list[int]:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-"]
    raw = subprocess.run(
        command, check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=60
    ).stdout
    return [int.from_bytes(raw[i : i + 2], "little", signed=True) for i in range(0, len(raw), 2)]


class TestSplit:
    def test_two_wav_parts_cover_the_line_and_meet_at_the_cut(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        done = splitter.split(line, read_alignment([LINE]), 2, tmp_path / "out", ("one", "two"))

        first, second = (inspect_file(path, RUNNER) for path in done.audio)
        assert [path.name for path in done.audio] == ["one.wav", "two.wav"]
        assert first.probe.audio_codec == "pcm_s16le"
        assert first.probe.duration_s == pytest.approx(CUT, abs=SLACK)
        assert second.probe.duration_s == pytest.approx(4.0 - CUT, abs=SLACK)

    def test_both_cut_edges_are_faded_to_quiet(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        done = splitter.split(line, read_alignment([LINE]), 2, tmp_path / "out", ("one", "two"))

        head, tail = samples(done.audio[0]), samples(done.audio[1])
        assert max(abs(value) for value in head[-EDGE_SAMPLES:]) < 0.05 * max(map(abs, head))
        assert max(abs(value) for value in tail[:EDGE_SAMPLES]) < 0.05 * max(map(abs, tail))

    def test_the_timestamp_files_read_back_as_the_two_parts(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        done = splitter.split(line, read_alignment([LINE]), 2, tmp_path / "out", ("one", "two"))

        first, second = (
            read_alignment(json.loads(path.read_text(encoding="utf-8"))) for path in done.timestamps
        )
        assert first == done.plan.first
        assert second == done.plan.second
        assert second.starts[0] == 0.4

    def test_a_taken_name_refuses_the_run_and_replaces_nothing(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "out"
        out.mkdir()
        (out / "two.json").write_text("mine", encoding="utf-8")

        with pytest.raises(PathTakenError):
            splitter.split(line, read_alignment([LINE]), 2, out, ("one", "two"))

        assert (out / "two.json").read_text(encoding="utf-8") == "mine"
        assert sorted(path.name for path in out.iterdir()) == ["two.json"]

    def test_a_cut_past_the_end_of_the_sound_is_refused(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        late = {
            "characters": ["a", " ", "b"],
            "character_start_times_seconds": [0.0, 5.0, 9.0],
            "character_end_times_seconds": [1.0, 9.0, 10.0],
        }

        with pytest.raises(SplitError, match="lasts only"):
            splitter.split(line, read_alignment([late]), 2, tmp_path / "out", ("one", "two"))

    def test_a_short_pause_is_noted(
        self, splitter: LineSplitter, line: Path, tmp_path: Path
    ) -> None:
        tight = {
            "characters": ["a", " ", "b"],
            "character_start_times_seconds": [0.0, 1.0, 1.05],
            "character_end_times_seconds": [1.0, 1.05, 2.0],
        }

        done = splitter.split(line, read_alignment([tight]), 2, tmp_path / "out", ("one", "two"))

        assert "under twice" in done.notes[0]


class TestCommand:
    def test_the_command_writes_the_default_names_beside_the_audio(
        self, line: Path, stamps: Path
    ) -> None:
        result = run_media(
            MediaCommand(), "split", str(line), "--timestamps", str(stamps), "--at-word", "2"
        )

        assert result.status == EXIT_OK
        assert "'aa' and 'bb'" in result.out
        assert (line.parent / "linea.wav").is_file()
        assert (line.parent / "lineb.json").is_file()

    def test_json_and_names_and_out_are_honoured(
        self, line: Path, stamps: Path, tmp_path: Path
    ) -> None:
        result = run_media(
            MediaCommand(),
            *("split", str(line), "--timestamps", str(stamps), "--at-word", "2"),
            *("--out", str(tmp_path / "parts"), "--names", "n13a", "n13b", "--json"),
        )

        document = json.loads(result.out)
        assert result.status == EXIT_OK
        assert document["cut_seconds"] == CUT
        assert [Path(path).name for path in document["audio"]] == ["n13a.wav", "n13b.wav"]

    def test_a_second_run_with_the_same_names_fails_without_replacing(
        self, line: Path, stamps: Path
    ) -> None:
        arguments = ("split", str(line), "--timestamps", str(stamps), "--at-word", "2")
        run_media(MediaCommand(), *arguments)

        again = run_media(MediaCommand(), *arguments)

        assert again.status == EXIT_FAILED
        assert "never replaced" in again.err
