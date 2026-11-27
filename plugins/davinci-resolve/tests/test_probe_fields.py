"""The fields of one picture or sound stream: exact rates, counts, durations, turns and gaps."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from dvrkit.probe import AudioFacts, Rate, VideoFacts, is_pcm
from probe_docs import picture_of, sound_of

FIELD_LIMIT = 120
NOT_STATED = ["N/A", "unknown", "unspecified", "Unknown", " UNSPECIFIED ", "", "   "]


@pytest.fixture
def media_file(tmp_path: Path) -> Path:
    """A non-empty file for the fake ffprobe to be asked about; its bytes are never read."""
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"not really media")
    return path


@pytest.fixture
def video_of(media_file: Path) -> Callable[..., VideoFacts]:
    return partial(picture_of, media_file)


@pytest.fixture
def audio_of(media_file: Path) -> Callable[..., AudioFacts]:
    return partial(sound_of, media_file)


class TestVideoFields:
    def test_every_field_comes_from_its_own_key(self, video_of: Callable[..., VideoFacts]) -> None:
        video = video_of(
            profile="Main 10",
            level=120,
            width=1904,
            height=1088,
            sample_aspect_ratio="4:3",
            pix_fmt="yuv420p10le",
            bits_per_raw_sample="10",
            r_frame_rate="24/1",
            avg_frame_rate="1152/49",
            nb_frames="130",
            nb_read_packets="121",
            duration="5.041667",
            bit_rate="3999000",
            color_range="pc",
            color_primaries="bt2020",
            color_transfer="smpte2084",
            color_space="bt2020nc",
            field_order="tt",
            start_time="0.042",
            codec_name="hevc",
        )

        assert video == VideoFacts(
            codec="hevc",
            profile="Main 10",
            level=120,
            width=1904,
            height=1088,
            sample_aspect_ratio=Rate(4, 3),
            pix_fmt="yuv420p10le",
            bit_depth=10,
            r_frame_rate=Rate(24, 1),
            avg_frame_rate=Rate(1152, 49),
            frames=121,
            frames_counted=True,
            frames_claimed=130,
            duration_s=5.041667,
            bit_rate=3999000,
            colour_range="pc",
            colour_primaries="bt2020",
            colour_transfer="smpte2084",
            colour_space="bt2020nc",
            field_order="tt",
            rotation=0,
            start_s=0.042,
        )

    @pytest.mark.parametrize(
        ("key", "name"),
        [
            ("codec_name", "codec"),
            ("profile", "profile"),
            ("level", "level"),
            ("width", "width"),
            ("height", "height"),
            ("sample_aspect_ratio", "sample_aspect_ratio"),
            ("pix_fmt", "pix_fmt"),
            ("r_frame_rate", "r_frame_rate"),
            ("avg_frame_rate", "avg_frame_rate"),
            ("nb_frames", "frames_claimed"),
            ("duration", "duration_s"),
            ("bit_rate", "bit_rate"),
            ("color_range", "colour_range"),
            ("color_primaries", "colour_primaries"),
            ("color_transfer", "colour_transfer"),
            ("color_space", "colour_space"),
            ("field_order", "field_order"),
            ("start_time", "start_s"),
        ],
    )
    @pytest.mark.parametrize("stated", [None, "N/A"])
    def test_a_value_the_stream_does_not_state_reads_as_none(
        self, video_of: Callable[..., VideoFacts], key: str, name: str, stated: str | None
    ) -> None:
        assert getattr(video_of(**{key: stated}), name) is None

    @pytest.mark.parametrize("stated", NOT_STATED)
    @pytest.mark.parametrize(
        ("key", "name"),
        [
            ("color_range", "colour_range"),
            ("color_primaries", "colour_primaries"),
            ("color_transfer", "colour_transfer"),
            ("color_space", "colour_space"),
            ("field_order", "field_order"),
            ("codec_name", "codec"),
            ("profile", "profile"),
            ("pix_fmt", "pix_fmt"),
        ],
    )
    def test_a_word_for_nothing_reads_as_none(
        self, video_of: Callable[..., VideoFacts], key: str, name: str, stated: str
    ) -> None:
        assert getattr(video_of(**{key: stated}), name) is None

    @pytest.mark.parametrize(
        ("stated", "expected"),
        [
            ("1920", 1920),
            (1920, 1920),
            (1920.0, 1920),
            (" 1920 ", 1920),
            ("+1920", None),
            ("\u0661\u0662\u0663", None),
            ("\uff11\uff12", None),
            (1, 1),
            (2**53 - 1, 2**53 - 1),
            (0, None),
            ("0", None),
            (-5, None),
            ("-5", None),
            ("abc", None),
            ("1e3", None),
            (1920.5, None),
            (True, None),
            (False, None),
            (2**53, None),
            (10**30, None),
            ("9" * 40, None),
            ([1920], None),
            ({}, None),
        ],
    )
    @pytest.mark.parametrize("key", ["width", "height", "bit_rate"])
    def test_a_count_is_read_from_a_number_or_digits_and_nothing_else(
        self, video_of: Callable[..., VideoFacts], key: str, stated: object, expected: int | None
    ) -> None:
        assert getattr(video_of(**{key: stated}), key) == expected

    @pytest.mark.parametrize(
        ("stated", "expected"), [(0, 0), (31, 31), (-99, None), ("-99", None), ("N/A", None)]
    )
    def test_a_level_may_be_zero_but_not_negative(
        self, video_of: Callable[..., VideoFacts], stated: object, expected: int | None
    ) -> None:
        assert video_of(level=stated).level == expected

    @pytest.mark.parametrize(
        ("stated", "expected"),
        [
            ("30000/1001", Rate(30000, 1001)),
            ("24/1", Rate(24, 1)),
            ("0/0", None),
            ("N/A", None),
            ("", None),
            ("-24/1", None),
            ("24/0", None),
        ],
    )
    def test_frame_rates_are_read_as_exact_fractions(
        self, video_of: Callable[..., VideoFacts], stated: str, expected: Rate | None
    ) -> None:
        video = video_of(r_frame_rate=stated, avg_frame_rate=stated)

        assert (video.r_frame_rate, video.avg_frame_rate) == (expected, expected)

    @pytest.mark.parametrize(
        ("stated", "expected"),
        [("1:1", Rate(1, 1)), ("4:3", Rate(4, 3)), ("0:1", None), ("N/A", None), ("1:0", None)],
    )
    def test_the_pixel_shape_is_undefined_when_it_is_0_to_1(
        self, video_of: Callable[..., VideoFacts], stated: str, expected: Rate | None
    ) -> None:
        assert video_of(sample_aspect_ratio=stated).sample_aspect_ratio == expected

    def test_text_fields_are_cut_and_folded_for_messages(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        video = video_of(codec_name="x" * 500, profile="Main\n\x1b[31mProfile")

        assert video.codec is not None
        assert (len(video.codec), video.codec[-1]) == (FIELD_LIMIT, "…")
        assert video.profile == "Main ?[31mProfile"


class TestFrameCount:
    def test_the_packets_counted_beat_the_claim_in_the_header(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        video = video_of(nb_read_packets="83", nb_frames="180")

        assert (video.frames, video.frames_counted, video.frames_claimed) == (83, True, 180)

    def test_without_a_packet_count_the_claim_stands_in_but_is_marked(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        video = video_of(nb_read_packets=None, nb_frames="96")

        assert (video.frames, video.frames_counted, video.frames_claimed) == (96, False, 96)

    @pytest.mark.parametrize("packets", ["N/A", "abc", "-3", ""])
    def test_an_unreadable_packet_count_falls_back_to_the_claim(
        self, video_of: Callable[..., VideoFacts], packets: str
    ) -> None:
        video = video_of(nb_read_packets=packets, nb_frames="96")

        assert (video.frames, video.frames_counted) == (96, False)

    def test_with_neither_the_count_is_unknown(self, video_of: Callable[..., VideoFacts]) -> None:
        video = video_of(nb_read_packets=None, nb_frames=None)

        assert (video.frames, video.frames_counted, video.frames_claimed) == (None, False, None)

    def test_zero_packets_is_a_real_count(self, video_of: Callable[..., VideoFacts]) -> None:
        video = video_of(nb_read_packets="0", nb_frames="120")

        assert (video.frames, video.frames_counted, video.frames_claimed) == (0, True, 120)

    def test_a_claim_of_zero_frames_is_kept(self, video_of: Callable[..., VideoFacts]) -> None:
        assert video_of(nb_frames="0").frames_claimed == 0


class TestBitDepth:
    @pytest.mark.parametrize(
        ("stated", "pix_fmt", "expected"),
        [
            ("10", "yuv420p10le", 10),
            ("12", None, 12),
            ("32", "yuv420p", 32),
            (None, "yuv420p10le", 10),
            (None, "yuv444p9le", 9),
            (None, "gbrp12le", 12),
            (None, "yuv420p14le", 14),
            (None, "gray16be", 16),
            (None, "yuv420p16le", 16),
            (None, "yuv420p", 8),
            (None, "yuv422p", 8),
            (None, "yuv444p", 8),
            (None, "yuvj420p", 8),
            (None, "yuva420p", 8),
            (None, "nv12", 8),
            (None, "nv21", 8),
            (None, "rgb24", 8),
            (None, "bgr24", 8),
            (None, "rgba", 8),
            (None, "bgra", 8),
            (None, "argb", 8),
            (None, "abgr", 8),
            (None, "gray", 8),
            (None, "pal8", 8),
            ("0", "yuv420p", 8),
            ("99", "yuv420p", 8),
            ("33", "yuv420p10le", 10),
            (None, "p010le", None),
            (None, "rgb48le", None),
            (None, "yuv420p11le", None),
            (None, "yuv420p10lefoo", None),
            (None, "x216le", None),
            (None, "yuv420p10", None),
            (None, "bogus", None),
            (None, None, None),
        ],
    )
    def test_the_stream_figure_wins_and_the_pixel_format_name_fills_in(
        self,
        video_of: Callable[..., VideoFacts],
        stated: str | None,
        pix_fmt: str | None,
        expected: int | None,
    ) -> None:
        video = video_of(bits_per_raw_sample=stated, pix_fmt=pix_fmt)

        assert video.bit_depth == expected


class TestDuration:
    @pytest.mark.parametrize(
        ("stated", "expected"),
        [
            ("5.041667", 5.041667),
            (5, 5.0),
            (5.5, 5.5),
            ("0.000000", 0.0),
            ("-1.5", -1.5),
            (" 2 ", 2.0),
            ("N/A", None),
            ("nan", None),
            ("inf", None),
            ("1e400", None),
            ("abc", None),
            (True, None),
            ([1], None),
        ],
    )
    def test_a_duration_is_any_finite_number_so_a_rule_can_judge_it(
        self, video_of: Callable[..., VideoFacts], stated: object, expected: float | None
    ) -> None:
        assert video_of(duration=stated).duration_s == expected

    @pytest.mark.parametrize(
        ("tag", "expected"),
        [
            ("00:00:01.000000000", 1.0),
            ("01:02:03.5", 3723.5),
            ("00:00:02", 2.0),
            ("0:0:1.25", 1.25),
            (" 00:00:05.5 ", 5.5),
            ("00:00:05\n", 5.0),
            ("00:00:05x5", None),
            ("1.5", None),
            ("00:60:00.0", None),
            ("00:00:60.0", None),
            ("N/A", None),
            ("", None),
            ("00:00:01.0000000001", None),
        ],
    )
    @pytest.mark.parametrize("key", ["DURATION", "duration", "Duration"])
    def test_matroska_keeps_the_length_in_a_tag(
        self,
        video_of: Callable[..., VideoFacts],
        key: str,
        tag: str,
        expected: float | None,
    ) -> None:
        assert video_of(duration=None, tags={key: tag}).duration_s == expected

    def test_the_duration_field_beats_the_tag(self, video_of: Callable[..., VideoFacts]) -> None:
        video = video_of(duration="2.0", tags={"DURATION": "00:00:09.000000000"})

        assert video.duration_s == 2.0

    def test_a_tag_that_is_not_text_is_ignored(self, video_of: Callable[..., VideoFacts]) -> None:
        assert video_of(duration=None, tags={"DURATION": 7}).duration_s is None

    @pytest.mark.parametrize("key", ["DURATION-eng", "duration-DEU", "Duration-rus"])
    def test_mkvmerge_adds_the_language_to_the_tag(
        self, video_of: Callable[..., VideoFacts], key: str
    ) -> None:
        assert video_of(duration=None, tags={key: "00:00:03.5"}).duration_s == 3.5

    @pytest.mark.parametrize(
        "tags",
        [
            {"DURATION-eng": "00:00:09", "DURATION": "00:00:01"},
            {"DURATION": "00:00:01", "DURATION-eng": "00:00:09"},
        ],
    )
    def test_the_plain_tag_beats_a_language_one_in_any_order(
        self, video_of: Callable[..., VideoFacts], tags: dict[str, str]
    ) -> None:
        assert video_of(duration=None, tags=tags).duration_s == 1.0

    def test_the_first_language_tag_wins(self, video_of: Callable[..., VideoFacts]) -> None:
        tags = {"DURATION-eng": "00:00:03", "DURATION-deu": "00:00:04"}

        assert video_of(duration=None, tags=tags).duration_s == 3.0

    @pytest.mark.parametrize(
        "key", ["DURATIONS", "TOTAL_DURATION", "DURATION_X", "XDURATION-eng", "DURATION eng"]
    )
    def test_a_tag_with_another_name_is_not_the_duration(
        self, video_of: Callable[..., VideoFacts], key: str
    ) -> None:
        assert video_of(duration=None, tags={key: "00:00:03"}).duration_s is None

    def test_a_text_language_tag_stands_in_for_a_plain_one_that_is_not_text(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        tags: dict[str, object] = {"DURATION": 7, "DURATION-eng": "00:00:02"}

        assert video_of(duration=None, tags=tags).duration_s == 2.0

    def test_a_language_tag_that_is_not_text_is_ignored(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        assert video_of(duration=None, tags={"DURATION-eng": 7}).duration_s is None


class TestRotation:
    @pytest.mark.parametrize(
        ("counter_clockwise", "clockwise"),
        [
            (-90, 90),
            (90, 270),
            (-180, 180),
            (180, 180),
            (0, 0),
            (45, 315),
            (-45, 45),
            (-270, 270),
            (360, 0),
            (-360, 0),
            (720, 0),
            (-90.0, 90),
            (-89.6, 90),
            (-0.4, 0),
            ("-90", 90),
        ],
    )
    def test_the_display_matrix_turns_the_other_way_round(
        self,
        video_of: Callable[..., VideoFacts],
        counter_clockwise: object,
        clockwise: int,
    ) -> None:
        entry = {"side_data_type": "Display Matrix", "rotation": counter_clockwise}

        assert video_of(side_data_list=[entry]).rotation == clockwise

    @pytest.mark.parametrize(
        ("tag", "clockwise"),
        [("90", 90), ("270", 270), ("-90", 270), ("0", 0), ("450", 90), ("garbage", 0), ("", 0)],
    )
    def test_an_old_rotate_tag_counts_clockwise(
        self, video_of: Callable[..., VideoFacts], tag: str, clockwise: int
    ) -> None:
        assert video_of(tags={"rotate": tag}).rotation == clockwise

    def test_the_display_matrix_wins_over_the_tag(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        video = video_of(side_data_list=[{"rotation": -90}], tags={"rotate": "180"})

        assert video.rotation == 90

    def test_a_tag_is_used_when_the_matrix_has_no_readable_turn(
        self, video_of: Callable[..., VideoFacts]
    ) -> None:
        entries = [{"side_data_type": "Mastering display metadata"}, {"rotation": "x"}]

        assert video_of(side_data_list=entries, tags={"rotate": "90"}).rotation == 90

    def test_the_first_entry_with_a_turn_counts(self, video_of: Callable[..., VideoFacts]) -> None:
        entries = [{"side_data_type": "Other"}, {"rotation": -90}, {"rotation": -180}]

        assert video_of(side_data_list=entries).rotation == 90

    @pytest.mark.parametrize("entries", [None, "x", 5, {"rotation": -90}, [1, "a", None], []])
    def test_odd_side_data_means_no_turn(
        self, video_of: Callable[..., VideoFacts], entries: object
    ) -> None:
        assert video_of(side_data_list=entries).rotation == 0


class TestDisplayShape:
    @pytest.mark.parametrize(
        ("rotation", "size"),
        [(0, (64, 36)), (90, (36, 64)), (180, (64, 36)), (270, (36, 64)), (45, (64, 36))],
    )
    def test_a_quarter_turn_swaps_width_and_height(
        self, rotation: int, size: tuple[int, int]
    ) -> None:
        video = VideoFacts(width=64, height=36, rotation=rotation)

        assert video.display_size == size
        assert video.turned == (rotation in (90, 270))

    @pytest.mark.parametrize(("width", "height"), [(64, None), (None, 36), (None, None)])
    def test_a_picture_without_both_sizes_has_no_display_shape(
        self, width: int | None, height: int | None
    ) -> None:
        video = VideoFacts(width=width, height=height)

        assert (video.display_size, video.display_aspect) == (None, None)

    @pytest.mark.parametrize(
        ("rotation", "shape", "aspect"),
        [
            (0, None, (64, 36)),
            (0, Rate(1, 1), (64, 36)),
            (0, Rate(4, 3), (256, 108)),
            (90, None, (36, 64)),
            (270, Rate(4, 3), (108, 256)),
            (180, Rate(4, 3), (256, 108)),
        ],
    )
    def test_the_display_aspect_counts_the_pixel_shape_and_the_turn(
        self, rotation: int, shape: Rate | None, aspect: tuple[int, int]
    ) -> None:
        video = VideoFacts(width=64, height=36, sample_aspect_ratio=shape, rotation=rotation)

        assert video.display_aspect == aspect


class TestIsPcm:
    @pytest.mark.parametrize(
        "codec", ["pcm_s16le", "pcm_s24le", "pcm_f32le", "pcm_s16be", "pcm_u8", "pcm_alaw"]
    )
    def test_every_uncompressed_codec_is_pcm(self, codec: str) -> None:
        assert is_pcm(codec)

    @pytest.mark.parametrize(
        "codec", ["aac", "flac", "mp3", "opus", "pcm", "PCM_S16LE", "adpcm_ima_wav", "", None]
    )
    def test_compressed_codecs_and_unnamed_ones_are_not(self, codec: str | None) -> None:
        assert not is_pcm(codec)


class TestSampleCount:
    def test_a_pcm_track_counts_its_samples_by_its_sample_table(
        self, audio_of: Callable[..., AudioFacts]
    ) -> None:
        audio = audio_of(codec_name="pcm_s24le", nb_frames="146000", duration="3.041625")

        assert (audio.samples, audio.duration_s) == (146000, 3.041625)

    @pytest.mark.parametrize("codec", ["aac", "opus", "flac", None])
    def test_a_compressed_track_counts_packets_there_so_it_states_no_samples(
        self, audio_of: Callable[..., AudioFacts], codec: str | None
    ) -> None:
        assert audio_of(codec_name=codec, nb_frames="143").samples is None

    @pytest.mark.parametrize("stated", [None, "N/A", "0", 0, "-2", "abc", 1.5, True])
    def test_a_pcm_track_without_a_count_states_none(
        self, audio_of: Callable[..., AudioFacts], stated: object
    ) -> None:
        assert audio_of(codec_name="pcm_s16le", nb_frames=stated).samples is None


class TestAudioFields:
    def test_every_field_comes_from_its_own_key(self, audio_of: Callable[..., AudioFacts]) -> None:
        audio = audio_of(
            codec_name="pcm_s24le",
            profile="LC",
            sample_rate="44100",
            channels=6,
            channel_layout="5.1",
            bit_rate="256000",
            duration="3.5",
            start_time="0.021",
        )

        assert audio == AudioFacts(
            codec="pcm_s24le",
            profile="LC",
            sample_rate=44100,
            channels=6,
            channel_layout="5.1",
            bit_rate=256000,
            duration_s=3.5,
            start_s=0.021,
        )

    @pytest.mark.parametrize(
        ("key", "name"),
        [
            ("codec_name", "codec"),
            ("profile", "profile"),
            ("sample_rate", "sample_rate"),
            ("channels", "channels"),
            ("channel_layout", "channel_layout"),
            ("bit_rate", "bit_rate"),
            ("duration", "duration_s"),
            ("start_time", "start_s"),
        ],
    )
    @pytest.mark.parametrize("stated", [None, "N/A"])
    def test_a_value_the_stream_does_not_state_reads_as_none(
        self, audio_of: Callable[..., AudioFacts], key: str, name: str, stated: str | None
    ) -> None:
        assert getattr(audio_of(**{key: stated}), name) is None

    @pytest.mark.parametrize("key", ["sample_rate", "channels", "bit_rate"])
    @pytest.mark.parametrize("stated", [0, "0", -1, "abc", 1.5])
    def test_a_count_of_nothing_or_less_is_not_a_count(
        self, audio_of: Callable[..., AudioFacts], key: str, stated: object
    ) -> None:
        assert getattr(audio_of(**{key: stated}), key) is None

    def test_a_negative_start_is_kept(self, audio_of: Callable[..., AudioFacts]) -> None:
        assert audio_of(start_time="-0.007000").start_s == -0.007

    def test_the_length_may_sit_in_the_tag_of_a_matroska_stream(
        self, audio_of: Callable[..., AudioFacts]
    ) -> None:
        audio = audio_of(duration=None, tags={"DURATION": "00:00:01.008000000"})

        assert audio.duration_s == 1.008
