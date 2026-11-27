"""What ffprobe makes of a file: read from scripted output, and from real tiny media."""

from __future__ import annotations

import json
import logging
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_PROBE,
    SOUND_PROBE,
    STILL_PROBE,
    FakeRunner,
    audio_stream,
    media,
    probe_document,
    probed,
    requires_ffmpeg,
    video_stream,
)
from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.fetch_probe import FFPROBE, Inspection, Probe, ProbeError, inspect_file, probe_file
from falkit.fetch_process import SubprocessRunner, ToolMissingError

PATH = Path("/work/out/clip.mp4")


def read(document: str, returncode: int = 0, stderr: str = "") -> Probe:
    return probe_file(PATH, FakeRunner(probed(document, returncode, stderr)))


def inspect(document: str) -> Inspection:
    return inspect_file(PATH, FakeRunner(probed(document)))


class TestCommandLine:
    def test_ffprobe_gets_an_argument_list_that_blocks_every_protocol_but_files(self) -> None:
        runner = FakeRunner(probed(probe_document()))

        probe_file(PATH, runner)

        assert runner.calls == [
            (
                (
                    *[FFPROBE, "-v", "error", "-protocol_whitelist", "file"],
                    *["-print_format", "json", "-show_format", "-show_streams"],
                    *["-i", str(PATH)],
                ),
                PROBE_TIMEOUT_SECONDS,
            )
        ]

    def test_a_path_that_is_not_a_path_object_is_refused_before_anything_runs(self) -> None:
        runner = FakeRunner()

        with pytest.raises(ValueError, match="path must be a Path"):
            probe_file("/work/out/clip.mp4", runner)  # type: ignore[arg-type]

        assert runner.calls == []

    def test_a_missing_tool_is_not_turned_into_a_bad_file(self) -> None:
        with pytest.raises(ToolMissingError):
            probe_file(PATH, FakeRunner(ToolMissingError("ffprobe is not installed")))


class TestReadingStreams:
    def test_a_clip_with_sound_is_read_field_by_field(self) -> None:
        assert read(probe_document()) == CLIP_PROBE

    def test_a_clip_without_sound_has_no_audio_codec(self) -> None:
        probe = read(probe_document([video_stream()]))

        assert (probe.has_video, probe.has_audio, probe.audio_codec) == (True, False, None)

    def test_a_sound_file_has_a_length_and_no_picture(self) -> None:
        probe = read(probe_document([audio_stream(codec_name="mp3")], format_name="mp3"))

        assert (probe.has_video, probe.has_audio, probe.duration_s) == (False, True, 1.0)
        assert (probe.width, probe.height, probe.fps, probe.frames) == (None, None, None, None)
        assert probe.audio_codec == "mp3"

    def test_a_still_picture_has_a_size_and_no_length_or_frame_rate(self) -> None:
        still = video_stream(codec_name="png", r_frame_rate="25/1", avg_frame_rate="25/1")
        del still["duration"], still["nb_frames"]

        probe = read(probe_document([still], format_name="png_pipe", duration=None))

        assert (probe.has_video, probe.has_audio) == (True, False)
        assert (probe.width, probe.height, probe.video_codec) == (128, 72, "png")
        assert (probe.duration_s, probe.fps, probe.frames) == (None, None, None)

    def test_the_cover_art_of_a_sound_file_is_not_a_picture(self) -> None:
        cover = video_stream(codec_name="mjpeg", disposition={"attached_pic": 1})

        probe = read(probe_document([audio_stream(), cover], format_name="mp3"))

        assert (probe.has_video, probe.width, probe.video_codec) == (False, None, None)

    def test_the_first_picture_that_is_not_cover_art_is_the_one_read(self) -> None:
        cover = video_stream(width=500, disposition={"attached_pic": 1})
        second = video_stream(width=999)

        probe = read(probe_document([cover, video_stream(), second]))

        assert probe.width == 128

    def test_the_length_comes_from_the_container_first_then_the_picture_then_the_sound(
        self,
    ) -> None:
        no_container = probe_document(
            [video_stream(duration="2.5"), audio_stream()], duration="N/A"
        )
        only_sound = probe_document(
            [video_stream(duration="N/A"), audio_stream(duration="3.5")], duration="N/A"
        )

        assert read(probe_document(duration="9.0")).duration_s == 9.0
        assert read(no_container).duration_s == 2.5
        assert read(only_sound).duration_s == 3.5

    def test_a_length_of_zero_is_kept_because_the_file_really_is_empty(self) -> None:
        assert read(probe_document(duration="0.000000")).duration_s == 0.0

    def test_the_average_frame_rate_is_used_and_the_base_rate_only_when_it_is_unknown(self) -> None:
        average = video_stream(avg_frame_rate="30000/1001", r_frame_rate="30/1")
        unknown = video_stream(avg_frame_rate="0/0", r_frame_rate="25/1")

        assert read(probe_document([average])).fps == pytest.approx(29.97, abs=0.001)
        assert read(probe_document([unknown])).fps == 25.0

    def test_an_unknown_frame_rate_is_none(self) -> None:
        stream = video_stream(avg_frame_rate="0/0", r_frame_rate="0/0")

        assert read(probe_document([stream])).fps is None

    @pytest.mark.parametrize(
        "value",
        [
            "N/A",
            "",
            "abc",
            None,
            True,
            [],
            {},
            "nan",
            "inf",
            "-5/1",
            "0/1",
            "24/0",
            "24",
            "24/",
            "/24",
        ],
    )
    def test_a_frame_rate_that_is_no_ratio_is_unknown(self, value: object) -> None:
        stream = video_stream(avg_frame_rate=value, r_frame_rate=value)

        assert read(probe_document([stream])).fps is None

    # A bare integer past float range is no length at all: the strict reader refuses the output.
    @pytest.mark.parametrize("value", ["N/A", "abc", None, True, [], "nan", "inf", "-1", "1e999"])
    def test_a_length_that_is_no_number_is_unknown(self, value: object) -> None:
        stream = video_stream(duration=value)

        probe = read(probe_document([stream], duration=value))

        assert probe.duration_s is None
        assert probe.fps is None

    @pytest.mark.parametrize("value", ["N/A", "abc", None, True, 0, -3, 12.5, "1.5", [], "0"])
    def test_a_size_that_is_not_a_whole_number_of_pixels_is_unknown(self, value: object) -> None:
        stream = video_stream(width=value, height=value)

        probe = read(probe_document([stream]))

        assert (probe.width, probe.height) == (None, None)

    @pytest.mark.parametrize(
        ("width", "height", "size"),
        [("640", "360.0", (640, 360)), ("1", "1", (1, 1)), (1, 1, (1, 1))],
    )
    def test_a_size_given_as_text_or_as_a_single_pixel_is_read(
        self, width: object, height: object, size: tuple[int, int]
    ) -> None:
        probe = read(probe_document([video_stream(width=width, height=height)]))

        assert (probe.width, probe.height) == size

    @pytest.mark.parametrize(("value", "frames"), [("24", 24), ("0", 0), (24, 24), ("N/A", None)])
    def test_a_frame_count_is_whole_and_may_be_zero(
        self, value: object, frames: int | None
    ) -> None:
        assert read(probe_document([video_stream(nb_frames=value)])).frames == frames

    @pytest.mark.parametrize("value", ["-1", "1.5", True, None, []])
    def test_a_frame_count_that_makes_no_sense_is_unknown(self, value: object) -> None:
        assert read(probe_document([video_stream(nb_frames=value)])).frames is None

    @pytest.mark.parametrize("value", [None, "", "  ", 5, ["h264"]])
    def test_a_codec_without_a_usable_name_is_unknown(self, value: object) -> None:
        stream = video_stream(codec_name=value)

        assert read(probe_document([stream, audio_stream(codec_name=value)])).video_codec is None

    def test_the_first_sound_stream_is_the_one_read(self) -> None:
        probe = read(
            probe_document([video_stream(), audio_stream(), audio_stream(codec_name="opus")])
        )

        assert probe.audio_codec == "aac"

    def test_a_long_format_name_is_cut_to_what_a_row_can_carry(self) -> None:
        assert len(read(probe_document(format_name="f" * 100)).format_name) == 40

    def test_a_codec_name_is_cut_to_what_a_row_can_carry(self) -> None:
        probe = read(probe_document([video_stream(codec_name="x" * 100)]))

        assert probe.video_codec is not None
        assert len(probe.video_codec) == 40
        assert probe.video_codec.endswith("...")

    def test_a_missing_container_and_odd_stream_entries_do_not_break_the_reading(self) -> None:
        document = json.dumps({"streams": [video_stream(), "junk", 5, None, []]})

        assert read(document).width == 128


class TestInspection:
    def test_the_probe_of_an_inspection_is_what_probe_file_gives(self) -> None:
        document = probe_document()

        assert inspect(document).probe == read(document)

    def test_the_rate_and_the_channels_of_the_first_sound_are_kept(self) -> None:
        found = inspect(probe_document([audio_stream(sample_rate="48000", channels=2)]))

        assert (found.sample_rate, found.channels) == (48000, 2)

    @pytest.mark.parametrize("value", ["0", 0, None, "N/A", "-1", "44.1", True])
    def test_a_rate_or_a_channel_count_that_is_no_positive_whole_number_is_unknown(
        self, value: object
    ) -> None:
        found = inspect(probe_document([audio_stream(sample_rate=value, channels=value)]))

        assert (found.sample_rate, found.channels) == (None, None)

    def test_a_clip_without_sound_has_no_rate_and_no_channels(self) -> None:
        found = inspect(probe_document([video_stream()]))

        assert (found.sample_rate, found.channels) == (None, None)

    def test_a_file_with_no_tag_has_no_place(self) -> None:
        assert inspect(probe_document()).location_tags == ()

    def test_the_tags_of_the_container_and_of_a_stream_that_name_a_place_are_listed_by_name(
        self,
    ) -> None:
        container = {
            "Location-ENG": "+37.3349-122.0090/",
            "com.apple.quicktime.location.ISO6709": "+37.3349-122.0090+012.3/",
            "title": "holiday",
        }
        stream = video_stream(tags={"location": "+37.3349-122.0090/", "handler_name": "x"})

        found = inspect(probe_document([stream, audio_stream()], tags=container))

        assert found.location_tags == (
            "com.apple.quicktime.location.iso6709",
            "location",
            "location-eng",
        )

    def test_the_value_of_a_place_is_never_kept(self) -> None:
        found = inspect(probe_document(tags={"location": "+37.3349-122.0090/"}))

        assert "37.3349" not in repr(found)

    @pytest.mark.parametrize(
        "name",
        ["GPSLatitude", "gps_info", "location", "com.apple.quicktime.location.name", "LOCATION"],
    )
    def test_the_names_that_say_where_are_recognised(self, name: str) -> None:
        assert inspect(probe_document(tags={name: "somewhere"})).location_tags == (name.lower(),)

    @pytest.mark.parametrize(
        "name", ["allocation", "relocation_x", "title", "encoder", "creation_time", "gp"]
    )
    def test_other_names_are_not_a_place(self, name: str) -> None:
        assert inspect(probe_document(tags={name: "x"})).location_tags == ()

    @pytest.mark.parametrize("value", ["", "   ", None, 5, ["a"]])
    def test_a_tag_without_a_text_value_holds_no_place(self, value: object) -> None:
        assert inspect(probe_document(tags={"location": value})).location_tags == ()

    def test_a_tag_object_that_is_no_object_is_ignored(self) -> None:
        assert inspect(probe_document(tags="location")).location_tags == ()

    def test_a_long_tag_name_is_cut_to_what_a_message_can_carry(self) -> None:
        found = inspect(probe_document(tags={"location-" + "x" * 80: "somewhere"}))

        assert [len(name) for name in found.location_tags] == [40]


class TestRefusals:
    @pytest.mark.parametrize("name", ["hls", "applehttp", "concat", "ffconcat", "dash", "sdp"])
    def test_a_playlist_that_names_other_files_is_not_a_media_file(self, name: str) -> None:
        with pytest.raises(ProbeError, match=f"is a {name} list that points at other files"):
            read(probe_document(format_name=name))

    def test_a_playlist_is_refused_whatever_else_its_format_name_lists(self) -> None:
        with pytest.raises(ProbeError, match="points at other files"):
            read(probe_document(format_name="mov,hls"))

    @pytest.mark.parametrize("name", ["mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm", "mp3", "wav"])
    def test_the_usual_containers_pass(self, name: str) -> None:
        assert read(probe_document(format_name=name)).format_name == name

    def test_a_file_ffprobe_cannot_read_is_refused_with_its_reason(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_probe")

        with pytest.raises(
            ProbeError, match=r"ffprobe cannot read 'clip.mp4': moov atom not found"
        ):
            read("{}", returncode=1, stderr="moov atom not found\nInvalid data")

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "ffprobe cannot read clip.mp4: moov atom not found Invalid data")
        ]

    def test_a_failure_without_a_reason_names_the_exit_status(self) -> None:
        with pytest.raises(ProbeError, match="exit status 7"):
            read("", returncode=7)

    @pytest.mark.parametrize("output", ["", "not json", "{", "[1, 2]", "null", "5", '"text"'])
    def test_output_that_is_no_json_object_is_refused(self, output: str) -> None:
        with pytest.raises(ProbeError, match="ffprobe printed no JSON"):
            read(output)

    @pytest.mark.parametrize(
        ("first", "said"),
        [
            ('"format": {}', "the key 'format' appears twice in one object"),
            ('"pad": NaN', "NaN is not a finite JSON number"),
            ('"pad": -Infinity', "-Infinity is not a finite JSON number"),
            ('"pad": 1' + "0" * 400, "is not a finite JSON number"),
        ],
        ids=["repeated-key", "nan", "infinity", "past-float-range"],
    )
    def test_json_the_stock_parser_takes_but_the_strict_one_refuses_is_refused(
        self, first: str, said: str
    ) -> None:
        output = "{" + first + ", " + probe_document()[1:]

        with pytest.raises(
            ProbeError, match=r"printed JSON for 'clip\.mp4' that is refused"
        ) as caught:
            read(output)

        assert said in str(caught.value)

    def test_a_repeated_key_of_any_length_is_quoted_on_one_short_line(self) -> None:
        key = "\\u001b[31m" + "k" * 5000
        output = '{"' + key + '": 1, "' + key + '": 2, ' + probe_document()[1:]

        with pytest.raises(ProbeError) as caught:
            read(output)

        assert "\x1b" not in str(caught.value)
        assert len(str(caught.value)) < 400

    @pytest.mark.parametrize(
        "streams", [[], [{"codec_type": "subtitle"}], [{"codec_type": "data"}]]
    )
    def test_a_file_with_neither_picture_nor_sound_is_refused(
        self, streams: list[dict[str, object]]
    ) -> None:
        with pytest.raises(ProbeError, match="holds no picture and no sound"):
            read(probe_document(streams))

    def test_a_file_whose_only_picture_is_cover_art_and_has_no_sound_is_refused(self) -> None:
        cover = video_stream(disposition={"attached_pic": 1})

        with pytest.raises(ProbeError, match="holds no picture and no sound"):
            read(probe_document([cover]))

    def test_the_name_in_the_message_cannot_carry_a_control_character(self) -> None:
        runner = FakeRunner(probed("[]"))

        with pytest.raises(ProbeError) as caught:
            probe_file(Path("/work/\x1b[31mred.mp4"), runner)

        assert "\x1b" not in str(caught.value)


class TestRecord:
    def test_the_record_uses_the_names_of_the_ledger_contract(self) -> None:
        assert CLIP_PROBE.as_record() == {
            "duration_s": 1.0,
            "frames": 24,
            "width": 128,
            "height": 72,
            "fps": 24.0,
            "has_audio": True,
            "video_codec": "h264",
            "audio_codec": "aac",
        }

    def test_what_was_not_measured_is_left_out_but_sound_that_is_missing_is_kept(self) -> None:
        still = Probe("png_pipe", has_video=True, has_audio=False, width=64, height=48)

        assert still.as_record() == {"width": 64, "height": 48, "has_audio": False}

    def test_a_length_and_a_rate_are_rounded_to_what_a_person_can_read(self) -> None:
        probe = Probe("mp4", True, False, duration_s=4.0404040404, fps=23.976023976)

        assert probe.as_record() == {"duration_s": 4.04, "fps": 23.976, "has_audio": False}

    @pytest.mark.parametrize(("fps", "kept"), [(0.0001, 0.001), (0.0004, 0.001), (0.001, 0.001)])
    def test_a_slow_rate_is_never_rounded_down_to_zero(self, fps: float, kept: float) -> None:
        assert Probe("mp4", True, False, fps=fps).as_record()["fps"] == kept

    def test_a_record_without_any_measure_holds_only_the_sound_flag(self) -> None:
        assert Probe("x", False, True).as_record() == {"has_audio": True}


class TestReadingARecordBack:
    @pytest.mark.parametrize(
        "probe", [CLIP_PROBE, STILL_PROBE, SOUND_PROBE], ids=["clip", "still", "sound"]
    )
    def test_what_was_written_is_read_back_but_for_the_container_name(self, probe: Probe) -> None:
        assert Probe.from_record(probe.as_record()) == replace(probe, format_name="")

    def test_a_cover_art_song_has_no_picture(self) -> None:
        song = Probe("mp3", has_video=False, has_audio=True, duration_s=1.0, audio_codec="mp3")

        assert not Probe.from_record(song.as_record()).has_video

    @pytest.mark.parametrize(
        ("record", "picture"),
        [
            ({"width": 64, "height": 48}, True),
            ({"width": 64}, False),
            ({"height": 48}, False),
            ({"video_codec": "h264"}, False),
            ({"has_audio": True, "audio_codec": "aac"}, False),
        ],
    )
    def test_a_picture_is_known_by_its_full_size(
        self, record: dict[str, object], picture: bool
    ) -> None:
        assert Probe.from_record(record).has_video is picture

    def test_a_record_without_the_sound_flag_has_no_sound(self) -> None:
        assert not Probe.from_record({"width": 64, "height": 48}).has_audio

    def test_an_empty_record_is_a_probe_of_nothing(self) -> None:
        assert Probe.from_record({}) == Probe("", has_video=False, has_audio=False)

    @pytest.mark.parametrize("record", [None, [], "probe", 5])
    def test_a_record_must_be_an_object(self, record: object) -> None:
        with pytest.raises(ValueError, match="probe must be an object"):
            Probe.from_record(record)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("has_audio", "yes"),
            ("has_audio", 1),
            ("duration_s", -1),
            ("duration_s", "1"),
            ("duration_s", True),
            ("frames", 1.5),
            ("frames", -1),
            ("frames", False),
            ("width", 0),
            ("width", 1.0),
            ("height", 0),
            ("height", "72"),
            ("fps", 0),
            ("fps", -24.0),
            ("fps", float("nan")),
            ("video_codec", ""),
            ("video_codec", 264),
            ("audio_codec", " "),
        ],
    )
    def test_a_field_of_the_wrong_kind_names_itself(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=rf"^{field} must be"):
            Probe.from_record({"width": 128, "height": 72, field: value})

    @pytest.mark.parametrize(
        ("field", "value"),
        [("duration_s", 0), ("duration_s", 0.0), ("frames", 0), ("width", 1), ("fps", 0.001)],
    )
    def test_the_smallest_allowed_values_are_kept(self, field: str, value: float) -> None:
        record = {"width": 1, "height": 1, field: value}

        assert getattr(Probe.from_record(record), field) == value

    def test_a_field_that_is_null_is_the_same_as_one_that_is_missing(self) -> None:
        record = {"width": 64, "height": 48, "duration_s": None, "fps": None, "audio_codec": None}

        assert Probe.from_record(record) == Probe.from_record({"width": 64, "height": 48})


@requires_ffmpeg
class TestRealMedia:
    @pytest.fixture
    def runner(self) -> SubprocessRunner:
        return SubprocessRunner()

    def test_a_real_clip_is_read_as_it_was_made(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().clip, runner)

        assert probe == CLIP_PROBE

    def test_a_real_clip_without_sound(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().silent_clip, runner)

        assert (probe.has_video, probe.has_audio, probe.audio_codec) == (True, False, None)
        assert (probe.width, probe.height, probe.fps, probe.duration_s) == (128, 72, 24.0, 1.0)

    def test_a_real_picture_has_no_length_and_no_frame_rate(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().picture, runner)

        assert (probe.has_video, probe.has_audio, probe.width, probe.height) == (
            True,
            False,
            64,
            48,
        )
        assert (probe.duration_s, probe.fps, probe.frames) == (None, None, None)
        assert probe.video_codec == "png"

    def test_a_real_wav_is_sound_only(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().tone, runner)

        assert (probe.has_video, probe.has_audio, probe.audio_codec) == (False, True, "pcm_s16le")
        assert probe.duration_s == pytest.approx(1.0, abs=0.01)

    def test_a_real_mp3_is_sound_only(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().song, runner)

        assert (probe.has_video, probe.has_audio, probe.audio_codec) == (False, True, "mp3")
        assert probe.duration_s == pytest.approx(1.0, abs=0.1)

    def test_a_real_mp3_with_cover_art_is_still_sound_only(self, runner: SubprocessRunner) -> None:
        probe = probe_file(media().covered_song, runner)

        assert (probe.has_video, probe.has_audio, probe.width) == (False, True, None)

    def test_a_real_playlist_that_points_at_a_real_clip_is_refused(
        self, runner: SubprocessRunner
    ) -> None:
        with pytest.raises(ProbeError, match="hls list that points at other files"):
            probe_file(media().playlist, runner)

    @pytest.mark.parametrize(
        "content",
        [b"<html><body>Not Found</body></html>", b"", b"\x00" * 64, b"just some text\n"],
        ids=["error page", "empty", "zeros", "text"],
    )
    def test_a_real_file_that_is_not_media_is_refused(
        self, runner: SubprocessRunner, tmp_path: Path, content: bytes
    ) -> None:
        junk = tmp_path / "junk.mp4"
        junk.write_bytes(content)

        with pytest.raises(ProbeError, match=r"ffprobe cannot read 'junk\.mp4'"):
            probe_file(junk, runner)

    def test_a_real_clip_with_a_place_names_the_tags_that_hold_it(
        self, runner: SubprocessRunner
    ) -> None:
        found = inspect_file(media().located_clip, runner)

        assert found.location_tags == ("location", "location-eng")
        assert found.probe == CLIP_PROBE

    def test_a_real_clip_without_a_place_has_no_such_tag(self, runner: SubprocessRunner) -> None:
        assert inspect_file(media().clip, runner).location_tags == ()

    def test_a_real_clip_has_the_rate_and_the_channels_of_its_sound(
        self, runner: SubprocessRunner
    ) -> None:
        found = inspect_file(media().clip, runner)

        assert (found.sample_rate, found.channels) == (44100, 1)

    @pytest.mark.parametrize("extension", ["png", "jpg", "webp", "bmp", "tiff"])
    def test_a_text_named_as_a_picture_reads_as_a_picture_with_no_size(
        self, runner: SubprocessRunner, tmp_path: Path, extension: str
    ) -> None:
        text = tmp_path / f"notes.{extension}"
        text.write_text("this is only text\n", encoding="utf-8")

        probe = probe_file(text, runner)

        assert (probe.has_video, probe.width, probe.height) == (True, None, None)

    def test_a_text_named_as_a_sound_reads_as_a_sound_with_no_rate(
        self, runner: SubprocessRunner, tmp_path: Path
    ) -> None:
        text = tmp_path / "notes.flac"
        text.write_text("this is only text\n", encoding="utf-8")

        found = inspect_file(text, runner)

        assert (found.probe.has_audio, found.sample_rate, found.channels) == (True, None, None)

    def test_a_real_clip_cut_short_is_refused(
        self, runner: SubprocessRunner, tmp_path: Path
    ) -> None:
        cut = tmp_path / "cut.mp4"
        cut.write_bytes(media().clip.read_bytes()[:6000])

        with pytest.raises(ProbeError, match=r"ffprobe cannot read 'cut\.mp4'"):
            probe_file(cut, runner)

    def test_a_missing_file_and_a_folder_are_refused(
        self, runner: SubprocessRunner, tmp_path: Path
    ) -> None:
        with pytest.raises(ProbeError, match="No such file"):
            probe_file(tmp_path / "absent.mp4", runner)
        with pytest.raises(ProbeError, match="Is a directory"):
            probe_file(tmp_path, runner)

    def test_a_name_with_blanks_a_leading_dash_and_a_foreign_letter_is_one_argument(
        self, runner: SubprocessRunner, tmp_path: Path
    ) -> None:
        odd = tmp_path / "-odd name \N{CYRILLIC SMALL LETTER EF}.mp4"
        shutil.copyfile(media().clip, odd)

        assert probe_file(odd, runner) == CLIP_PROBE
