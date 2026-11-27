"""The length of a sound file as ffprobe measures it: the answer, and the ways it fails."""

from __future__ import annotations

import shutil
import wave
from pathlib import Path

import pytest
from dramakit import media_probe
from dramakit.media_probe import ProbeUnavailable, UnreadableMedia, ffprobe_duration
from probe_docs import FakeFfprobe
from probe_docs import fake_ffprobe as fake_ffprobe  # the fixture


class TestAnAnswer:
    @pytest.mark.parametrize(
        ("printed", "length"),
        [
            pytest.param("40.000000", 40.0, id="as ffprobe prints it"),
            pytest.param("150.37", 150.37, id="a fraction"),
            pytest.param("  12.5  ", 12.5, id="blanks around it"),
            pytest.param("3\nignored", 3.0, id="only the first line"),
        ],
    )
    def test_the_number_ffprobe_prints_is_the_length(
        self, fake_ffprobe: FakeFfprobe, printed: str, length: float
    ) -> None:
        fake_ffprobe(f"printf '%s\\n' '{printed}'")

        assert ffprobe_duration(Path("song.wav")) == length

    def test_ffprobe_is_asked_for_the_length_of_the_container_and_the_name_follows_the_input_flag(
        self, fake_ffprobe: FakeFfprobe, tmp_path: Path
    ) -> None:
        record = tmp_path / "args.txt"
        fake_ffprobe(f"printf '%s\\n' \"$@\" > '{record}'\nprintf '9\\n'")

        ffprobe_duration(Path("-odd name.wav"))

        assert record.read_text(encoding="utf-8").split("\n")[:-1] == [
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            "-i",
            "-odd name.wav",
        ]


class TestAFileThatGivesNoLength:
    @pytest.mark.parametrize("printed", ["N/A", "", "abc", "0", "-3", "nan", "inf"])
    def test_a_print_that_is_no_length_above_zero_is_refused(
        self, fake_ffprobe: FakeFfprobe, printed: str
    ) -> None:
        fake_ffprobe(f"printf '%s\\n' '{printed}'")

        with pytest.raises(UnreadableMedia, match="for ffprobe to print"):
            ffprobe_duration(Path("song.wav"))

    def test_the_refusal_quotes_what_was_printed(self, fake_ffprobe: FakeFfprobe) -> None:
        fake_ffprobe("printf 'N/A\\n'")

        with pytest.raises(UnreadableMedia) as refusal:
            ffprobe_duration(Path("song.wav"))

        assert str(refusal.value) == "has no length for ffprobe to print (it printed 'N/A')"

    def test_a_failure_gives_the_first_words_of_what_ffprobe_said(
        self, fake_ffprobe: FakeFfprobe
    ) -> None:
        fake_ffprobe("echo 'x.wav: Invalid data found when processing input' >&2\nexit 1")

        with pytest.raises(UnreadableMedia) as refusal:
            ffprobe_duration(Path("x.wav"))

        assert str(refusal.value) == (
            "cannot be read by ffprobe: x.wav: Invalid data found when processing input"
        )

    def test_a_failure_with_nothing_said_gives_the_status(self, fake_ffprobe: FakeFfprobe) -> None:
        fake_ffprobe("exit 7")

        with pytest.raises(UnreadableMedia, match="exit code 7"):
            ffprobe_duration(Path("x.wav"))

    def test_a_long_complaint_is_cut(self, fake_ffprobe: FakeFfprobe) -> None:
        fake_ffprobe("printf 'e%.0s' $(seq 1 400) >&2\nexit 1")

        with pytest.raises(UnreadableMedia) as refusal:
            ffprobe_duration(Path("x.wav"))

        assert str(refusal.value).endswith("...")
        assert len(str(refusal.value)) < 140


class TestAProbeThatCannotRun:
    def test_ffprobe_off_the_path_is_named(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))

        with pytest.raises(ProbeUnavailable, match="ffprobe is not on the PATH of this run"):
            ffprobe_duration(Path("song.wav"))

    def test_a_program_that_does_not_start_is_reported(
        self, fake_ffprobe: FakeFfprobe, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        program = fake_ffprobe("exit 0")
        program.write_text("#!/nonexistent/interpreter\n", encoding="utf-8")
        # With the system tools on the PATH the search would fall through to the real ffprobe.
        monkeypatch.setenv("PATH", str(program.parent))

        with pytest.raises(ProbeUnavailable, match="ffprobe could not be started"):
            ffprobe_duration(Path("song.wav"))

    def test_a_program_that_does_not_answer_in_time_is_reported(
        self, fake_ffprobe: FakeFfprobe, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_ffprobe("exec sleep 5")
        monkeypatch.setattr(media_probe, "PROBE_TIMEOUT_S", 0.2)

        with pytest.raises(ProbeUnavailable, match=r"ffprobe did not finish within 0\.2 s"):
            ffprobe_duration(Path("song.wav"))


@pytest.mark.skipif(shutil.which("ffprobe") is None, reason="ffprobe is not installed")
class TestTheRealFfprobe:
    def test_a_wav_file_is_measured_to_the_hundredth_of_a_second(self, tmp_path: Path) -> None:
        song = tmp_path / "song.wav"
        with wave.open(str(song), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            out.writeframes(b"\x00\x00" * 12000)

        assert ffprobe_duration(song) == pytest.approx(1.5, abs=0.01)

    def test_a_file_that_is_no_sound_is_refused(self, tmp_path: Path) -> None:
        text = tmp_path / "notes.wav"
        text.write_text("not a sound\n", encoding="utf-8")

        with pytest.raises(UnreadableMedia, match="cannot be read by ffprobe"):
            ffprobe_duration(text)
