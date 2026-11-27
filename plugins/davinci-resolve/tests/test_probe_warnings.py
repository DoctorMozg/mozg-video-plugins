"""The warn rules of the shot gate, each on both sides of its limit."""

from __future__ import annotations

import json

import pytest
from dvrkit.paths import DATA_DIR
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import AAC_LEDGER_ID, STANDARD_SIZES, Expectation
from probe_docs import (
    healthy_audio,
    healthy_media,
    healthy_video,
)
from rules_docs import clip, codes, message_of, sound

EXPECTED_SIZES = {
    (3840, 2160),
    (2560, 1440),
    (1920, 1080),
    (1280, 720),
    (960, 540),
    (854, 480),
    (640, 360),
    (2160, 3840),
    (1440, 2560),
    (1080, 1920),
    (720, 1280),
    (540, 960),
    (480, 854),
    (360, 640),
    (1080, 1080),
    (1080, 1350),
}


def fires(code: str, media: MediaFacts, expectation: Expectation | None = None) -> bool:
    return code in codes(media, expectation)


class TestFrameRateDrift:
    @pytest.mark.parametrize(
        ("nominal", "average", "expected"),
        [
            ("24/1", "24/1", False),
            ("24/1", "24000/1001", False),
            ("24/1", "23976/1000", False),
            ("24/1", "2397/100", True),
            ("24/1", "2387/100", True),
            ("24/1", "1152/49", True),
            ("1000/1", "999/1", False),
            ("1000/1", "1001/1", False),
            ("1000/1", "998/1", True),
            ("1000/1", "1002/1", True),
            ("30/1", "30000/1001", False),
            ("30000/1001", "30/1", False),
            ("30000/1001", "2998/100", False),
            ("30000/1001", "3001/100", True),
            ("24/1", "25/1", True),
        ],
    )
    def test_the_average_may_differ_from_the_nominal_rate_by_a_thousandth(
        self, nominal: str, average: str, expected: bool
    ) -> None:
        media = clip(r_frame_rate=Rate.parse(nominal), avg_frame_rate=Rate.parse(average))

        assert fires("frame_rate_drift", media) is expected

    def test_the_message_gives_both_rates_and_how_far_apart_they_are(self) -> None:
        media = clip(r_frame_rate=Rate(24, 1), avg_frame_rate=Rate(1152, 49))

        assert message_of(media, "frame_rate_drift") == (
            "the average rate is 23.51 fps against a nominal 24 fps, 2.04 percent apart: "
            "timestamps drifted, so the clip is not constant frame rate"
        )

    @pytest.mark.parametrize("missing", ["r_frame_rate", "avg_frame_rate"])
    def test_a_rate_that_is_not_stated_leaves_nothing_to_compare(self, missing: str) -> None:
        assert not fires("frame_rate_drift", clip(**{missing: None}))


class TestFrameRateNotTimeline:
    @pytest.mark.parametrize(
        ("rate", "timeline", "expected"),
        [
            ("24/1", 24.0, False),
            ("24/1", 24.01, False),
            ("24/1", 23.99, False),
            ("24/1", 24.011, True),
            ("24/1", 23.989, True),
            ("24/1", 23.976, True),
            ("24/1", 48.0, True),
            ("24000/1001", 23.976, False),
            ("24000/1001", 23.98, False),
            ("24000/1001", 24.0, True),
            ("30000/1001", 29.97, False),
            ("30/1", 29.97, True),
            ("25/1", 24.0, True),
        ],
    )
    def test_a_rate_within_a_hundredth_of_the_timeline_is_the_timelines_rate(
        self, rate: str, timeline: float, expected: bool
    ) -> None:
        media = clip(r_frame_rate=Rate.parse(rate))

        assert fires("frame_rate_not_timeline", media, Expectation(fps=timeline)) is expected

    def test_the_message_gives_both_rates(self) -> None:
        message = message_of(clip(), "frame_rate_not_timeline", Expectation(fps=30.0))

        assert message == (
            "the clip runs at 24 fps and the timeline at 30 fps; the conform has to retime it"
        )

    def test_a_fractional_rate_is_written_to_the_thousandth(self) -> None:
        media = clip(r_frame_rate=Rate(24000, 1001))

        message = message_of(media, "frame_rate_not_timeline", Expectation(fps=24.0))

        assert message.startswith("the clip runs at 23.976 fps and the timeline at 24 fps;")

    def test_without_a_timeline_rate_there_is_nothing_to_compare(self) -> None:
        assert not fires("frame_rate_not_timeline", clip(r_frame_rate=Rate(60, 1)), Expectation())

    def test_a_clip_with_no_nominal_rate_is_left_alone(self) -> None:
        assert not fires("frame_rate_not_timeline", clip(r_frame_rate=None), Expectation(fps=24.0))


class TestSizeNonstandard:
    @pytest.mark.parametrize("size", sorted(STANDARD_SIZES))
    def test_a_common_size_is_left_alone(self, size: tuple[int, int]) -> None:
        assert not fires("size_nonstandard", clip(width=size[0], height=size[1]))

    def test_the_common_sizes_are_those_of_the_design(self) -> None:
        assert STANDARD_SIZES == EXPECTED_SIZES

    @pytest.mark.parametrize(
        "size",
        [
            (846, 484),
            (832, 480),
            (960, 416),
            (1904, 1088),
            (2544, 1456),
            (1350, 1080),
            (1920, 1088),
            (1440, 1080),
            (4096, 2160),
            (3840, 2161),
            (1, 1),
        ],
    )
    def test_a_size_the_generators_make_or_nobody_uses_will_be_scaled(
        self, size: tuple[int, int]
    ) -> None:
        assert fires("size_nonstandard", clip(width=size[0], height=size[1]))

    def test_the_message_names_the_size_and_what_follows(self) -> None:
        message = message_of(clip(width=846, height=484), "size_nonstandard")

        assert message == "846x484 is not a common size, so the conform will scale it"

    @pytest.mark.parametrize(
        ("stored", "turn", "expected"),
        [
            ((1080, 1920), 90, False),
            ((1350, 1080), 90, False),
            ((1350, 1080), 0, True),
            ((1080, 1350), 270, True),
            ((1920, 1080), 180, False),
        ],
    )
    def test_the_size_that_counts_is_the_one_shown_after_the_turn(
        self, stored: tuple[int, int], turn: int, expected: bool
    ) -> None:
        media = clip(width=stored[0], height=stored[1], rotation=turn)

        assert fires("size_nonstandard", media) is expected

    def test_a_turned_clip_is_named_by_the_size_it_shows(self) -> None:
        media = clip(width=1088, height=1904, rotation=90)

        assert message_of(media, "size_nonstandard").startswith("1904x1088 is not")

    def test_a_clip_that_has_the_projects_own_size_needs_no_scaling(self) -> None:
        media = clip(width=1904, height=1088)

        assert not fires("size_nonstandard", media, Expectation(size=(1904, 1088)))
        assert fires("size_nonstandard", media, Expectation(size=(1920, 1080)))

    def test_the_projects_size_is_met_after_the_turn_too(self) -> None:
        media = clip(width=1088, height=1904, rotation=90)

        assert not fires("size_nonstandard", media, Expectation(size=(1904, 1088)))

    @pytest.mark.parametrize("missing", ["width", "height"])
    def test_a_size_that_is_not_stated_is_not_judged(self, missing: str) -> None:
        assert not fires("size_nonstandard", clip(**{missing: None}))

    def test_the_pixel_shape_does_not_make_a_common_size_uncommon(self) -> None:
        media = clip(width=1920, height=1080, sample_aspect_ratio=Rate(4, 3))

        assert not fires("size_nonstandard", media)


class TestSizeOdd:
    @pytest.mark.parametrize(
        ("size", "sides"),
        [
            ((853, 480), "width"),
            ((854, 481), "height"),
            ((853, 481), "width and height"),
            ((1, 1), "width and height"),
        ],
    )
    def test_each_odd_side_is_named(self, size: tuple[int, int], sides: str) -> None:
        media = clip(width=size[0], height=size[1])

        assert message_of(media, "size_odd") == (
            f"{size[0]}x{size[1]} has an odd {sides}, and 4:2:0 chroma needs even sizes"
        )

    @pytest.mark.parametrize("size", [(1920, 1080), (2, 2), (854, 480), (64, 36)])
    def test_even_sides_are_left_alone(self, size: tuple[int, int]) -> None:
        assert not fires("size_odd", clip(width=size[0], height=size[1]))

    def test_the_stored_size_is_judged_not_the_shown_one(self) -> None:
        media = clip(width=853, height=480, rotation=90)

        assert message_of(media, "size_odd").startswith("853x480 has an odd width")

    @pytest.mark.parametrize("stated", [(None, 481), (853, None), (None, None)])
    def test_a_size_that_is_not_stated_is_not_judged(
        self, stated: tuple[int | None, int | None]
    ) -> None:
        assert not fires("size_odd", clip(width=stated[0], height=stated[1]))


class TestAspectDiffers:
    WIDE = Expectation(size=(1920, 1080))

    @pytest.mark.parametrize(
        ("size", "wanted", "expected"),
        [
            ((1920, 1080), (1920, 1080), False),
            ((1280, 720), (1920, 1080), False),
            ((854, 480), (1920, 1080), False),
            ((846, 484), (1920, 1080), True),
            ((832, 480), (1920, 1080), True),
            ((960, 416), (1920, 1080), True),
            ((1904, 1088), (1920, 1080), True),
            ((2544, 1456), (1920, 1080), True),
            ((1080, 1920), (1920, 1080), True),
            ((101, 100), (100, 100), False),
            ((102, 100), (100, 100), True),
            ((100, 101), (100, 100), False),
            ((100, 102), (100, 100), True),
            ((99, 100), (100, 100), False),
            ((98, 100), (100, 100), True),
        ],
    )
    def test_an_aspect_may_be_a_hundredth_off_the_projects(
        self, size: tuple[int, int], wanted: tuple[int, int], expected: bool
    ) -> None:
        media = clip(width=size[0], height=size[1])

        assert fires("aspect_differs", media, Expectation(size=wanted)) is expected

    def test_the_message_gives_both_sizes_aspects_and_the_gap(self) -> None:
        media = clip(width=846, height=484)

        assert message_of(media, "aspect_differs", self.WIDE) == (
            "the picture is 846x484 (1.748:1) and the project 1920x1080 (1.778:1), "
            "1.7 percent apart, so the conform has to crop or letterbox it"
        )

    @pytest.mark.parametrize(
        ("turn", "wanted", "expected"),
        [(90, (1080, 1920), False), (0, (1080, 1920), True), (90, (1920, 1080), True)],
    )
    def test_the_aspect_that_counts_is_the_one_shown_after_the_turn(
        self, turn: int, wanted: tuple[int, int], expected: bool
    ) -> None:
        media = clip(width=1920, height=1080, rotation=turn)

        assert fires("aspect_differs", media, Expectation(size=wanted)) is expected

    def test_the_message_names_the_size_shown_after_the_turn(self) -> None:
        media = clip(width=1920, height=1080, rotation=90)

        message = message_of(media, "aspect_differs", self.WIDE)

        assert message.startswith("the picture is 1080x1920 (0.562:1) and the project 1920x1080")

    @pytest.mark.parametrize(
        ("pixel_shape", "expected"),
        [(Rate(4, 3), False), (None, True), (Rate(1, 1), True), (Rate(32, 27), True)],
    )
    def test_the_aspect_that_counts_is_the_one_with_the_pixel_shape_in_it(
        self, pixel_shape: Rate | None, expected: bool
    ) -> None:
        media = clip(width=1440, height=1080, sample_aspect_ratio=pixel_shape)

        assert fires("aspect_differs", media, self.WIDE) is expected

    def test_without_a_project_size_there_is_nothing_to_compare(self) -> None:
        assert not fires("aspect_differs", clip(width=100, height=1000), Expectation())

    @pytest.mark.parametrize("missing", ["width", "height"])
    def test_a_size_that_is_not_stated_is_not_judged(self, missing: str) -> None:
        assert not fires("aspect_differs", clip(**{missing: None}), self.WIDE)


class TestColourUntagged:
    @pytest.mark.parametrize(
        ("missing", "named"),
        [
            (("colour_primaries",), "primaries"),
            (("colour_transfer",), "transfer"),
            (("colour_space",), "matrix"),
            (("colour_primaries", "colour_transfer"), "primaries and transfer"),
            (("colour_primaries", "colour_space"), "primaries and matrix"),
            (("colour_transfer", "colour_space"), "transfer and matrix"),
            (
                ("colour_primaries", "colour_transfer", "colour_space"),
                "primaries, transfer and matrix",
            ),
        ],
    )
    def test_every_tag_that_is_missing_is_named(self, missing: tuple[str, ...], named: str) -> None:
        media = clip(**dict.fromkeys(missing))

        assert message_of(media, "colour_untagged") == (
            f"the stream does not tag its colour {named}, so Resolve has to guess the colour "
            "space; H.264 AI outputs carry no tags"
        )

    def test_a_stream_with_all_three_tags_is_tagged(self) -> None:
        assert not fires("colour_untagged", clip())

    def test_the_range_is_no_part_of_the_colour_space(self) -> None:
        assert not fires("colour_untagged", clip(colour_range=None))


class TestColourHdr:
    @pytest.mark.parametrize(
        ("primaries", "transfer", "expected"),
        [
            ("bt709", "bt709", False),
            ("bt709", "smpte2084", True),
            ("bt709", "arib-std-b67", True),
            ("bt2020", "bt709", True),
            ("bt2020", "smpte2084", True),
            ("bt709", "bt2020-10", False),
            ("bt709", "bt2020-12", False),
            ("smpte432", "bt709", False),
            ("bt2020", None, True),
            (None, "smpte2084", True),
            (None, None, False),
            ("BT2020", "BT709", False),
        ],
    )
    def test_pq_hlg_or_wide_gamut_primaries_make_a_clip_hdr(
        self, primaries: str | None, transfer: str | None, expected: bool
    ) -> None:
        media = clip(colour_primaries=primaries, colour_transfer=transfer)

        assert fires("colour_hdr", media) is expected

    def test_the_message_quotes_what_the_stream_says(self) -> None:
        media = clip(
            colour_primaries="bt2020", colour_transfer="smpte2084", colour_space="bt2020nc"
        )

        assert message_of(media, "colour_hdr") == (
            "the stream is tagged HDR (transfer 'smpte2084', primaries 'bt2020'); "
            "on an SDR timeline it looks flat until mapped"
        )

    def test_a_tag_that_is_not_stated_reads_as_none(self) -> None:
        message = message_of(clip(colour_primaries="bt2020", colour_transfer=None), "colour_hdr")

        assert "(transfer None, primaries 'bt2020')" in message

    def test_a_hostile_tag_cannot_break_the_line(self) -> None:
        hostile = "\x1b[31m" + "smpte2084\nforged: line " * 20
        media = clip(colour_primaries=hostile, colour_transfer="smpte2084")

        message = message_of(media, "colour_hdr")

        assert "\x1b" not in message
        assert "\n" not in message
        assert len(message) < 240


class TestAacAudio:
    @pytest.mark.parametrize(
        ("codec", "expected"),
        [
            ("aac", True),
            ("pcm_s24le", False),
            ("pcm_s16le", False),
            ("flac", False),
            ("mp3", False),
            ("opus", False),
            ("aac_latm", False),
            ("AAC", False),
            (None, False),
        ],
    )
    def test_only_aac_sound_is_flagged(self, codec: str | None, expected: bool) -> None:
        assert fires("aac_audio", sound(codec=codec)) is expected

    def test_the_message_points_at_the_fix_and_the_ledger(self) -> None:
        message = message_of(sound(codec="aac"), "aac_audio")

        assert message == (
            "the sound is AAC, which Resolve on Linux Studio imports as silence; dvr-prepare "
            "converts it to PCM (ledger entry media-pool-aac-input-silent)"
        )
        assert AAC_LEDGER_ID == "media-pool-aac-input-silent"

    def test_the_ledger_entry_the_message_names_exists(self) -> None:
        ledger = json.loads((DATA_DIR / "traps.json").read_text(encoding="utf-8"))

        assert AAC_LEDGER_ID in {entry["id"] for entry in ledger}

    def test_a_clip_without_sound_has_nothing_to_flag(self) -> None:
        assert not fires("aac_audio", healthy_media(audio=None, audio_streams=0))


class TestAudioRate:
    @pytest.mark.parametrize(
        ("rate", "expected"),
        [(48000, False), (32000, True), (44100, True), (96000, True), (47999, True), (None, False)],
    )
    def test_the_sound_must_run_at_the_projects_rate(
        self, rate: int | None, expected: bool
    ) -> None:
        assert fires("audio_rate", sound(sample_rate=rate)) is expected

    @pytest.mark.parametrize(("wanted", "expected"), [(44100, False), (48000, True), (None, False)])
    def test_the_projects_rate_is_the_one_asked_for(
        self, wanted: int | None, expected: bool
    ) -> None:
        media = sound(sample_rate=44100)

        assert fires("audio_rate", media, Expectation(audio_rate=wanted)) is expected

    def test_the_message_gives_both_rates(self) -> None:
        message = message_of(sound(sample_rate=32000), "audio_rate")

        assert message == (
            "the sound runs at 32000 Hz and the project at 48000 Hz; dvr-prepare resamples it"
        )

    def test_a_clip_without_sound_has_no_rate(self) -> None:
        assert not fires("audio_rate", healthy_media(audio=None, audio_streams=0))


class TestAudioLength:
    @pytest.mark.parametrize(
        ("picture_s", "sound_s", "expected"),
        [
            (5.0, 5.0, False),
            (5.0, 5.25, False),
            (5.0, 5.26, True),
            (5.0, 4.75, False),
            (5.0, 4.74, True),
            (5.0, 5.199, False),
            (5.0, 4.913, False),
            (5.0, 0.0, True),
            (5.0, 50.0, True),
            (5.041667, 5.291667, False),
            (5.041667, 5.291668, True),
            (5.041667, 4.791667, False),
            (5.041667, 4.791666, True),
            (0.1, 0.35, False),
            (0.3, 0.55, False),
        ],
    )
    def test_the_sound_may_be_a_quarter_second_off_the_picture(
        self, picture_s: float, sound_s: float, expected: bool
    ) -> None:
        media = healthy_media(
            video=healthy_video(duration_s=picture_s), audio=healthy_audio(duration_s=sound_s)
        )

        assert fires("audio_length", media) is expected

    def test_the_message_gives_both_lengths_and_the_signed_gap(self) -> None:
        media = healthy_media(
            video=healthy_video(duration_s=5.041667), audio=healthy_audio(duration_s=5.3)
        )

        assert message_of(media, "audio_length") == (
            "the sound is 5.3 s long and the picture 5.042 s, +0.258 s apart, over the 0.25 s limit"
        )

    def test_a_shorter_sound_has_a_minus_sign(self) -> None:
        media = healthy_media(
            video=healthy_video(duration_s=5.0), audio=healthy_audio(duration_s=4.5)
        )

        assert "-0.500 s apart" in message_of(media, "audio_length")

    def test_the_container_length_stands_in_for_a_picture_that_states_none(self) -> None:
        media = healthy_media(
            duration_s=5.0,
            video=healthy_video(duration_s=None),
            audio=healthy_audio(duration_s=6.0),
        )

        assert "the picture 5 s" in message_of(media, "audio_length")

    def test_the_pictures_own_length_beats_the_containers(self) -> None:
        media = healthy_media(
            duration_s=6.0,
            video=healthy_video(duration_s=5.0),
            audio=healthy_audio(duration_s=6.0),
        )

        assert "the picture 5 s" in message_of(media, "audio_length")

    @pytest.mark.parametrize(
        "media",
        [
            healthy_media(duration_s=None, video=healthy_video(duration_s=None)),
            healthy_media(audio=healthy_audio(duration_s=None)),
            healthy_media(audio=None, audio_streams=0),
        ],
    )
    def test_a_length_that_is_not_stated_is_not_compared(self, media: MediaFacts) -> None:
        assert not fires("audio_length", media)


class TestInterlaced:
    @pytest.mark.parametrize(
        ("order", "expected"),
        [
            ("progressive", False),
            (None, False),
            ("tt", True),
            ("bb", True),
            ("tb", True),
            ("bt", True),
            ("TT", False),
            ("paff", False),
        ],
    )
    def test_four_field_orders_mean_interlaced(self, order: str | None, expected: bool) -> None:
        assert fires("interlaced", clip(field_order=order)) is expected

    def test_the_message_quotes_the_field_order(self) -> None:
        message = message_of(clip(field_order="bt"), "interlaced")

        assert message == "the picture is interlaced (field order 'bt'); it needs deinterlacing"


class TestRotated:
    @pytest.mark.parametrize(
        ("turn", "stored", "shown"),
        [
            (90, "1920x1080", "1080x1920"),
            (270, "1920x1080", "1080x1920"),
            (180, "1920x1080", "1920x1080"),
        ],
    )
    def test_a_clip_flagged_to_show_turned_says_how(
        self, turn: int, stored: str, shown: str
    ) -> None:
        message = message_of(clip(width=1920, height=1080, rotation=turn), "rotated")

        assert message == (
            f"the picture is flagged to show {turn} degrees clockwise "
            f"({stored} stored, {shown} shown)"
        )

    def test_an_upright_clip_is_left_alone(self) -> None:
        assert not fires("rotated", clip(rotation=0))

    def test_a_clip_with_no_size_cannot_say_how(self) -> None:
        assert not fires("rotated", clip(rotation=90, width=None))


class TestNonSquarePixels:
    @pytest.mark.parametrize(
        ("shape", "expected"),
        [
            (None, False),
            (Rate(1, 1), False),
            (Rate(2, 2), False),
            (Rate(4, 3), True),
            (Rate(3, 4), True),
            (Rate(32, 27), True),
            (Rate(1001, 1000), True),
        ],
    )
    def test_a_defined_pixel_shape_other_than_square_is_flagged(
        self, shape: Rate | None, expected: bool
    ) -> None:
        assert fires("non_square_pixels", clip(sample_aspect_ratio=shape)) is expected

    def test_the_message_gives_the_shape_the_way_ffprobe_writes_it(self) -> None:
        message = message_of(clip(sample_aspect_ratio=Rate(4, 3)), "non_square_pixels")

        assert message == (
            "the pixels are not square (sample aspect ratio 4:3), so the picture shows wider or "
            "narrower than it is stored"
        )


class TestFrameCountClaim:
    @pytest.mark.parametrize(
        ("counted", "claimed", "expected"),
        [(121, 121, False), (83, 180, True), (25, 24, True), (1, 2, True), (0, 1, True)],
    )
    def test_the_header_must_claim_what_was_counted(
        self, counted: int, claimed: int, expected: bool
    ) -> None:
        media = clip(frames=counted, frames_claimed=claimed)

        assert fires("frame_count_claim", media) is expected

    def test_the_message_gives_both_counts(self) -> None:
        message = message_of(clip(frames=83, frames_claimed=180), "frame_count_claim")

        assert message == (
            "the header claims 180 frames but 83 were counted; a cut-off or damaged file does this"
        )

    def test_a_header_with_no_claim_is_not_wrong(self) -> None:
        assert not fires("frame_count_claim", clip(frames=83, frames_claimed=None))

    def test_a_count_that_is_only_the_claim_has_nothing_to_differ_from(self) -> None:
        media = clip(frames=83, frames_claimed=180, frames_counted=False)

        assert not fires("frame_count_claim", media)


class TestSeveralVideoStreams:
    @pytest.mark.parametrize(("streams", "expected"), [(1, False), (2, True), (5, True)])
    def test_only_the_first_of_several_pictures_is_probed(
        self, streams: int, expected: bool
    ) -> None:
        assert fires("several_video_streams", healthy_media(video_streams=streams)) is expected

    def test_the_message_counts_the_streams(self) -> None:
        message = message_of(healthy_media(video_streams=3), "several_video_streams")

        assert message == "the file has 3 video streams and only the first was probed"
