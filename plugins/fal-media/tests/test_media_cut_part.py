"""A part of a request's output: what it is, what it is named and records, what is refused."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_cut_docs import ScriptedTools, fetched, files_in
from fal_cut_docs import cutter as cutter  # the fixtures
from fal_cut_docs import folder as folder
from fal_cut_docs import runner as runner
from fal_fetch_docs import media, probed, requires_ffmpeg
from fal_media_check_docs import a_sound_of
from fal_slice_docs import ONE_FRAME_SECONDS, RecordingRunner, songs
from falkit.config import CUT_TIMEOUT_SECONDS, PROBE_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.media_cut import CutError, MediaCutter
from falkit.media_files import sha256_of
from falkit.media_links import FetchedSource
from falkit.upload_records import PartOrigin


def source_of(name: str) -> FetchedSource:
    return fetched(getattr(songs(), name))


@requires_ffmpeg
class TestAPartIsCutLikeASlice:
    # A part and a slice share one cut, so the slice tests hold the cases on the sound itself;
    # the bytes here and the ffmpeg arguments in TestACutThatGoesWrong pin that sameness.
    @pytest.mark.parametrize("name", ["wav", "mp3", "video"])
    def test_it_is_the_same_bytes_as_a_slice_of_the_same_file_and_window(
        self, cutter: MediaCutter, name: str
    ) -> None:
        source = getattr(songs(), name)

        part = cutter.cut_part(fetched(source), "voice", 1.5, 3.5)
        slice_ = cutter.cut_slice(source, 1.5, 3.5)

        assert part.record.sha256 == slice_.record.sha256

    def test_the_fetched_file_is_left_as_it_was(self, cutter: MediaCutter) -> None:
        source = source_of("tagged_wav")

        cutter.cut_part(source, "voice", 1.0, 3.0)

        assert sha256_of(Path(source.path)) == (source.sha256, Path(source.path).stat().st_size)


@requires_ffmpeg
class TestTheFileThatIsMade:
    def test_it_lies_in_the_folder_it_is_given_under_a_name_of_the_fetched_file_and_the_window(
        self, cutter: MediaCutter, folder: Path
    ) -> None:
        source = source_of("wav")

        made = cutter.cut_part(source, "voice", 1.5, 3.25)

        assert made.path == folder / f"part-{source.sha256[:12]}-1.5-3.25.wav"
        assert files_in(folder) == [made.path.name]

    def test_the_same_inputs_make_the_same_name_and_the_same_bytes(
        self, cutter: MediaCutter
    ) -> None:
        first = cutter.cut_part(source_of("wav"), "voice", 2, 4)
        again = cutter.cut_part(source_of("wav"), "voice", 2.0, 4.000)

        assert again.path == first.path
        assert again.record == first.record

    def test_another_window_or_another_output_is_another_file(self, cutter: MediaCutter) -> None:
        names = {
            cutter.cut_part(source_of("wav"), "voice", 1, 3).path,
            cutter.cut_part(source_of("wav"), "voice", 1, 3.5).path,
            cutter.cut_part(source_of("wav"), "voice", 1.5, 3).path,
            cutter.cut_part(source_of("mp3"), "voice", 1, 3).path,
        }

        assert len(names) == 4

    def test_the_record_names_the_request_the_window_the_fetched_hash_and_the_bytes_made(
        self, cutter: MediaCutter
    ) -> None:
        source = source_of("wav")

        made = cutter.cut_part(source, "voice", 1.5, 3.25)

        digest, size = sha256_of(made.path)
        assert made.record.sha256 == digest
        assert made.record.size == size
        assert made.record.origin == PartOrigin("voice", 1.5, 3.25, source.sha256)
        assert made.notes == ()


@requires_ffmpeg
class TestWhatIsRefused:
    def test_an_output_that_is_not_there_any_more(
        self, cutter: MediaCutter, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone.wav"

        with pytest.raises(CutError) as caught:
            cutter.cut_part(FetchedSource("a" * 64, str(gone)), "voice", 0, 3)

        assert str(caught.value) == f"{gone} does not exist"

    def test_a_file_that_is_not_the_one_that_was_fetched(
        self, cutter: MediaCutter, tmp_path: Path
    ) -> None:
        changed = tmp_path / "voice.wav"
        changed.write_bytes(songs().wav.read_bytes() + b"\0")
        recorded = sha256_of(songs().wav)[0]

        with pytest.raises(CutError) as caught:
            cutter.cut_part(FetchedSource(recorded, str(changed)), "voice", 0, 3)

        assert str(caught.value) == (
            f"the part 0 to 3 s of request voice cannot be cut: {changed} is not the file that "
            f"was fetched (its sha256 is {sha256_of(changed)[0][:12]}, "
            f"the ledger has {recorded[:12]})"
        )

    @pytest.mark.parametrize("silent", ["silent_clip", "picture"])
    def test_an_output_with_no_sound_is_told_with_the_request(
        self, cutter: MediaCutter, silent: str
    ) -> None:
        source = fetched(getattr(media(), silent))

        with pytest.raises(CutError) as caught:
            cutter.cut_part(source, "clip", 0, 1)

        assert str(caught.value) == (
            "the output of request clip holds no sound, so no part can be cut from it"
        )

    def test_a_file_that_is_no_media(self, cutter: MediaCutter, tmp_path: Path) -> None:
        notes = tmp_path / "notes.wav"
        notes.write_text("not a song", encoding="utf-8")

        with pytest.raises(FalError, match=r"ffprobe cannot read 'notes\.wav'"):
            cutter.cut_part(fetched(notes), "voice", 0, 3)

    @pytest.mark.parametrize(("start", "end"), [(6.0, 9.0), (0.0, 8.06), (20.0, 25.0)])
    def test_a_part_past_the_end_of_the_output_names_both_lengths(
        self, cutter: MediaCutter, start: float, end: float
    ) -> None:
        with pytest.raises(CutError) as caught:
            cutter.cut_part(source_of("wav"), "voice", start, end)

        assert str(caught.value) == (
            f"the part ends at {end:g} s and the output of request voice lasts only 8.00 s"
        )

    def test_a_refused_part_leaves_no_file_behind(self, cutter: MediaCutter, folder: Path) -> None:
        with pytest.raises(CutError):
            cutter.cut_part(source_of("wav"), "voice", 6.0, 9.0)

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
            cutter.cut_part(source_of("wav"), "voice", start, end)  # type: ignore[arg-type]

    def test_a_source_that_is_a_path(self, cutter: MediaCutter) -> None:
        with pytest.raises(ValueError, match=r"^source must be a FetchedSource"):
            cutter.cut_part(songs().wav, "voice", 0, 3)  # type: ignore[arg-type]

    @pytest.mark.parametrize("request_id", ["", "  ", None])
    def test_a_request_that_is_no_name(self, cutter: MediaCutter, request_id: object) -> None:
        with pytest.raises(ValueError, match=r"^request must be"):
            cutter.cut_part(source_of("wav"), request_id, 0, 3)  # type: ignore[arg-type]


@requires_ffmpeg
class TestTheTimeLimits:
    def test_every_call_of_ffprobe_and_ffmpeg_has_a_time_limit_of_its_own(
        self, cutter: MediaCutter, runner: RecordingRunner
    ) -> None:
        cutter.cut_part(source_of("wav"), "voice", 1, 3)

        assert sorted(runner.calls) == sorted(
            [
                ("ffprobe", PROBE_TIMEOUT_SECONDS),
                ("ffmpeg", CUT_TIMEOUT_SECONDS),
                ("ffprobe", PROBE_TIMEOUT_SECONDS),
            ]
        )


class TestACutThatGoesWrong:
    @pytest.fixture
    def source(self, tmp_path: Path) -> FetchedSource:
        path = tmp_path / "voice.wav"
        path.write_bytes(b"the bytes of a voice line")
        return fetched(path)

    def test_ffmpeg_that_fails_is_told_with_its_own_words_and_leaves_no_file(
        self, source: FetchedSource, folder: Path
    ) -> None:
        tools = ScriptedTools(
            a_sound_of(8),
            ffmpeg=probed("", 1, "Invalid data found when processing input"),
        )

        with pytest.raises(CutError) as caught:
            MediaCutter(tools, folder).cut_part(source, "voice", 1, 3)

        assert str(caught.value) == (
            "the part 1 to 3 s of request voice cannot be made: "
            "ffmpeg failed: Invalid data found when processing input"
        )
        assert files_in(folder) == []

    def test_a_part_that_comes_out_shorter_than_asked_is_refused(
        self, source: FetchedSource, folder: Path
    ) -> None:
        tools = ScriptedTools(a_sound_of(8), a_sound_of(1))

        with pytest.raises(CutError) as caught:
            MediaCutter(tools, folder).cut_part(source, "voice", 1, 3)

        assert str(caught.value) == (
            "the part 1 to 3 s of request voice came out 1.00 s long, "
            "more than 0.05 s from the length asked for"
        )
        assert files_in(folder) == []

    def test_a_part_one_audio_frame_off_is_still_good(
        self, source: FetchedSource, folder: Path
    ) -> None:
        tools = ScriptedTools(a_sound_of(8), a_sound_of(2 - ONE_FRAME_SECONDS))

        made = MediaCutter(tools, folder).cut_part(source, "voice", 1, 3)

        assert made.path.parent == folder

    def test_ffmpeg_is_asked_for_the_same_plain_wav_as_for_a_slice(
        self, source: FetchedSource, folder: Path
    ) -> None:
        for_part = ScriptedTools(a_sound_of(8), a_sound_of(2))
        for_slice = ScriptedTools(a_sound_of(8), a_sound_of(2))

        MediaCutter(for_part, folder).cut_part(source, "voice", 1.5, 3.5)
        MediaCutter(for_slice, folder).cut_slice(Path(source.path), 1.5, 3.5)

        (args,) = for_part.ffmpeg_args
        (slice_args,) = for_slice.ffmpeg_args
        # Only the scratch file at the end differs between two cuts.
        assert args[:-1] == slice_args[:-1]
        assert args[args.index("-ss") : args.index("-i") + 2] == (
            *("-ss", "1.5", "-t", "2", "-i", source.path),
        )
        assert "-vn" in args
        assert args[args.index("-map_metadata") + 1] == "-1"
        assert args[args.index("-map_chapters") + 1] == "-1"
        assert args[args.index("-fflags") + 1] == "+bitexact"
        assert args[args.index("-c:a") + 1] == "pcm_s16le"

    def test_a_relative_path_of_the_ledger_is_made_absolute_before_it_is_cut(
        self, source: FetchedSource, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(Path(source.path).parent)
        tools = ScriptedTools(a_sound_of(8), a_sound_of(2))
        relative = FetchedSource(source.sha256, Path(source.path).name)

        made = MediaCutter(tools, folder).cut_part(relative, "voice", 1, 3)

        (args,) = tools.ffmpeg_args
        assert args[args.index("-i") + 1] == str(Path.cwd() / "voice.wav")
        assert made.record.origin == PartOrigin("voice", 1.0, 3.0, source.sha256)
