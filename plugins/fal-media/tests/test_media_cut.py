"""The cutter: the last seconds of a fetched video, and clean copies of local media."""

from __future__ import annotations

import hashlib
import stat
from pathlib import Path

import pytest
from fal_cut_docs import MADE, ScriptedTools, a_sound, a_video, a_video_at, files_in
from fal_cut_docs import folder as folder  # the fixture
from fal_exif_docs import LATITUDE, LONGITUDE, ExifSpec, chunk, exif_segment, jpeg, png, png_chunks
from fal_fetch_docs import probe_document, probed, video_stream
from fal_media_check_docs import A_CLIP, A_PICTURE, TEXT_AS_PICTURE, UNREADABLE
from fal_plan_docs import MakeFile
from falkit.config import CUT_TIMEOUT_SECONDS
from falkit.fetch_probe import ProbeError
from falkit.fetch_process import ProcessResult, ToolError, ToolMissingError
from falkit.media_cut import CutError, MediaCutter
from falkit.media_exif import carries_position, picture_format
from falkit.media_files import sha256_of
from falkit.media_links import FetchedSource
from falkit.upload_records import FileOrigin, PreparedRecord, TailOrigin

PLACED = ExifSpec(gps=(LATITUDE, LONGITUDE), orientation=1)
MADE_SHA = hashlib.sha256(MADE).hexdigest()
FILTER = "scale='if(gt(iw,ih),min(iw,1280),-2)':'if(gt(iw,ih),-2,min(ih,1280))',format=yuv420p"
LIMIT = 90_000_000


@pytest.fixture
def fetched(make_file: MakeFile) -> FetchedSource:
    path = make_file("fetched/clip.mp4", "a fetched video")
    return FetchedSource(sha256_of(path)[0], str(path))


def cutter_of(folder: Path, tools: ScriptedTools, max_bytes: int = LIMIT) -> MediaCutter:
    return MediaCutter(tools, folder, max_bytes)


def cut(folder: Path, source: FetchedSource, tools: ScriptedTools, seconds: float = 2) -> Path:
    return cutter_of(folder, tools).cut_tail(source, "clip", seconds).path


class TestCuttingATail:
    def test_the_cut_lies_in_the_folder_it_is_given_under_a_name_of_its_source_and_its_seconds(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        made = cut(folder, fetched, ScriptedTools(a_video(4.0), a_video(2.0)))

        assert made == folder / f"tail-{fetched.sha256[:12]}-2s.mp4"
        assert made.read_bytes() == MADE

    def test_the_record_holds_the_hash_of_the_made_bytes_and_the_source_they_came_from(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0), a_video(2.0))

        made = cutter_of(folder, tools).cut_tail(fetched, "clip", 2)

        origin = TailOrigin("clip", 2.0, fetched.sha256)
        assert made.record == PreparedRecord(MADE_SHA, len(MADE), str(made.path), origin)
        assert made.notes == ()

    def test_the_source_is_looked_at_first_and_the_made_file_after_it(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0), a_video(2.0))

        cut(folder, fetched, tools)

        first, second = tools.probed
        assert first == "clip.mp4"
        assert second.startswith(".cut-")

    def test_ffmpeg_is_asked_for_the_tail_with_flags_that_give_the_same_bytes_every_time(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0), a_video(2.5))

        cut(folder, fetched, tools, 2.5)

        *command, out = tools.ffmpeg_args[0]
        assert command == [
            *("ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file"),
            *("-sseof", "-2.5", "-i", fetched.path),
            *("-an", "-vf", FILTER, "-c:v", "libx264", "-preset", "veryfast"),
            *("-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact"),
            *("-flags:v", "+bitexact", "-threads", "1", "-movflags", "+faststart", "-f", "mp4"),
        ]
        assert (Path(out).parent, Path(out).suffix) == (folder, ".mp4")

    def test_ffmpeg_runs_under_the_time_limit_of_cuts(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0), a_video(2.0))

        cut(folder, fetched, tools)

        limits = [limit for args, limit in tools.calls if args[0] == "ffmpeg"]
        assert limits == [CUT_TIMEOUT_SECONDS]

    @pytest.mark.parametrize(
        ("seconds", "text"),
        [(3, "3"), (3.0, "3"), (2.5, "2.5"), (0.25, "0.25"), (12.125, "12.125"), (30.2, "30.2")],
    )
    def test_the_seconds_in_the_name_have_no_trailing_zeros(
        self, folder: Path, fetched: FetchedSource, seconds: float, text: str
    ) -> None:
        made = cut(folder, fetched, ScriptedTools(a_video(60.0), a_video(seconds)), seconds)

        assert made.name == f"tail-{fetched.sha256[:12]}-{text}s.mp4"

    def test_the_same_tail_cut_twice_is_one_file(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0), a_video(2.0), a_video(4.0), a_video(2.0))

        first = cut(folder, fetched, tools)
        second = cut(folder, fetched, tools)

        assert first == second
        assert files_in(folder) == [first.name]

    def test_other_seconds_or_another_source_are_other_files(
        self, folder: Path, fetched: FetchedSource, make_file: MakeFile
    ) -> None:
        other_path = make_file("fetched/other.mp4", "another fetched video")
        other = FetchedSource(sha256_of(other_path)[0], str(other_path))
        tools = ScriptedTools(*[a_video(4.0), a_video(2.0)] * 2, a_video(4.0), a_video(3.0))

        cuts = {
            cut(folder, fetched, tools),
            cut(folder, other, tools),
            cut(folder, fetched, tools, 3),
        }

        assert len(cuts) == 3

    @pytest.mark.usefixtures("open_umask")
    def test_the_folder_and_the_file_are_private_to_the_user(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        made = cut(folder, fetched, ScriptedTools(a_video(4.0), a_video(2.0)))

        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE(made.stat().st_mode) == 0o600

    @pytest.mark.parametrize("made_seconds", [2.5, 2.0, 1.5])
    def test_a_cut_may_be_half_a_second_off_the_length_asked_for(
        self, folder: Path, fetched: FetchedSource, made_seconds: float
    ) -> None:
        cut(folder, fetched, ScriptedTools(a_video(4.0), a_video(made_seconds)))

        assert len(files_in(folder)) == 1

    @pytest.mark.parametrize("made_seconds", [2.6, 1.4, 4.0])
    def test_a_cut_further_off_is_refused_and_leaves_nothing(
        self, folder: Path, fetched: FetchedSource, made_seconds: float
    ) -> None:
        with pytest.raises(CutError, match=rf"came out {made_seconds:.2f} s long"):
            cut(folder, fetched, ScriptedTools(a_video(4.0), a_video(made_seconds)))

        assert files_in(folder) == []

    def test_a_tail_may_ask_for_a_frame_more_than_the_video_says_it_holds(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        made = cut(folder, fetched, ScriptedTools(a_video(4.0), a_video(4.0)), 4.04)

        assert made.name.endswith("-4.04s.mp4")

    def test_a_source_bigger_than_the_largest_upload_is_cut_all_the_same(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        big = make_file("fetched/big.mp4", "x" * 30)
        source = FetchedSource(sha256_of(big)[0], str(big))
        cutter = cutter_of(folder, ScriptedTools(a_video(4.0), a_video(2.0)), max_bytes=25)

        made = cutter.cut_tail(source, "clip", 2)

        assert made.record.size == len(MADE)

    def test_a_tail_longer_than_the_video_is_refused_before_ffmpeg_starts(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        tools = ScriptedTools(a_video(4.0))

        with pytest.raises(
            CutError, match=r"the last 4.06 s of request clip cannot be cut: .*lasts 4.00 s"
        ):
            cut(folder, fetched, tools, 4.06)

        assert tools.ffmpeg_args == []


CANNOT_BE_MADE = [
    pytest.param(
        ScriptedTools(A_PICTURE), r"is no video that has a length", id="source is a picture"
    ),
    pytest.param(
        ScriptedTools(a_sound()), r"is no video that has a length", id="source is a sound"
    ),
    pytest.param(ScriptedTools(a_video(1.0)), r"lasts 1.00 s", id="source is shorter"),
    pytest.param(
        ScriptedTools(a_video(), ffmpeg=ProcessResult(1, "", "Invalid data found\nin the file")),
        r"ffmpeg failed: Invalid data found in the file",
        id="ffmpeg fails",
    ),
    pytest.param(
        ScriptedTools(a_video(), ffmpeg=ProcessResult(1, "", "")),
        r"ffmpeg failed: exit status 1",
        id="ffmpeg fails silently",
    ),
    pytest.param(ScriptedTools(a_video(), made=b""), r"the made file is empty", id="nothing made"),
    pytest.param(
        ScriptedTools(a_video(), A_PICTURE),
        r"the made file is a picture, not a video",
        id="made file is a picture",
    ),
    pytest.param(
        ScriptedTools(a_video(), TEXT_AS_PICTURE),
        r"the made file cannot be decoded: its picture has no size",
        id="made file does not decode",
    ),
    pytest.param(
        ScriptedTools(a_video(), a_video_at()),
        r"the made file still carries a location \(the tag location\)",
        id="made file names a place",
    ),
]


class TestATailThatCannotBeCut:
    @pytest.mark.parametrize(("tools", "why"), CANNOT_BE_MADE)
    def test_it_is_refused_with_the_reason_and_nothing_is_left_in_the_folder(
        self, folder: Path, fetched: FetchedSource, tools: ScriptedTools, why: str
    ) -> None:
        with pytest.raises(CutError, match=why):
            cut(folder, fetched, tools)

        assert files_in(folder) == []

    def test_a_source_that_is_gone_is_named(self, folder: Path, fetched: FetchedSource) -> None:
        Path(fetched.path).unlink()

        with pytest.raises(CutError, match=r"does not exist"):
            cut(folder, fetched, ScriptedTools())

    def test_a_source_that_is_a_folder_is_not_a_file_to_cut(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        directory = FetchedSource(fetched.sha256, str(Path(fetched.path).parent))

        with pytest.raises(CutError, match=r"is not a regular file"):
            cut(folder, directory, ScriptedTools())

    def test_a_source_that_is_not_the_file_that_was_fetched_is_not_cut(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        Path(fetched.path).write_text("another file under the same name", encoding="utf-8")
        tools = ScriptedTools()

        with pytest.raises(CutError, match=r"is not the file that was fetched \(its sha256 is "):
            cut(folder, fetched, tools)

        assert tools.calls == []

    def test_a_source_that_ffprobe_cannot_read_ends_as_a_probe_error(
        self, folder: Path, fetched: FetchedSource
    ) -> None:
        with pytest.raises(ProbeError, match=r"ffprobe cannot read 'clip.mp4'"):
            cut(folder, fetched, ScriptedTools(UNREADABLE))

    @pytest.mark.parametrize(
        "failure",
        [
            ToolError("ffmpeg did not finish within 120 s"),
            ToolMissingError("ffmpeg is not installed"),
        ],
        ids=["timeout", "not installed"],
    )
    def test_a_tool_that_cannot_run_ends_as_its_own_error_and_leaves_nothing(
        self, folder: Path, fetched: FetchedSource, failure: ToolError
    ) -> None:
        with pytest.raises(type(failure)):
            cut(folder, fetched, ScriptedTools(a_video(), ffmpeg=failure))

        assert files_in(folder) == []


class TestWhatCutTailIsGiven:
    @pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), "3", None, True])
    def test_the_seconds_must_be_a_positive_number(
        self, folder: Path, fetched: FetchedSource, seconds: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^seconds must be a positive number"):
            cutter_of(folder, ScriptedTools()).cut_tail(fetched, "clip", seconds)  # type: ignore[arg-type]

    @pytest.mark.parametrize("request_id", ["", "  ", None, 3])
    def test_the_request_must_be_a_text(
        self, folder: Path, fetched: FetchedSource, request_id: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^request must be a non-empty text"):
            cutter_of(folder, ScriptedTools()).cut_tail(fetched, request_id, 2)  # type: ignore[arg-type]

    def test_the_source_must_be_a_fetched_source(self, folder: Path) -> None:
        with pytest.raises(ValueError, match=r"^source must be a FetchedSource"):
            cutter_of(folder, ScriptedTools()).cut_tail("clip.mp4", "clip", 2)  # type: ignore[arg-type]

    def test_the_cutter_needs_a_folder_and_a_size_limit_to_work_with(self) -> None:
        with pytest.raises(ValueError, match=r"^folder must be a Path"):
            MediaCutter(ScriptedTools(), "media", LIMIT)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"^max_bytes must be a whole number"):
            MediaCutter(ScriptedTools(), Path("media"), 0)


class TestCleaningAPicture:
    def test_a_jpeg_with_a_position_goes_up_as_a_copy_without_it(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        photo = make_file("shots/photo.jpg", jpeg(exif_segment(PLACED.block())))
        original, digest = photo.read_bytes(), sha256_of(photo)[0]
        tools = ScriptedTools(A_PICTURE, A_PICTURE)

        copy = cutter_of(folder, tools).clean_copy(photo)

        assert carries_position(original)
        assert not carries_position(copy.path.read_bytes())
        assert photo.read_bytes() == original
        assert copy.path == folder / f"file-{digest[:12]}.jpg"
        assert tools.ffmpeg_args == []

    def test_the_record_holds_the_hash_of_the_copy_and_the_file_it_was_made_from(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        photo = make_file("shots/photo.jpg", jpeg(exif_segment(PLACED.block())))

        copy = cutter_of(folder, ScriptedTools(A_PICTURE, A_PICTURE)).clean_copy(photo)

        digest, size = sha256_of(copy.path)
        origin = FileOrigin(str(photo), sha256_of(photo)[0])
        assert copy.record == PreparedRecord(digest, size, str(copy.path), origin)
        assert digest != origin.source_sha256

    def test_a_png_loses_its_text_and_keeps_what_a_decoder_needs(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        text = chunk(b"tEXt", b"Comment\x00where I was")
        plate = make_file("plate.png", png(text, chunk(b"tIME", bytes(7))))

        copy = cutter_of(folder, ScriptedTools(A_PICTURE, A_PICTURE)).clean_copy(plate)

        kinds = [kind for kind, _ in png_chunks(copy.path.read_bytes())]
        assert (kinds, copy.path.suffix) == ([b"IHDR", b"IDAT", b"IEND"], ".png")

    def test_a_picture_is_known_by_its_bytes_and_not_by_its_name(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        photo = make_file("shots/photo.dat", jpeg(exif_segment(PLACED.block())))

        copy = cutter_of(folder, ScriptedTools(A_PICTURE, A_PICTURE)).clean_copy(photo)

        assert (copy.path.suffix, picture_format(copy.path.read_bytes())) == (".jpg", "jpeg")

    def test_a_picture_whose_structure_breaks_off_cannot_be_cleaned(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        broken = make_file("broken.jpg", b"\xff\xd8\xff\xe1\xff\xff" + bytes(10))
        tools = ScriptedTools(A_PICTURE)

        with pytest.raises(CutError, match=r"cannot be cleaned of its metadata"):
            cutter_of(folder, tools).clean_copy(broken)

        assert files_in(folder) == []

    def test_a_picture_the_cleaner_does_not_know_is_not_sent_unclean(
        self, folder: Path, make_file: MakeFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        photo = make_file("photo.jpg", jpeg(exif_segment(PLACED.block())))
        monkeypatch.setattr("falkit.media_cut.strip_metadata", lambda data: None)

        with pytest.raises(CutError, match=r"is not a JPEG or a PNG that can be cleaned"):
            cutter_of(folder, ScriptedTools(A_PICTURE)).clean_copy(photo)

        assert files_in(folder) == []

    def test_the_same_picture_under_two_paths_is_one_copy(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        content = jpeg(exif_segment(PLACED.block()))
        one, other = make_file("one/a.jpg", content), make_file("two/b.jpg", content)
        cutter = cutter_of(folder, ScriptedTools(*[A_PICTURE] * 4))

        first, second = cutter.clean_copy(one), cutter.clean_copy(other)

        assert first.path == second.path
        assert files_in(folder) == [first.path.name]
        assert first.record.origin != second.record.origin

    @pytest.mark.usefixtures("open_umask")
    def test_the_folder_and_the_copy_are_private_to_the_user(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        photo = make_file("photo.jpg", jpeg())

        copy = cutter_of(folder, ScriptedTools(A_PICTURE, A_PICTURE)).clean_copy(photo)

        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE(copy.path.stat().st_mode) == 0o600


CONTAINERS = [
    pytest.param(name, probe, id=name)
    for name, probe in [
        *((f"clip{suffix}", A_CLIP) for suffix in (".mp4", ".m4v", ".mov", ".webm", ".mkv")),
        *((f"tone{suffix}", a_sound()) for suffix in (".mp3", ".wav", ".m4a", ".aac")),
        *((f"tone{suffix}", a_sound()) for suffix in (".flac", ".ogg", ".opus")),
    ]
]


class TestCleaningAVideoOrASound:
    @pytest.mark.parametrize(("name", "probe"), CONTAINERS)
    def test_it_is_copied_stream_by_stream_without_tags_into_a_file_of_the_same_kind(
        self, folder: Path, make_file: MakeFile, name: str, probe: ProcessResult
    ) -> None:
        source = make_file(f"shots/{name}", "a located file")
        tools = ScriptedTools(probe, probe)

        copy = cutter_of(folder, tools).clean_copy(source)

        *command, out = tools.ffmpeg_args[0]
        assert command == [
            *("ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file"),
            *("-i", str(source), "-map", "0:V?", "-map", "0:a?"),
            *("-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact", "-c", "copy"),
        ]
        assert Path(out).suffix == source.suffix
        digest = sha256_of(source)[0]
        assert copy.path == folder / f"file-{digest[:12]}{source.suffix}"
        assert copy.path.read_bytes() == MADE

    def test_a_capital_suffix_is_written_small(self, folder: Path, make_file: MakeFile) -> None:
        source = make_file("CLIP.MP4", "a located file")

        copy = cutter_of(folder, ScriptedTools(A_CLIP, A_CLIP)).clean_copy(source)

        assert copy.path.suffix == ".mp4"

    def test_the_record_holds_the_hash_of_the_copy_and_the_file_it_was_made_from(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("clip.mp4", "a located file")

        copy = cutter_of(folder, ScriptedTools(A_CLIP, A_CLIP)).clean_copy(source)

        origin = FileOrigin(str(source), sha256_of(source)[0])
        assert copy.record == PreparedRecord(MADE_SHA, len(MADE), str(copy.path), origin)

    def test_a_copy_that_still_names_a_place_is_refused_and_not_kept(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("clip.mp4", "a located file")

        with pytest.raises(CutError, match=r"still carries a location \(the tag location\)"):
            cutter_of(folder, ScriptedTools(A_CLIP, a_video_at())).clean_copy(source)

        assert files_in(folder) == []

    def test_a_copy_of_another_kind_than_the_file_is_refused(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("clip.mp4", "a located file")

        with pytest.raises(CutError, match=r"the made file is a sound, not a video"):
            cutter_of(folder, ScriptedTools(A_CLIP, a_sound())).clean_copy(source)

    def test_ffmpeg_failing_is_named_and_nothing_is_kept(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("clip.mp4", "a located file")
        tools = ScriptedTools(A_CLIP, ffmpeg=ProcessResult(1, "", "moov atom not found"))

        with pytest.raises(CutError, match=r"ffmpeg failed: moov atom not found"):
            cutter_of(folder, tools).clean_copy(source)

        assert files_in(folder) == []


def a_gif_at(place: str | None = None) -> ProcessResult:
    tags = {} if place is None else {"tags": {"location": place}}
    still = video_stream(width=64, height=48, duration="N/A", nb_frames="1")
    return probed(probe_document([still], format_name="gif", duration="N/A", **tags))


class TestAFileOfAKindThatIsNotCleaned:
    @pytest.mark.parametrize("name", ["anim.gif", "photo.webp", "scan.tiff", "plate.bmp", "x.dat"])
    def test_it_goes_up_as_it_is_with_a_note_and_nothing_is_written(
        self, folder: Path, make_file: MakeFile, name: str
    ) -> None:
        source = make_file(f"shots/{name}", "some picture")
        tools = ScriptedTools(a_gif_at())

        found = cutter_of(folder, tools).clean_copy(source)

        digest, size = sha256_of(source)
        origin = FileOrigin(str(source), digest)
        assert found.record == PreparedRecord(digest, size, str(source), origin)
        assert tools.ffmpeg_args == []
        assert not folder.exists()

    def test_the_note_names_the_file_and_says_it_was_not_cleaned(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("anim.gif", "some picture")

        found = cutter_of(folder, ScriptedTools(a_gif_at())).clean_copy(source)

        assert len(found.notes) == 1
        assert "'anim.gif' is sent as it is" in found.notes[0]

    def test_a_video_of_a_kind_with_no_cleaner_goes_up_as_it_is(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("clip.avi", "an old clip")
        tools = ScriptedTools(A_CLIP)

        found = cutter_of(folder, tools).clean_copy(source)

        assert (found.path, tools.ffmpeg_args) == (source, [])

    def test_one_that_names_a_place_is_refused_because_it_cannot_be_cleaned_here(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        source = make_file("anim.gif", "some picture")

        with pytest.raises(CutError, match=r"carries a location \(the tag location\).*not cleaned"):
            cutter_of(folder, ScriptedTools(a_gif_at("+37.3349-122.0090/"))).clean_copy(source)


class TestAFileThatCannotBeMadeReady:
    def test_a_file_that_is_gone_is_named(self, folder: Path, tmp_path: Path) -> None:
        with pytest.raises(CutError, match=r"gone.png does not exist"):
            cutter_of(folder, ScriptedTools()).clean_copy(tmp_path / "gone.png")

    def test_a_folder_is_no_file(self, folder: Path, tmp_path: Path) -> None:
        with pytest.raises(CutError, match=r"is not a regular file"):
            cutter_of(folder, ScriptedTools()).clean_copy(tmp_path)

    def test_an_empty_file_is_refused(self, folder: Path, make_file: MakeFile) -> None:
        with pytest.raises(CutError, match=r"is empty"):
            cutter_of(folder, ScriptedTools()).clean_copy(make_file("empty.png", b""))

    def test_a_file_over_the_limit_is_refused_before_anything_is_run(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        tools = ScriptedTools()

        with pytest.raises(CutError, match=r"is 11 bytes, over the limit of 10 bytes"):
            cutter_of(folder, tools, max_bytes=10).clean_copy(make_file("big.png", bytes(11)))

        assert tools.calls == []

    def test_a_text_file_under_the_name_of_a_picture_is_no_picture(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        notes = make_file("notes.png", "not a picture at all")

        with pytest.raises(
            CutError, match=r"is no picture, video or sound: its picture has no size"
        ):
            cutter_of(folder, ScriptedTools(TEXT_AS_PICTURE)).clean_copy(notes)

        assert files_in(folder) == []

    def test_a_file_that_ffprobe_cannot_read_ends_as_a_probe_error(
        self, folder: Path, make_file: MakeFile
    ) -> None:
        with pytest.raises(ProbeError, match=r"ffprobe cannot read 'noise.mp4'"):
            cutter_of(folder, ScriptedTools(UNREADABLE)).clean_copy(make_file("noise.mp4", "x"))

    def test_the_path_must_be_a_path(self, folder: Path) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path"):
            cutter_of(folder, ScriptedTools()).clean_copy("plate.png")  # type: ignore[arg-type]
