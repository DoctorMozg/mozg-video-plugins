"""Claims about a file: how they are read, and when the file proves or refutes them."""

from __future__ import annotations

import math
import re

import pytest
import verify_docs as vd
from dvrkit.deliver import Loudness
from dvrkit.mp4_boxes import Mp4Layout
from dvrkit.probe import Rate
from dvrkit.verify_claims import (
    CLAIM_KEYS,
    CLAIM_SPECS,
    ClaimChecker,
    ClaimError,
    Claims,
    ClaimValue,
    claims_help,
)
from dvrkit.verify_model import ClaimResult, ClaimStatus, OpenGop, ToolMissingError

VERIFIED, CONTRADICTED, UNVERIFIED = (
    ClaimStatus.VERIFIED,
    ClaimStatus.CONTRADICTED,
    ClaimStatus.UNVERIFIED,
)
NTSC = Rate(30000, 1001)


def judge(key: str, claimed: ClaimValue, **changes: object) -> ClaimResult:
    """The verdict on one claim about the healthy file, with some measurements replaced."""
    return ClaimChecker(vd.measures(**changes)).check(key, claimed)


def sound(integrated: float, peak: float) -> Loudness:
    return Loudness(integrated=integrated, true_peak=peak)


def picture(**changes: object) -> dict[str, object]:
    return {"facts": vd.facts_with(changes)}


def rates(rate: Rate | None) -> dict[str, object]:
    return picture(r_frame_rate=rate, avg_frame_rate=rate)


class TestReadingPairs:
    @pytest.mark.parametrize(
        ("pair", "key", "value"),
        [
            ("width=1080", "width", 1080),
            ("width=1", "width", 1),
            ("size=1x1", "size", (1, 1)),
            ("video_codec=" + "c" * 40, "video_codec", "c" * 40),
            ("height= 1920 ", "height", 1920),
            (" width =1080", "width", 1080),
            ("size=1080x1920", "size", (1080, 1920)),
            ("size=1080X1920", "size", (1080, 1920)),
            ("fps=29.97", "fps", 29.97),
            ("duration_s=61", "duration_s", 61.0),
            ("video_codec=H.264", "video_codec", "H.264"),
            ("pix_fmt=yuv420p", "pix_fmt", "yuv420p"),
            ("audio_codec=aac", "audio_codec", "aac"),
            ("audio_rate=48000", "audio_rate", 48000),
            ("audio_channels=2", "audio_channels", 2),
            ("audio_bitrate_kbps=192", "audio_bitrate_kbps", 192.0),
            ("edit_list=NONE", "edit_list", "none"),
            ("edit_list=present", "edit_list", "present"),
            ("faststart=True", "faststart", True),
            ("closed_gop=false", "closed_gop", False),
            ("lufs=-14", "lufs", -14.0),
            ("lufs=+1.5", "lufs", 1.5),
            ("true_peak_dbtp=-1.5", "true_peak_dbtp", -1.5),
            ("has_audio=true", "has_audio", True),
            ("color_tags=BT709", "color_tags", "bt709"),
        ],
    )
    def test_each_key_takes_the_value_in_its_own_form(
        self, pair: str, key: str, value: ClaimValue
    ) -> None:
        assert Claims.read([pair]).items == ((key, value),)

    @pytest.mark.parametrize(
        ("pair", "message"),
        [
            ("fpss=30", r"^unknown claim key 'fpss'; valid keys: width, height, size, fps, "),
            ("FPS=30", r"^unknown claim key 'FPS'"),
            ("=30", r"^unknown claim key ''"),
            ("fps", r"^--expect needs KEY=VALUE, got 'fps'$"),
            (
                "width=0",
                r"^claim 'width' \(--expect\) must be a whole number of at least 1 such as 1080, "
                r"got '0'$",
            ),
            ("width=-5", "must be a whole number of at least 1 such as 1080, got '-5'"),
            ("width=1.5", "must be a whole number of at least 1 such as 1080, got '1.5'"),
            ("width=1e3", "must be a whole number of at least 1 such as 1080, got '1e3'"),
            ("width=1234567890", "must be a whole number of at least 1"),
            ("fps=0", "must be a positive number such as 29.97, got '0'"),
            ("fps=-24", "must be a positive number such as 29.97"),
            ("fps=fast", "must be a positive number such as 29.97, got 'fast'"),
            ("fps=nan", "must be a positive number"),
            ("lufs=loud", "must be a number such as -14, got 'loud'"),
            ("lufs=inf", "must be a number such as -14"),
            ("size=1080", "must be WIDTHxHEIGHT such as 1080x1920, got '1080'"),
            ("size=0x1080", "must be WIDTHxHEIGHT such as 1080x1920, got '0x1080'"),
            ("size=1080x", "must be WIDTHxHEIGHT"),
            ("video_codec=", "must be a name such as h264, got ''"),
            ("pix_fmt=" + "p" * 41, "must be a name such as yuv420p"),
            ("faststart=maybe", "must be true or false, got 'maybe'"),
            ("edit_list=some", "must be none or present, got 'some'"),
            ("color_tags=bt2020", "must be bt709, got 'bt2020'"),
        ],
    )
    def test_a_claim_in_the_wrong_form_is_refused_with_what_was_expected(
        self, pair: str, message: str
    ) -> None:
        with pytest.raises(ClaimError, match=message):
            Claims.read([pair])

    def test_a_key_given_twice_is_refused_even_with_the_same_value(self) -> None:
        with pytest.raises(ClaimError, match=r"^claim 'fps' is given twice$"):
            Claims.read(["fps=30", "fps=30"])

    def test_a_hostile_key_cannot_break_the_message(self) -> None:
        with pytest.raises(ClaimError) as raised:
            Claims.read(["fps\nINJECTED" + "x" * 500 + "=30"])
        assert "\n" not in raised.value.args[0]
        assert len(raised.value.args[0]) < 400

    def test_no_claims_are_none(self) -> None:
        assert Claims.read().items == ()


class TestReadingAFile:
    def test_numbers_flags_and_names_keep_their_json_types(self) -> None:
        document = {"fps": 30, "faststart": False, "lufs": -14.5, "size": "1080x1920", "width": 7}
        assert Claims.read(document=document).items == (
            ("fps", 30),
            ("faststart", False),
            ("lufs", -14.5),
            ("size", (1080, 1920)),
            ("width", 7),
        )

    def test_pairs_come_before_the_file_in_the_order_given(self) -> None:
        found = Claims.read(["lufs=-14", "fps=30"], {"width": 1080, "audio_rate": 48000})
        assert [key for key, _ in found.items] == ["lufs", "fps", "width", "audio_rate"]

    @pytest.mark.parametrize(
        ("key", "value"),
        [("width", 1), ("width", 10**9), ("fps", 10**9), ("lufs", -(10**9)), ("lufs", 0)],
    )
    def test_the_limits_of_a_number_are_inside(self, key: str, value: int) -> None:
        assert Claims.read(document={key: value}).items == ((key, value),)

    def test_a_key_in_both_places_is_refused(self) -> None:
        with pytest.raises(ClaimError, match=r"^claim 'fps' is given twice$"):
            Claims.read(["fps=30"], {"fps": 30})

    def test_an_unknown_key_in_the_file_names_the_valid_ones(self) -> None:
        with pytest.raises(ClaimError, match="unknown claim key 'bitrate'; valid keys: width"):
            Claims.read(document={"bitrate": 1})

    @pytest.mark.parametrize(
        ("key", "raw", "words"),
        [
            ("width", "1080", "claim 'width' (claims file) must be a whole number of at least 1"),
            ("width", True, "got True"),
            ("width", 1080.0, "got 1080.0"),
            ("width", 0, "got 0"),
            ("width", 10**400, "must be a whole number of at least 1"),
            ("fps", True, "must be a positive number"),
            ("fps", -1, "must be a positive number"),
            ("fps", 0, "must be a positive number"),
            ("fps", 10**9 + 1, "must be a positive number"),
            ("lufs", -(10**9) - 1, "must be a number"),
            ("width", 10**9 + 1, "must be a whole number"),
            ("fps", math.inf, "must be a positive number"),
            ("fps", math.nan, "must be a positive number"),
            ("fps", "30", "got '30'"),
            ("lufs", None, "got None"),
            ("lufs", [1], "got a list"),
            ("lufs", 10**400, "must be a number such as -14"),
            ("faststart", "true", "must be true or false, got 'true'"),
            ("faststart", 1, "must be true or false, got 1"),
            ("size", [1080, 1920], "got a list"),
            ("size", {"width": 1}, "got a dict"),
            ("edit_list", True, "must be none or present, got True"),
            ("video_codec", 264, "got 264"),
        ],
    )
    def test_a_value_of_the_wrong_type_is_refused(self, key: str, raw: object, words: str) -> None:
        with pytest.raises(ClaimError, match=r"^claim '" + key + r"' \(claims file\)") as raised:
            Claims.read(document={key: raw})
        assert words in raised.value.args[0]


class TestHelp:
    def test_every_key_is_listed_with_the_form_of_its_value(self) -> None:
        text = claims_help()
        assert text.splitlines()[0] == "claim keys:"
        assert len(text.splitlines()) == len(CLAIM_SPECS) + 1
        assert all(f"  {spec.key} " in text and spec.expects in text for spec in CLAIM_SPECS)

    def test_the_descriptions_line_up_on_the_longest_key(self) -> None:
        text = claims_help()
        assert f"\n  {'width':<18}  a whole number of at least 1 such as 1080; " in text
        assert "\n  audio_bitrate_kbps  a positive number such as 192; " in text

    def test_the_keys_are_the_ones_the_task_names(self) -> None:
        assert CLAIM_KEYS == (
            "width",
            "height",
            "size",
            "fps",
            "duration_s",
            "video_codec",
            "pix_fmt",
            "audio_codec",
            "audio_rate",
            "audio_channels",
            "audio_bitrate_kbps",
            "edit_list",
            "faststart",
            "closed_gop",
            "lufs",
            "true_peak_dbtp",
            "has_audio",
            "color_tags",
        )


HOLDS: list[tuple[str, ClaimValue]] = [
    ("width", 1080),
    ("height", 1920),
    ("size", (1080, 1920)),
    ("fps", 30.0),
    ("duration_s", 3.0),
    ("video_codec", "h264"),
    ("video_codec", "H.264"),
    ("video_codec", "AVC"),
    ("pix_fmt", "YUV420P"),
    ("audio_codec", "AAC"),
    ("audio_rate", 48000),
    ("audio_channels", 2),
    ("audio_bitrate_kbps", 192.0),
    ("edit_list", "none"),
    ("faststart", True),
    ("closed_gop", True),
    ("lufs", -14.0),
    ("true_peak_dbtp", -1.5),
    ("has_audio", True),
    ("color_tags", "bt709"),
]


class TestTheFileAgrees:
    @pytest.mark.parametrize(("key", "claimed"), HOLDS)
    def test_a_true_statement_is_verified(self, key: str, claimed: ClaimValue) -> None:
        assert judge(key, claimed).status is VERIFIED

    @pytest.mark.parametrize("claimed", ["hevc", "H.265", "h265", "HEVC"])
    def test_the_names_of_the_same_codec_are_one_codec(self, claimed: str) -> None:
        result = judge("video_codec", claimed, facts=vd.facts_with({"codec": "hevc"}))
        assert result.status is VERIFIED

    def test_the_result_carries_the_claim_as_made_and_the_measurement(self) -> None:
        result = judge("size", (1080, 1920))
        assert (result.key, result.claimed, result.measured) == ("size", "1080x1920", "1080x1920")

    def test_claims_come_back_in_the_order_they_were_given(self) -> None:
        claims = Claims.read(["lufs=-14", "fps=24", "width=1080"])
        results = ClaimChecker(vd.measures()).check_all(claims)
        assert [(r.key, r.status) for r in results] == [
            ("lufs", VERIFIED),
            ("fps", CONTRADICTED),
            ("width", VERIFIED),
        ]


class TestTheFileDisagrees:
    @pytest.mark.parametrize(
        ("key", "claimed", "changes", "measured"),
        [
            ("width", 720, {}, 1080),
            ("height", 1280, {}, 1920),
            ("size", (720, 1280), {}, "1080x1920"),
            ("size", (1080, 1920), picture(width=1920, height=1080), "1920x1080"),
            ("fps", 24.0, {}, 30.0),
            ("fps", 30.0, rates(NTSC), 29.97),
            ("video_codec", "hevc", {}, "h264"),
            ("video_codec", "h265", {}, "h264"),
            ("pix_fmt", "yuv422p", {}, "yuv420p"),
            ("audio_codec", "mp3", {}, "aac"),
            ("audio_rate", 44100, {}, 48000),
            ("audio_channels", 1, {}, 2),
            ("audio_bitrate_kbps", 128.0, {}, 192.0),
            ("faststart", False, {}, True),
            ("faststart", True, {"layout": vd.layout(moov_offset=900)}, False),
            ("closed_gop", False, {}, True),
            ("lufs", -20.0, {}, -14.0),
            ("true_peak_dbtp", -3.0, {}, -1.5),
            ("has_audio", False, {}, True),
        ],
    )
    def test_a_false_statement_is_contradicted_with_both_values(
        self, key: str, claimed: ClaimValue, changes: dict[str, object], measured: object
    ) -> None:
        result = judge(key, claimed, **changes)
        assert result.status is CONTRADICTED
        assert result.measured == measured

    def test_a_claim_of_a_different_frame_rate_names_the_tolerance(self) -> None:
        result = judge("fps", 30.0, **rates(NTSC))
        assert (result.measured, result.reason) == (29.97, "tolerance 0.01 fps")
        assert result.detail == "measured 29.97 (tolerance 0.01 fps)"

    @pytest.mark.parametrize(
        ("claimed", "expected"), [(29.97, VERIFIED), (30.0, CONTRADICTED), (30.009, CONTRADICTED)]
    )
    def test_29_97_is_not_30(self, claimed: float, expected: ClaimStatus) -> None:
        assert judge("fps", claimed, **rates(NTSC)).status is expected

    def test_a_variable_rate_is_judged_by_its_average(self) -> None:
        changes = picture(r_frame_rate=Rate(60, 1), avg_frame_rate=Rate(2997, 100))
        assert judge("fps", 29.97, **changes).status is VERIFIED

    @pytest.mark.parametrize(
        ("claimed", "expected"),
        [
            (3.0, VERIFIED),
            (3.033, VERIFIED),
            (2.967, VERIFIED),
            (3.04, CONTRADICTED),
            (2.9, CONTRADICTED),
        ],
    )
    def test_a_length_may_be_off_by_one_frame(self, claimed: float, expected: ClaimStatus) -> None:
        assert judge("duration_s", claimed).status is expected

    def test_a_length_off_by_exactly_one_frame_still_holds(self) -> None:
        film = {"r_frame_rate": Rate(25, 1), "avg_frame_rate": Rate(25, 1)}
        changes = {"facts": vd.facts_with(film, duration_s=3.04)}
        assert judge("duration_s", 3.0, **changes).status is VERIFIED

    def test_a_rotated_picture_is_judged_by_what_is_displayed(self) -> None:
        turned = picture(width=1920, height=1080, rotation=90)
        assert judge("size", (1080, 1920), **turned).status is VERIFIED

    def test_the_length_tolerance_is_named(self) -> None:
        result = judge("duration_s", 3.5)
        assert (result.measured, result.reason) == (3.0, "tolerance one frame, 0.033 s")

    @pytest.mark.parametrize(
        ("claimed", "expected"),
        [(192.0, VERIFIED), (188.5, VERIFIED), (188.0, CONTRADICTED), (195.0, VERIFIED)],
    )
    def test_an_audio_bit_rate_may_be_two_percent_off(
        self, claimed: float, expected: ClaimStatus
    ) -> None:
        assert judge("audio_bitrate_kbps", claimed).status is expected

    def test_two_percent_exactly_still_holds(self) -> None:
        changes = {"facts": vd.facts(audio=vd.audio(bit_rate=196_000))}
        assert judge("audio_bitrate_kbps", 200.0, **changes).status is VERIFIED
        assert judge("audio_bitrate_kbps", 200.1, **changes).status is CONTRADICTED

    @pytest.mark.parametrize(
        ("claimed", "expected"),
        [(-14.0, VERIFIED), (-13.5, VERIFIED), (-14.5, VERIFIED), (-13.4, CONTRADICTED)],
    )
    def test_loudness_may_be_half_a_unit_off(self, claimed: float, expected: ClaimStatus) -> None:
        assert judge("lufs", claimed).status is expected

    @pytest.mark.parametrize(
        ("claimed", "expected"), [(-1.0, VERIFIED), (-2.0, VERIFIED), (-0.9, CONTRADICTED)]
    )
    def test_a_true_peak_may_be_half_a_decibel_off(
        self, claimed: float, expected: ClaimStatus
    ) -> None:
        assert judge("true_peak_dbtp", claimed).status is expected

    @pytest.mark.parametrize(
        ("space", "measured"),
        [
            ("bt470bg", "primaries bt709, transfer bt709, matrix bt470bg"),
            (None, "primaries bt709, transfer bt709, matrix -"),
        ],
    )
    def test_colour_tags_that_are_not_all_bt709_are_contradicted(
        self, space: str | None, measured: str
    ) -> None:
        result = judge("color_tags", "bt709", **picture(colour_space=space))
        assert (result.status, result.measured) == (CONTRADICTED, measured)

    def test_a_file_with_edit_lists_contradicts_none_and_confirms_present(self) -> None:
        edited = {"layout": vd.layout(tracks=(vd.edit_track("vide"), vd.edit_track("soun", 2)))}
        none = judge("edit_list", "none", **edited)
        present = judge("edit_list", "present", **edited)
        assert (none.status, none.measured, none.reason) == (
            CONTRADICTED,
            "present",
            "2 edit list(s)",
        )
        assert present.status is VERIFIED

    def test_a_file_without_edit_lists_contradicts_present(self) -> None:
        result = judge("edit_list", "present")
        assert (result.status, result.measured, result.reason) == (CONTRADICTED, "none", None)

    @pytest.mark.parametrize(
        ("claimed", "told", "expected"),
        [
            (False, OpenGop(True, "x264 wrote open_gop=1"), VERIFIED),
            (True, OpenGop(True, "x264 wrote open_gop=1"), CONTRADICTED),
            (False, OpenGop(False, "x264 wrote open_gop=0"), CONTRADICTED),
        ],
    )
    def test_the_encoder_settles_open_against_closed(
        self, claimed: bool, told: OpenGop, expected: ClaimStatus
    ) -> None:
        result = judge("closed_gop", claimed, open_gop=told)
        assert (result.status, result.reason) == (expected, told.evidence)


class TestMissingStreams:
    @pytest.mark.parametrize(
        ("key", "claimed"),
        [
            ("width", 1080),
            ("height", 1920),
            ("size", (1080, 1920)),
            ("fps", 30.0),
            ("video_codec", "h264"),
            ("pix_fmt", "yuv420p"),
            ("color_tags", "bt709"),
        ],
    )
    def test_a_claim_about_a_picture_the_file_lacks_is_contradicted(
        self, key: str, claimed: ClaimValue
    ) -> None:
        result = judge(key, claimed, facts=vd.facts(video=None))
        assert (result.status, result.measured) == (CONTRADICTED, "no video stream")

    @pytest.mark.parametrize(
        ("key", "claimed"),
        [
            ("audio_codec", "aac"),
            ("audio_rate", 48000),
            ("audio_channels", 2),
            ("audio_bitrate_kbps", 192.0),
            ("lufs", -14.0),
            ("true_peak_dbtp", -1.0),
        ],
    )
    def test_a_claim_about_a_sound_the_file_lacks_is_contradicted(
        self, key: str, claimed: ClaimValue
    ) -> None:
        result = judge(key, claimed, facts=vd.facts(audio=None))
        assert (result.status, result.measured) == (CONTRADICTED, "no audio stream")

    @pytest.mark.parametrize(("claimed", "expected"), [(False, VERIFIED), (True, CONTRADICTED)])
    def test_has_audio_is_answered_by_the_streams(
        self, claimed: bool, expected: ClaimStatus
    ) -> None:
        assert judge("has_audio", claimed, facts=vd.facts(audio=None)).status is expected

    def test_the_length_of_a_file_without_a_picture_has_no_frame_to_be_judged_by(self) -> None:
        result = judge("duration_s", 3.0, facts=vd.facts(video=None))
        assert result.status is UNVERIFIED
        assert result.reason == "the file reports no frame rate, so one frame has no length"


class TestSilence:
    @pytest.mark.parametrize("heard", [sound(-70.0, -math.inf), sound(-70.0, -3.0)])
    def test_a_file_the_meter_cannot_hear_contradicts_any_loudness(self, heard: Loudness) -> None:
        result = judge("lufs", -14.0, loudness=heard)
        assert (result.status, result.measured) == (CONTRADICTED, -math.inf)
        assert result.reason == "silent or shorter than 0.4 s: no reading"

    def test_silence_has_no_peak(self) -> None:
        result = judge("true_peak_dbtp", -1.0, loudness=sound(-70.0, -math.inf))
        assert (result.status, result.measured) == (CONTRADICTED, -math.inf)
        assert result.reason == "silent audio has no peak"

    def test_a_clip_too_short_for_the_meter_still_has_a_peak(self) -> None:
        result = judge("true_peak_dbtp", -3.0, loudness=sound(-70.0, -3.0))
        assert result.status is VERIFIED

    def test_the_result_is_valid_json(self) -> None:
        result = judge("lufs", -14.0, loudness=sound(-70.0, -math.inf))
        assert result.as_dict()["measured"] == "-inf"


NO_FILE = vd.cannot("ffprobe could not read 'a.mp4'")


class TestWhatCannotBeMeasured:
    @pytest.mark.parametrize(
        ("key", "claimed"),
        [
            (key, value)
            for key, value in HOLDS
            if key not in ("edit_list", "faststart", "closed_gop", "lufs", "true_peak_dbtp")
        ],
    )
    def test_facts_that_cannot_be_read_leave_a_claim_unverified_with_the_reason(
        self, key: str, claimed: ClaimValue
    ) -> None:
        result = judge(key, claimed, facts=NO_FILE)
        assert (result.status, result.reason) == (UNVERIFIED, "ffprobe could not read 'a.mp4'")

    @pytest.mark.parametrize(
        ("key", "claimed", "failing"),
        [
            ("edit_list", "none", "layout"),
            ("faststart", True, "layout"),
            ("closed_gop", True, "open_gop"),
            ("lufs", -14.0, "loudness"),
            ("true_peak_dbtp", -1.0, "loudness"),
        ],
    )
    def test_a_failing_measurement_leaves_its_claims_unverified(
        self, key: str, claimed: ClaimValue, failing: str
    ) -> None:
        result = judge(key, claimed, **{failing: vd.cannot("it did not work")})
        assert (result.status, result.reason, result.measured) == (
            UNVERIFIED,
            "it did not work",
            None,
        )

    @pytest.mark.parametrize(
        ("key", "claimed", "changes", "reason"),
        [
            ("width", 1080, picture(width=None), "the picture reports no width and height"),
            ("size", (1, 1), picture(height=None), "the picture reports no width and height"),
            ("video_codec", "h264", picture(codec=None), "the file does not report the name"),
            ("pix_fmt", "yuv420p", picture(pix_fmt=None), "the file does not report the name"),
            ("fps", 30.0, rates(None), "the picture reports no frame rate"),
            ("duration_s", 3.0, rates(None), "the file reports no frame rate, so one frame"),
            (
                "duration_s",
                3.0,
                {"facts": vd.facts(duration_s=None)},
                "the file reports no duration",
            ),
            (
                "audio_rate",
                48000,
                {"facts": vd.facts(audio=vd.audio(sample_rate=None))},
                "the file does not report what this claim is about",
            ),
            (
                "audio_bitrate_kbps",
                192.0,
                {"facts": vd.facts(audio=vd.audio(bit_rate=None))},
                "the audio stream reports no bit rate",
            ),
            (
                "edit_list",
                "none",
                {"layout": Mp4Layout()},
                "the file has no moov box, so its edit lists cannot be read",
            ),
            (
                "faststart",
                True,
                {"layout": vd.layout(moov_offset=None, mdat_offset=None)},
                "the file has no moov box, so the order of the boxes is unknown",
            ),
            (
                "faststart",
                True,
                {"layout": vd.layout(mdat_offset=None)},
                "the file has no mdat box, so the order of the boxes is unknown",
            ),
            (
                "closed_gop",
                True,
                {"open_gop": OpenGop(None, "no x264 settings text")},
                "closed GOP cannot be verified: no x264 settings text",
            ),
        ],
    )
    def test_data_the_file_does_not_give_leaves_a_claim_unverified(
        self, key: str, claimed: ClaimValue, changes: dict[str, object], reason: str
    ) -> None:
        result = judge(key, claimed, **changes)
        assert result.status is UNVERIFIED
        assert result.reason is not None
        assert result.reason.startswith(reason)

    @pytest.mark.parametrize("key", CLAIM_KEYS)
    def test_nothing_is_verified_when_nothing_can_be_measured(self, key: str) -> None:
        samples: dict[str, ClaimValue] = dict(HOLDS)
        broken = vd.measures(facts=NO_FILE, layout=NO_FILE, open_gop=NO_FILE, loudness=NO_FILE)
        result = ClaimChecker(broken).check(key, samples[key])
        assert (result.status, result.reason) == (UNVERIFIED, "ffprobe could not read 'a.mp4'")

    def test_a_missing_ffprobe_ends_the_run_instead_of_hiding_in_the_table(self) -> None:
        with pytest.raises(ToolMissingError, match="no ffprobe"):
            judge("width", 1080, facts=ToolMissingError("no ffprobe"))

    @pytest.mark.parametrize(
        ("key", "claimed", "words"),
        [
            ("width", 0, "claimed for width must be a whole number of at least 1 such as 1080"),
            ("width", True, "got True"),
            ("width", 1080.0, "got 1080.0"),
            ("fps", "30", "claimed for fps must be a positive number such as 29.97, got '30'"),
            ("fps", True, "got True"),
            ("fps", -1.0, "got -1.0"),
            ("lufs", math.nan, "claimed for lufs must be a number such as -14, got nan"),
            ("lufs", math.inf, "got inf"),
            ("faststart", 1, "claimed for faststart must be true or false, got 1"),
            ("size", "1080x1920", "claimed for size must be WIDTHxHEIGHT such as 1080x1920"),
            ("size", (1080,), "got (1080,)"),
            ("size", (0, 1), "got (0, 1)"),
            ("size", (True, 1), "got (True, 1)"),
            ("size", (1080, 1920, 1), "got (1080, 1920, 1)"),
            ("edit_list", "maybe", "claimed for edit_list must be none or present, got 'maybe'"),
            ("edit_list", 1, "got 1"),
            ("video_codec", "", "claimed for video_codec must be a name such as h264, got ''"),
            ("video_codec", "c" * 41, "must be a name such as h264"),
            ("video_codec", 264, "got 264"),
        ],
    )
    def test_a_claim_of_the_wrong_form_is_refused_by_the_checker_too(
        self, key: str, claimed: object, words: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(words)):
            judge(key, claimed)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("key", "claimed"),
        [("size", (1, 1)), ("video_codec", "c" * 40), ("width", 1), ("fps", 10**9)],
    )
    def test_a_claim_at_the_edge_of_its_form_is_judged_not_refused(
        self, key: str, claimed: ClaimValue
    ) -> None:
        assert judge(key, claimed).key == key

    def test_an_unknown_key_is_refused_by_the_checker_too(self) -> None:
        with pytest.raises(ValueError, match="key must be one of width, height, size"):
            judge("bitrate", 1)
