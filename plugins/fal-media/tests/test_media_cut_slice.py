"""A slice of a sound file: where it starts, how long it is, what it carries, what is refused."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_cut_docs import ScriptedTools, files_in
from fal_cut_docs import cutter as cutter  # the fixtures
from fal_cut_docs import folder as folder
from fal_cut_docs import runner as runner
from fal_fetch_docs import media, probed, requires_ffmpeg
from fal_media_check_docs import a_sound_of
from fal_slice_docs import (
    ONE_FRAME_SECONDS,
    PLACE,
    RATE,
    SECRET,
    TONE_FROM,
    TONE_TO,
    RecordingRunner,
    listen,
    songs,
    tags_of,
)
from falkit.config import CUT_TIMEOUT_SECONDS, PROBE_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_probe import inspect_file
from falkit.fetch_process import SubprocessRunner
from falkit.media_cut import CutError, MediaCutter
from falkit.media_files import sha256_of
from falkit.upload_records import SliceOrigin

SOURCES = ["wav", "mp3", "video"]
# The lossy sources start a hair late or early: the codec pads its first frame.
LOSSY_SLACK_SECONDS = 2 * ONE_FRAME_SECONDS


def source_of(name: str) -> Path:
    return getattr(songs(), name)  # type: ignore[no-any-return]


@requires_ffmpeg
class TestWhereTheSliceBegins:
    @pytest.mark.parametrize("name", SOURCES)
    def test_the_sound_starts_at_the_second_asked_for(self, cutter: MediaCutter, name: str) -> None:
        # 1.9 to 4.4: a tenth of silence, then the tone of the 2nd to the 4th second, then silence.
        made = cutter.cut_slice(source_of(name), 1.9, 4.4)

        heard = listen(made.path)
        assert heard.first_loud == pytest.approx(TONE_FROM - 1.9, abs=LOSSY_SLACK_SECONDS)
        assert heard.last_loud == pytest.approx(TONE_TO - 1.9, abs=LOSSY_SLACK_SECONDS)

    def test_a_wav_is_cut_to_the_sample(self, cutter: MediaCutter) -> None:
        made = cutter.cut_slice(songs().wav, 1.9, 4.4)

        heard = listen(made.path)
        assert heard.first_loud == pytest.approx(0.1, abs=0.002)
        assert heard.last_loud == pytest.approx(2.1, abs=0.002)

    def test_a_slice_that_starts_with_the_song_has_its_first_second(
        self, cutter: MediaCutter
    ) -> None:
        made = cutter.cut_slice(songs().wav, 0, 3)

        assert listen(made.path).first_loud == pytest.approx(TONE_FROM, abs=0.002)

    def test_a_slice_that_starts_late_holds_only_what_follows(self, cutter: MediaCutter) -> None:
        made = cutter.cut_slice(songs().wav, 3.5, 6.0)

        heard = listen(made.path)
        assert heard.first_loud == pytest.approx(0.0, abs=0.002)
        assert heard.last_loud == pytest.approx(TONE_TO - 3.5, abs=0.002)


@requires_ffmpeg
class TestHowLongTheSliceIs:
    @pytest.mark.parametrize("name", SOURCES)
    @pytest.mark.parametrize(
        ("start", "end"), [(0.0, 3.0), (2.5, 6.25), (5.0, 8.0), (7.0, 8.0), (1.25, 2.0)]
    )
    def test_the_length_is_the_difference_to_within_one_audio_frame(
        self, cutter: MediaCutter, name: str, start: float, end: float
    ) -> None:
        made = cutter.cut_slice(source_of(name), start, end)

        assert listen(made.path).seconds == pytest.approx(end - start, abs=ONE_FRAME_SECONDS)

    def test_a_slice_a_hair_past_the_end_is_cut_to_what_the_song_has(
        self, cutter: MediaCutter
    ) -> None:
        made = cutter.cut_slice(songs().wav, 6.0, 8.04)

        assert listen(made.path).seconds == pytest.approx(2.0, abs=ONE_FRAME_SECONDS)


@requires_ffmpeg
class TestWhatTheSliceIs:
    @pytest.mark.parametrize(
        ("name", "rate", "channels"), [("wav", RATE, 2), ("mp3", RATE, 2), ("mono", 44_100, 1)]
    )
    def test_it_is_16_bit_sound_at_the_rate_and_channels_of_the_source(
        self, cutter: MediaCutter, name: str, rate: int, channels: int
    ) -> None:
        made = cutter.cut_slice(source_of(name), 0.5, 2.5)

        heard = listen(made.path)
        assert (heard.rate, heard.channels, heard.bits) == (rate, channels, 16)
        assert made.path.suffix == ".wav"

    def test_the_sound_of_a_video_is_cut_and_its_picture_is_left(self, cutter: MediaCutter) -> None:
        made = cutter.cut_slice(songs().video, 1.0, 3.0)

        found = inspect_file(made.path, SubprocessRunner())
        assert (found.probe.has_video, found.probe.has_audio) == (False, True)
        assert found.probe.audio_codec == "pcm_s16le"


@requires_ffmpeg
class TestNothingOfTheSourceTravels:
    @pytest.mark.parametrize("name", ["tagged_wav", "tagged_mp3"])
    def test_no_tag_and_no_place_goes_into_the_slice(self, cutter: MediaCutter, name: str) -> None:
        source = source_of(name)
        assert SECRET in "".join(map(str, tags_of(source).values()))

        made = cutter.cut_slice(source, 1.0, 3.0)

        assert tags_of(made.path) == {}
        assert inspect_file(made.path, SubprocessRunner()).location_tags == ()
        content = made.path.read_bytes()
        assert not any(word.encode() in content for word in (SECRET, "Secret Artist", PLACE))

    def test_the_source_is_left_as_it_was(self, cutter: MediaCutter) -> None:
        source = source_of("tagged_wav")
        before = sha256_of(source)

        cutter.cut_slice(source, 1.0, 3.0)

        assert sha256_of(source) == before


@requires_ffmpeg
class TestTheFileThatIsMade:
    def test_it_lies_in_the_folder_it_is_given_under_a_name_of_the_source_and_the_window(
        self, cutter: MediaCutter, folder: Path
    ) -> None:
        source = songs().wav

        made = cutter.cut_slice(source, 1.5, 3.25)

        digest = sha256_of(source)[0]
        assert made.path == folder / f"slice-{digest[:12]}-1.5-3.25.wav"
        assert files_in(folder) == [made.path.name]

    def test_the_same_inputs_make_the_same_name_and_the_same_bytes(
        self, cutter: MediaCutter
    ) -> None:
        first = cutter.cut_slice(songs().wav, 2, 4)
        again = cutter.cut_slice(songs().wav, 2.0, 4.000)

        assert again.path == first.path
        assert again.record == first.record

    def test_another_window_or_another_song_is_another_file(self, cutter: MediaCutter) -> None:
        names = {
            cutter.cut_slice(songs().wav, 1, 3).path,
            cutter.cut_slice(songs().wav, 1, 3.5).path,
            cutter.cut_slice(songs().wav, 1.5, 3).path,
            cutter.cut_slice(songs().mp3, 1, 3).path,
        }

        assert len(names) == 4

    def test_the_record_names_the_source_the_window_and_the_bytes_that_were_made(
        self, cutter: MediaCutter
    ) -> None:
        source = songs().wav

        made = cutter.cut_slice(source, 1.5, 3.25)

        digest, size = sha256_of(made.path)
        assert made.record.sha256 == digest
        assert made.record.size == size
        assert made.record.origin == SliceOrigin(str(source), 1.5, 3.25, sha256_of(source)[0])
        assert made.notes == ()

    def test_a_relative_path_is_made_absolute_before_it_is_recorded(
        self, cutter: MediaCutter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = songs().wav
        monkeypatch.chdir(source.parent)

        made = cutter.cut_slice(Path(source.name), 1, 3)

        assert made.record.origin == SliceOrigin(str(source), 1.0, 3.0, sha256_of(source)[0])


@requires_ffmpeg
class TestWhatIsRefused:
    def test_a_source_that_is_not_there(self, cutter: MediaCutter, tmp_path: Path) -> None:
        gone = tmp_path / "gone.wav"

        with pytest.raises(CutError) as caught:
            cutter.cut_slice(gone, 0, 3)

        assert str(caught.value) == f"{gone} does not exist"

    def test_a_folder_is_no_source(self, cutter: MediaCutter, tmp_path: Path) -> None:
        with pytest.raises(CutError, match=f"{tmp_path} is not a regular file"):
            cutter.cut_slice(tmp_path, 0, 3)

    def test_an_empty_file_is_no_source(self, cutter: MediaCutter, tmp_path: Path) -> None:
        empty = tmp_path / "empty.wav"
        empty.write_bytes(b"")

        with pytest.raises(CutError, match=f"{empty} is empty"):
            cutter.cut_slice(empty, 0, 3)

    @pytest.mark.parametrize("silent", ["silent_clip", "picture"])
    def test_a_source_with_no_sound(self, cutter: MediaCutter, silent: str) -> None:
        source = getattr(media(), silent)

        with pytest.raises(CutError) as caught:
            cutter.cut_slice(source, 0, 1)

        assert str(caught.value) == f"{source} holds no sound, so no slice can be cut from it"

    def test_a_file_that_is_no_media(self, cutter: MediaCutter, tmp_path: Path) -> None:
        notes = tmp_path / "notes.wav"
        notes.write_text("not a song", encoding="utf-8")

        with pytest.raises(FalError, match=r"ffprobe cannot read 'notes\.wav'"):
            cutter.cut_slice(notes, 0, 3)

    @pytest.mark.parametrize(("start", "end"), [(6.0, 9.0), (0.0, 8.06), (20.0, 25.0)])
    def test_a_slice_past_the_end_of_the_source(
        self, cutter: MediaCutter, start: float, end: float
    ) -> None:
        source = songs().wav

        with pytest.raises(CutError) as caught:
            cutter.cut_slice(source, start, end)

        message = f"the slice ends at {end:g} s and {source} lasts only 8.00 s"
        assert str(caught.value) == message

    def test_a_refused_slice_leaves_no_file_behind(self, cutter: MediaCutter, folder: Path) -> None:
        with pytest.raises(CutError):
            cutter.cut_slice(songs().wav, 6.0, 9.0)

        assert files_in(folder) == []

    @pytest.mark.parametrize(
        ("start", "end", "message"),
        [
            (3, 3, r"^end must be after start, got 3 to 3"),
            (4, 3, r"^end must be after start, got 4 to 3"),
            (-1, 3, r"^start must be a number, 0 or more"),
            (float("nan"), 3, r"^start must be a number, 0 or more"),
            (0, 0, r"^end must be a positive number"),
            (0, float("inf"), r"^end must be a positive number"),
            (0, "3", r"^end must be a positive number"),
            (True, 3, r"^start must be a number, 0 or more"),
        ],
    )
    def test_a_window_that_is_no_window(
        self, cutter: MediaCutter, start: object, end: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            cutter.cut_slice(songs().wav, start, end)  # type: ignore[arg-type]

    def test_a_path_that_is_a_text(self, cutter: MediaCutter) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path"):
            cutter.cut_slice(str(songs().wav), 0, 3)  # type: ignore[arg-type]


@requires_ffmpeg
class TestTheTimeLimits:
    def test_every_call_of_ffprobe_and_ffmpeg_has_a_time_limit_of_its_own(
        self, cutter: MediaCutter, runner: RecordingRunner
    ) -> None:
        cutter.cut_slice(songs().wav, 1, 3)

        assert sorted(runner.calls) == sorted(
            [
                ("ffprobe", PROBE_TIMEOUT_SECONDS),
                ("ffmpeg", CUT_TIMEOUT_SECONDS),
                ("ffprobe", PROBE_TIMEOUT_SECONDS),
            ]
        )


class TestACutThatGoesWrong:
    @pytest.fixture
    def source(self, tmp_path: Path) -> Path:
        path = tmp_path / "song.wav"
        path.write_bytes(b"the bytes of a song")
        return path

    def test_ffmpeg_that_fails_is_told_with_its_own_words_and_leaves_no_file(
        self, source: Path, folder: Path
    ) -> None:
        tools = ScriptedTools(
            a_sound_of(8), ffmpeg=probed("", 1, "Invalid data found when processing input")
        )

        with pytest.raises(CutError) as caught:
            MediaCutter(tools, folder).cut_slice(source, 1, 3)

        assert str(caught.value) == (
            f"the slice 1 to 3 s of {source} cannot be made: "
            "ffmpeg failed: Invalid data found when processing input"
        )
        assert files_in(folder) == []

    def test_a_slice_that_comes_out_shorter_than_asked_is_refused(
        self, source: Path, folder: Path
    ) -> None:
        tools = ScriptedTools(a_sound_of(8), a_sound_of(1))

        with pytest.raises(CutError) as caught:
            MediaCutter(tools, folder).cut_slice(source, 1, 3)

        assert str(caught.value) == (
            f"the slice 1 to 3 s of {source} came out 1.00 s long, "
            "more than 0.05 s from the length asked for"
        )
        assert files_in(folder) == []

    def test_a_slice_one_audio_frame_off_is_still_good(self, source: Path, folder: Path) -> None:
        tools = ScriptedTools(a_sound_of(8), a_sound_of(2 - ONE_FRAME_SECONDS))

        made = MediaCutter(tools, folder).cut_slice(source, 1, 3)

        assert made.path.parent == folder

    def test_ffmpeg_is_asked_for_a_plain_wav_of_the_window_with_no_tags(
        self, source: Path, folder: Path
    ) -> None:
        tools = ScriptedTools(a_sound_of(8), a_sound_of(2))

        MediaCutter(tools, folder).cut_slice(source, 1.5, 3.5)

        (args,) = tools.ffmpeg_args
        assert args[args.index("-ss") : args.index("-i") + 2] == (
            "-ss",
            "1.5",
            "-t",
            "2",
            "-i",
            str(source),
        )
        assert "-vn" in args
        assert args[args.index("-map_metadata") + 1] == "-1"
        assert args[args.index("-c:a") + 1] == "pcm_s16le"
