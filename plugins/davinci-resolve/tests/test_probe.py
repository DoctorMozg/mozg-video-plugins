"""Streams, stills, cover art and the container: how an ffprobe document becomes a file's facts,
checked again on tiny real files."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields
from functools import partial
from pathlib import Path

import pytest
from dvrkit.probe import AudioFacts, MediaFacts, MediaProber, ProbeError, Rate, VideoFacts
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_docs import (
    FakeFfprobe,
    audio_stream,
    printed,
    probe_streams,
    remux_with_rotation,
    truncated_copy,
    video_stream,
)

Probe = Callable[..., MediaFacts]
FIELD_LIMIT = 120
STILLS = ["png", "apng", "mjpeg", "jpeg2000", "jpegls", "jpegxl", "webp", "bmp", "tiff", "targa"]
STILLS += ["gif", "exr", "dpx", "qoi", "psd"]


@pytest.fixture
def media_file(tmp_path: Path) -> Path:
    """A non-empty file for the fake ffprobe to be asked about; its bytes are never read."""
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"not really media")
    return path


@pytest.fixture
def probe(media_file: Path) -> Probe:
    return partial(probe_streams, media_file)


class TestValueTypes:
    def test_a_picture_with_nothing_stated_is_empty_and_upright(self) -> None:
        names = [item.name for item in fields(VideoFacts)]

        expected = {**dict.fromkeys(names), "frames_counted": False, "rotation": 0}
        assert VideoFacts().as_dict() == expected

    def test_a_sound_with_nothing_stated_is_empty(self) -> None:
        assert set(AudioFacts().as_dict().values()) == {None}

    def test_a_file_with_nothing_stated_has_no_streams_and_no_tags(self) -> None:
        facts = MediaFacts(path=Path("x.mp4"), kind="none")

        assert (facts.container, facts.duration_s, facts.size_bytes) == (None, None, 0)
        assert (facts.video, facts.audio, facts.video_streams, facts.audio_streams) == (
            None,
            None,
            0,
            0,
        )
        assert dict(facts.tags) == {}

    @pytest.mark.parametrize(
        "value", [VideoFacts(), AudioFacts(), MediaFacts(path=Path("x.mp4"), kind="none")]
    )
    def test_facts_cannot_be_changed(self, value: object) -> None:
        with pytest.raises(FrozenInstanceError):
            value.kind = "video"  # type: ignore[attr-defined]

    @pytest.mark.parametrize(
        ("make", "positional"),
        [(VideoFacts, ("h264",)), (AudioFacts, ("aac",)), (MediaFacts, (Path("x.mp4"), "none"))],
    )
    def test_facts_are_built_by_name_so_a_swap_of_two_fields_cannot_happen(
        self, make: Callable[..., object], positional: tuple[object, ...]
    ) -> None:
        with pytest.raises(TypeError):
            make(*positional)


class TestRateParse:
    @pytest.mark.parametrize(
        ("text", "num", "den"),
        [
            ("24/1", 24, 1),
            ("30000/1001", 30000, 1001),
            ("1152/49", 1152, 49),
            ("25", 25, 1),
            (" 24/1\n", 24, 1),
            ("0024/0001", 24, 1),
            ("48/2", 24, 1),
            ("1:1", 1, 1),
            ("4:3", 4, 3),
            ("2147483647/1", 2147483647, 1),
            ("1/2147483647", 1, 2147483647),
            (24, 24, 1),
            (2147483647, 2147483647, 1),
        ],
    )
    def test_a_fraction_is_read_exactly_and_reduced(self, text: object, num: int, den: int) -> None:
        assert Rate.parse(text) == Rate(num, den)

    @pytest.mark.parametrize(
        "text",
        [
            "0/0",
            "N/A",
            "",
            "   ",
            "-24/1",
            "24/-1",
            "24/0",
            "0/1",
            "abc",
            "24/1/2",
            "24/",
            "/24",
            "24 / 1",
            "24.5",
            "24.0/1",
            "1e3",
            "24/1 fps",
            "2147483648/1",
            "1/2147483648",
            "99999999999999999999999/1",
            "\u0662\u0664/\u0661",
            None,
            24.0,
            True,
            False,
            -24,
            0,
            2147483648,
            [24, 1],
            {"num": 24},
            b"24/1",
        ],
    )
    def test_what_means_no_rate_is_none(self, text: object) -> None:
        assert Rate.parse(text) is None


class TestRate:
    def test_the_value_and_the_text_keep_a_fractional_rate_exact(self) -> None:
        rate = Rate(30000, 1001)

        assert rate.value == pytest.approx(29.97003)
        assert rate.text == "30000/1001"

    def test_a_whole_rate_has_a_float_value_and_a_text_with_a_denominator(self) -> None:
        assert (Rate(24, 1).value, Rate(24, 1).text) == (24.0, "24/1")

    def test_equal_rates_are_equal_however_they_were_written(self) -> None:
        assert Rate(48, 2) == Rate(24, 1)
        assert hash(Rate(48, 2)) == hash(Rate(24, 1))
        assert (Rate(48, 2).num, Rate(48, 2).den) == (24, 1)

    def test_it_serialises_with_its_text_and_value(self) -> None:
        assert Rate(24, 1).as_dict() == {"num": 24, "den": 1, "text": "24/1", "value": 24.0}

    def test_a_rate_cannot_be_changed(self) -> None:
        with pytest.raises(FrozenInstanceError):
            Rate(24, 1).num = 25  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("num", "den", "message"),
        [
            (0, 1, "num must be a whole number, 1 or more"),
            (-1, 1, "num must be a whole number, 1 or more"),
            (1.5, 1, "num must be a whole number, 1 or more"),
            (True, 1, "num must be a whole number, 1 or more"),
            ("24", 1, "num must be a whole number, 1 or more"),
            (1, 0, "den must be a whole number, 1 or more"),
            (1, -1, "den must be a whole number, 1 or more"),
            (1, None, "den must be a whole number, 1 or more"),
            (2**31, 1, "at most 2147483647"),
            (1, 2**31, "at most 2147483647"),
        ],
    )
    def test_a_rate_without_sense_is_refused(self, num: object, den: object, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            Rate(num, den)  # type: ignore[arg-type]

    def test_the_largest_parts_are_accepted(self) -> None:
        assert Rate(2**31 - 1, 2**31 - 2).num == 2**31 - 1


class TestStreamSelection:
    @pytest.mark.parametrize(
        ("streams", "kind", "pictures", "sounds"),
        [
            ([video_stream(), audio_stream()], "video", 1, 1),
            ([video_stream()], "video", 1, 0),
            ([audio_stream()], "audio", 0, 1),
            ([], "none", 0, 0),
            ([video_stream(), video_stream(index=1)], "video", 2, 0),
            ([audio_stream(), audio_stream(index=2)], "audio", 0, 2),
            ([video_stream(), audio_stream(), {"codec_type": "data", "index": 2}], "video", 1, 1),
            ([{"codec_type": "subtitle", "codec_name": "subrip"}], "none", 0, 0),
            ([{"codec_type": "attachment"}], "none", 0, 0),
            ([{"codec_type": "data"}], "none", 0, 0),
            ([{"codec_name": "h264"}], "none", 0, 0),
            ([{"codec_type": "video", "codec_name": "h264", "width": 64}], "video", 1, 0),
        ],
    )
    def test_streams_are_counted_by_what_they_carry(
        self, probe: Probe, streams: list[dict[str, object]], kind: str, pictures: int, sounds: int
    ) -> None:
        facts = probe(*streams)

        assert (facts.kind, facts.video_streams, facts.audio_streams) == (kind, pictures, sounds)

    def test_the_first_picture_and_the_first_sound_are_the_ones_described(
        self, probe: Probe
    ) -> None:
        facts = probe(
            audio_stream(sample_rate="48000"),
            video_stream(width=1280),
            video_stream(width=640, index=2),
            audio_stream(sample_rate="32000", index=3),
        )

        assert facts.video is not None
        assert facts.audio is not None
        assert (facts.video.width, facts.audio.sample_rate) == (1280, 48000)

    def test_a_file_with_no_picture_has_no_video_facts(self, probe: Probe) -> None:
        facts = probe(audio_stream())

        assert facts.video is None
        assert facts.audio is not None

    def test_a_file_with_no_sound_has_no_audio_facts(self, probe: Probe) -> None:
        facts = probe(video_stream())

        assert facts.audio is None
        assert facts.video is not None

    @pytest.mark.parametrize(
        "document",
        [
            {},
            {"streams": None},
            {"streams": "video"},
            {"streams": {"codec_type": "video"}},
            {"streams": [1, "a", None, [], [{"codec_type": "video"}]]},
            {"streams": [], "format": "nothing"},
            {"format": []},
            {"format": None, "streams": None},
        ],
    )
    def test_a_document_without_usable_streams_is_a_file_with_nothing_in_it(
        self, media_file: Path, document: object
    ) -> None:
        facts = MediaProber(runner=FakeFfprobe(printed(document))).probe(media_file)

        assert (facts.kind, facts.video, facts.audio) == ("none", None, None)
        assert (facts.container, facts.duration_s, dict(facts.tags)) == (None, None, {})


class TestStillImages:
    @pytest.mark.parametrize("codec", STILLS)
    def test_a_one_frame_picture_codec_is_an_image(self, probe: Probe, codec: str) -> None:
        facts = probe(video_stream(codec_name=codec, nb_read_packets="1", nb_frames=None))

        assert facts.kind == "image"
        assert facts.video is not None
        assert facts.video.codec == codec

    @pytest.mark.parametrize("codec", ["png", "webp", "gif"])
    def test_several_frames_in_a_picture_codec_make_a_clip(self, probe: Probe, codec: str) -> None:
        facts = probe(video_stream(codec_name=codec, nb_read_packets="2"))

        assert facts.kind == "video"

    def test_a_picture_codec_with_no_frame_count_is_an_image(self, probe: Probe) -> None:
        facts = probe(video_stream(codec_name="png", nb_read_packets=None, nb_frames=None))

        assert facts.kind == "image"

    def test_the_header_claim_decides_when_no_packets_were_counted(self, probe: Probe) -> None:
        stream = video_stream(codec_name="png", nb_read_packets=None, nb_frames="1")

        assert probe(stream).kind == "image"

    @pytest.mark.parametrize("packets", ["0", "1"])
    def test_a_video_codec_with_one_frame_is_still_a_clip(self, probe: Probe, packets: str) -> None:
        assert probe(video_stream(nb_read_packets=packets)).kind == "video"

    def test_a_one_frame_picture_with_a_soundtrack_is_a_clip(self, probe: Probe) -> None:
        facts = probe(video_stream(codec_name="png", nb_read_packets="1"), audio_stream())

        assert (facts.kind, facts.audio_streams) == ("video", 1)


class TestCoverArt:
    COVER = video_stream(
        index=2,
        codec_name="mjpeg",
        nb_read_packets="1",
        r_frame_rate="90000/1",
        disposition={"attached_pic": 1},
    )

    def test_cover_art_beside_sound_belongs_to_the_sound(self, probe: Probe) -> None:
        facts = probe(audio_stream(), self.COVER)

        assert (facts.kind, facts.video, facts.video_streams) == ("audio", None, 0)
        assert facts.audio_streams == 1

    def test_cover_art_is_not_the_picture_of_a_clip(self, probe: Probe) -> None:
        facts = probe(self.COVER, video_stream(index=0), audio_stream())

        assert facts.kind == "video"
        assert (facts.video_streams, facts.audio_streams) == (1, 1)
        assert facts.video is not None
        assert facts.video.codec == "h264"

    def test_a_file_that_holds_only_cover_art_is_an_image(self, probe: Probe) -> None:
        facts = probe(self.COVER)

        assert (facts.kind, facts.video_streams, facts.audio_streams) == ("image", 1, 0)
        assert facts.video is not None
        assert facts.video.codec == "mjpeg"

    def test_cover_art_is_an_image_even_in_a_video_codec(self, probe: Probe) -> None:
        cover = video_stream(nb_read_packets="1", disposition={"attached_pic": 1})

        assert probe(cover).kind == "image"

    @pytest.mark.parametrize(
        ("flag", "attached"), [(1, True), ("1", True), (0, False), (2, False), (None, False)]
    )
    def test_only_the_flag_value_1_marks_cover_art(
        self, probe: Probe, flag: object, attached: bool
    ) -> None:
        stream = video_stream(disposition={"attached_pic": flag})

        assert (probe(stream, audio_stream()).kind == "audio") == attached


class TestContainer:
    def test_the_container_name_and_length_come_from_the_format(self, probe: Probe) -> None:
        facts = probe(video_stream(), format_name="matroska,webm", duration="2.5")

        assert (facts.container, facts.duration_s) == ("matroska,webm", 2.5)

    def test_a_length_the_format_does_not_state_is_none(self, probe: Probe) -> None:
        assert probe(video_stream(), duration="N/A").duration_s is None

    def test_the_size_is_the_size_of_the_file_not_the_claim_in_the_document(
        self, probe: Probe, media_file: Path
    ) -> None:
        facts = probe(video_stream(), size="999999")

        assert facts.size_bytes == media_file.stat().st_size == 16

    def test_the_path_stays_as_it_was_given(self, probe: Probe, media_file: Path) -> None:
        assert probe(video_stream()).path == media_file

    def test_tags_are_kept_with_their_unicode(self, probe: Probe) -> None:
        tags = {"AIGC": '{"Label":"1"}', "title": "ünïcode título", "creation_time": "2026-10-19"}

        assert dict(probe(video_stream(), tags=tags).tags) == tags

    def test_tags_that_are_not_text_are_dropped(self, probe: Probe) -> None:
        tags = {"good": "yes", "number": 7, "list": ["a"], "null": None}

        assert dict(probe(video_stream(), tags=tags).tags) == {"good": "yes"}

    @pytest.mark.parametrize("tags", [None, "x", ["a"], 5])
    def test_tags_that_are_not_an_object_are_empty(self, probe: Probe, tags: object) -> None:
        assert dict(probe(video_stream(), tags=tags).tags) == {}

    def test_only_the_first_64_tags_are_kept(self, probe: Probe) -> None:
        tags = {f"key{number:03d}": "v" for number in range(65)}

        kept = probe(video_stream(), tags=tags).tags

        assert list(kept) == [f"key{number:03d}" for number in range(64)]

    def test_exactly_64_tags_are_all_kept(self, probe: Probe) -> None:
        tags = {f"key{number:03d}": "v" for number in range(64)}

        assert len(probe(video_stream(), tags=tags).tags) == 64

    def test_long_tag_values_and_names_are_cut_and_folded(self, probe: Probe) -> None:
        tags = {"k" * 300: "v" * 5000, "comment": "line one\nline two"}

        kept = probe(video_stream(), tags=tags).tags

        assert {len(key) for key in kept} == {FIELD_LIMIT, len("comment")}
        assert max(len(value) for value in kept.values()) == 1000
        assert kept["comment"] == "line one line two"

    def test_dropping_tags_is_logged(self, probe: Probe, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe")

        probe(video_stream(), tags={f"key{number:03d}": "v" for number in range(65)})

        assert "kept 64 of 65 format tags" in caplog.messages

    def test_keeping_every_tag_is_not_logged(
        self, probe: Probe, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe")

        probe(video_stream(), tags={f"key{number:03d}": "v" for number in range(64)})

        assert "format tags" not in " ".join(caplog.messages)

    def test_a_long_container_name_is_cut(self, probe: Probe) -> None:
        container = probe(video_stream(), format_name="f" * 500).container

        assert container is not None
        assert len(container) == FIELD_LIMIT


class TestAsDict:
    def test_a_probed_file_serialises_to_plain_json(self, probe: Probe) -> None:
        facts = probe(
            video_stream(r_frame_rate="30000/1001"),
            audio_stream(),
            tags={"AIGC": "x"},
        )

        text = json.dumps(facts.as_dict(), allow_nan=False)

        assert json.loads(text) == facts.as_dict()

    def test_the_file_level_keys_are_fixed(self, probe: Probe, media_file: Path) -> None:
        document = probe(video_stream(), audio_stream(), tags={"AIGC": "x"}).as_dict()

        assert list(document) == [
            "path",
            "kind",
            "container",
            "duration_s",
            "size_bytes",
            "video",
            "audio",
            "video_streams",
            "audio_streams",
            "tags",
        ]
        assert document["path"] == str(media_file)
        assert (document["kind"], document["video_streams"]) == ("video", 1)
        assert document["tags"] == {"AIGC": "x"}

    def test_each_kind_of_stream_is_counted_on_its_own(self, probe: Probe) -> None:
        document = probe(video_stream(), audio_stream(), audio_stream(index=2)).as_dict()

        assert (document["video_streams"], document["audio_streams"]) == (1, 2)

    def test_a_rate_is_written_with_its_parts_text_and_value(self, probe: Probe) -> None:
        video = probe(video_stream(r_frame_rate="30000/1001")).as_dict()["video"]

        assert isinstance(video, dict)
        assert video["r_frame_rate"] == {
            "num": 30000,
            "den": 1001,
            "text": "30000/1001",
            "value": pytest.approx(29.97003),
        }

    def test_every_field_of_the_picture_and_the_sound_is_written(self, probe: Probe) -> None:
        document = probe(video_stream(), audio_stream()).as_dict()

        video, audio = document["video"], document["audio"]
        assert isinstance(video, dict)
        assert isinstance(audio, dict)
        assert set(video) == {item.name for item in fields(VideoFacts)}
        assert set(audio) == {item.name for item in fields(AudioFacts)}
        assert (video["width"], audio["sample_rate"]) == (1280, 48000)

    def test_a_missing_stream_is_null(self, probe: Probe) -> None:
        document = probe(audio_stream()).as_dict()

        assert document["video"] is None
        assert document["audio"] is not None

    def test_the_tags_are_a_copy(self, probe: Probe) -> None:
        facts = probe(video_stream(), tags={"a": "b"})

        copy = facts.as_dict()["tags"]
        assert isinstance(copy, dict)
        copy["c"] = "d"
        assert "c" not in facts.tags


@pytest.fixture(scope="session")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Tiny real files, made once: each is a case the AI generators and phones really produce."""
    folder = tmp_path_factory.mktemp("probe_clips")
    plain = make_clip(folder, ClipSpec(name="plain.mp4"))
    fast = make_clip(
        folder, ClipSpec(name="fast.mp4", frames=96, output_args=("-movflags", "+faststart"))
    )
    # A gap in the timestamps leaves the container rate at 24 while the average falls to 23.5.
    gap = "setpts='PTS+if(gte(N,24),0.05/TB,0)'"
    # An odd size needs a larger source and a crop: the test source rounds odd sizes down.
    crop = "format=yuv444p,crop=65:37"
    (folder / "text.mp4").write_text("this is not a video\n", encoding="utf-8")
    return {
        "plain": plain,
        "generator": make_clip(
            folder,
            ClipSpec(
                name="generator.mp4",
                frames=25,
                audio_codec="aac",
                audio_rate=32000,
                audio_channels=1,
            ),
        ),
        "tagged": make_clip(
            folder, ClipSpec(name="tagged.mp4", colour=("bt709", "bt709", "bt709"))
        ),
        "drifted": make_clip(
            folder,
            ClipSpec(name="drifted.mp4", frames=48, video_args=("-vf", gap, "-fps_mode", "vfr")),
        ),
        "turned_90": remux_with_rotation(plain, "turned_90.mp4", 270),
        "turned_270": remux_with_rotation(plain, "turned_270.mp4", 90),
        "odd": make_clip(
            folder,
            ClipSpec(name="odd.mp4", size=(66, 38), pix_fmt="yuv444p", video_args=("-vf", crop)),
        ),
        "png": make_clip(
            folder, ClipSpec(name="still.png", frames=1, video_codec="png", pix_fmt="rgb24")
        ),
        "jpg": make_clip(
            folder, ClipSpec(name="still.jpg", frames=1, video_codec="mjpeg", pix_fmt="yuvj420p")
        ),
        "flac": make_clip(
            folder, ClipSpec(name="song.flac", audio_codec="flac", output_args=("-vn",))
        ),
        "mkv": make_clip(folder, ClipSpec(name="clip.mkv", audio_codec="aac")),
        "cut_faststart": truncated_copy(fast, "cut_faststart.mp4", 0.75),
        "cut_plain": truncated_copy(plain, "cut_plain.mp4", 0.5),
        "spaced": make_clip(
            folder, ClipSpec(name="my clip \u00fcn\u00ef \u043a\u043b\u0438\u043f.mp4")
        ),
        "text": folder / "text.mp4",
    }


@requires_ffmpeg
class TestRealFiles:
    def test_a_plain_clip_gives_every_fact_ffprobe_prints(self, clips: dict[str, Path]) -> None:
        facts = MediaProber().probe(clips["plain"])

        assert (facts.kind, facts.container) == ("video", "mov,mp4,m4a,3gp,3g2,mj2")
        assert (facts.video_streams, facts.audio_streams, facts.audio) == (1, 0, None)
        assert facts.size_bytes == clips["plain"].stat().st_size
        assert facts.duration_s == pytest.approx(1.0)
        video = facts.video
        assert video is not None
        assert (video.codec, video.width, video.height) == ("h264", 64, 36)
        assert (video.r_frame_rate, video.avg_frame_rate) == (Rate(24, 1), Rate(24, 1))
        assert (video.frames, video.frames_counted, video.frames_claimed) == (24, True, 24)
        assert (video.bit_depth, video.pix_fmt, video.field_order) == (8, "yuv420p", "progressive")
        assert (video.rotation, video.sample_aspect_ratio) == (0, Rate(1, 1))
        assert video.duration_s == pytest.approx(1.0)

    def test_an_untagged_clip_carries_no_colour_tags(self, clips: dict[str, Path]) -> None:
        video = MediaProber().probe(clips["plain"]).video

        assert video is not None
        assert (video.colour_primaries, video.colour_transfer, video.colour_space) == (None,) * 3
        assert video.colour_range is None

    def test_colour_tags_come_through(self, clips: dict[str, Path]) -> None:
        video = MediaProber().probe(clips["tagged"]).video

        assert video is not None
        assert (video.colour_primaries, video.colour_transfer, video.colour_space) == ("bt709",) * 3
        assert video.colour_range == "tv"

    def test_a_generator_clip_has_one_frame_over_whole_seconds_and_its_own_sound(
        self, clips: dict[str, Path]
    ) -> None:
        facts = MediaProber().probe(clips["generator"])

        assert facts.video is not None
        assert facts.audio is not None
        assert (facts.video.frames, facts.video.frames_counted) == (25, True)
        assert (facts.audio.codec, facts.audio.sample_rate, facts.audio.channels) == (
            "aac",
            32000,
            1,
        )
        assert facts.audio.duration_s == pytest.approx(facts.video.duration_s, abs=0.1)
        assert (facts.video_streams, facts.audio_streams) == (1, 1)

    def test_a_clip_with_a_timestamp_gap_has_an_average_rate_below_the_container_rate(
        self, clips: dict[str, Path]
    ) -> None:
        video = MediaProber().probe(clips["drifted"]).video

        assert video is not None
        assert (video.r_frame_rate, video.avg_frame_rate) == (Rate(24, 1), Rate(1152, 49))
        assert video.avg_frame_rate is not None
        assert video.avg_frame_rate.value == pytest.approx(23.51, abs=0.01)

    @pytest.mark.parametrize(("name", "clockwise"), [("turned_90", 90), ("turned_270", 270)])
    def test_a_display_matrix_is_read_clockwise_and_swaps_the_shown_size(
        self, clips: dict[str, Path], name: str, clockwise: int
    ) -> None:
        video = MediaProber().probe(clips[name]).video

        assert video is not None
        assert (video.rotation, video.width, video.height) == (clockwise, 64, 36)
        assert video.display_size == (36, 64)

    def test_an_odd_size_is_kept_as_it_is(self, clips: dict[str, Path]) -> None:
        video = MediaProber().probe(clips["odd"]).video

        assert video is not None
        assert (video.width, video.height) == (65, 37)

    @pytest.mark.parametrize(
        ("name", "codec", "container"), [("png", "png", "png_pipe"), ("jpg", "mjpeg", "jpeg_pipe")]
    )
    def test_a_picture_file_is_an_image(
        self, clips: dict[str, Path], name: str, codec: str, container: str
    ) -> None:
        facts = MediaProber().probe(clips[name])

        assert (facts.kind, facts.container, facts.audio) == ("image", container, None)
        assert facts.video is not None
        assert (facts.video.codec, facts.video.frames, facts.video.width) == (codec, 1, 64)

    def test_a_sound_file_has_no_picture(self, clips: dict[str, Path]) -> None:
        facts = MediaProber().probe(clips["flac"])

        assert (facts.kind, facts.video, facts.video_streams) == ("audio", None, 0)
        assert facts.audio is not None
        assert (facts.audio.codec, facts.audio.sample_rate, facts.audio.channels) == (
            "flac",
            48000,
            2,
        )

    def test_matroska_keeps_the_stream_lengths_in_tags_and_no_frame_claim(
        self, clips: dict[str, Path]
    ) -> None:
        facts = MediaProber().probe(clips["mkv"])

        assert (facts.kind, facts.container) == ("video", "matroska,webm")
        assert facts.video is not None
        assert facts.audio is not None
        assert facts.video.duration_s == pytest.approx(1.0)
        assert facts.audio.duration_s == pytest.approx(1.02, abs=0.05)
        assert (facts.video.frames, facts.video.frames_claimed) == (24, None)

    def test_a_cut_file_with_its_index_up_front_counts_fewer_frames_than_it_claims(
        self, clips: dict[str, Path]
    ) -> None:
        video = MediaProber().probe(clips["cut_faststart"]).video

        assert video is not None
        assert video.frames_claimed == 96
        assert video.frames_counted
        assert video.frames is not None
        assert video.frames < 96

    @pytest.mark.parametrize("name", ["cut_plain", "text"])
    def test_a_file_ffprobe_cannot_open_is_refused_with_its_own_complaint(
        self, clips: dict[str, Path], name: str
    ) -> None:
        file_name = clips[name].name

        with pytest.raises(
            ProbeError, match=rf"^ffprobe could not read '{file_name}': .*Invalid data"
        ):
            MediaProber().probe(clips[name])

    def test_spaces_and_unicode_in_the_path_are_no_trouble(self, clips: dict[str, Path]) -> None:
        facts = MediaProber().probe(clips["spaced"])

        assert (facts.kind, facts.path) == ("video", clips["spaced"])
