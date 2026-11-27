"""The gate as a whole, and its audio, decode, loudness and size rules."""

from __future__ import annotations

import math

import pytest
import verify_docs as vd
from dvrkit.deliver import Loudness
from dvrkit.platform_specs import GATE_IDS, PlatformSpecs
from dvrkit.probe import Rate
from dvrkit.spec_fields import FIELDS
from dvrkit.verify_checks import QualityGate
from dvrkit.verify_model import DecodeResult, Level
from platform_docs import SAMPLE_BY_KIND
from verify_docs import COLOUR_ROWS, FPS_ROW, LOUDNESS_ROWS, Rows, judged, only, row, verdicts

FPS = FPS_ROW
COLOUR = COLOUR_ROWS
LOUD = LOUDNESS_ROWS


class TestWhatTheGateRuns:
    def test_all_eight_checks_run_in_the_order_of_the_gate(self) -> None:
        results = vd.gate_for(FPS).run()
        assert [result.id for result in results] == list(GATE_IDS)

    def test_a_check_no_row_speaks_of_is_skipped_and_says_so(self) -> None:
        result = judged("container", FPS)
        assert verdicts(result) == {"not_stated": "skip"}
        assert result.findings[0].message == "not stated for instagram_reels"
        assert result.not_stated == tuple(vd.GATE_FIELDS["container"])

    def test_a_running_check_lists_the_fields_nobody_stated(self) -> None:
        stated = {"fps_range"}
        extras = ["chroma_subsampling", "width_min", "width_max"]
        absent = [name for name in [*vd.GATE_FIELDS["video"], *extras] if name not in stated]
        assert judged("video", FPS).not_stated == tuple(absent)

    def test_rules_that_ask_nothing_of_the_file_leave_a_skip(self) -> None:
        result = judged("container", row("moov_first", False), row("edit_lists_allowed", True))
        assert verdicts(result) == {"nothing_to_check": "skip"}
        assert "ask nothing of this file" in result.findings[0].message

    def test_decode_names_no_field_so_it_always_runs(self) -> None:
        result = judged("decode")
        assert (verdicts(result), result.not_stated) == ({"decode": "pass"}, ())

    def test_an_unknown_check_is_refused(self) -> None:
        with pytest.raises(ValueError, match="gate_id must be one of container, video, gop"):
            vd.gate_for(FPS).check("audio-ish")

    def test_a_gate_needs_a_platform_a_preset_and_all_eight_rules(self) -> None:
        preset, rules, healthy = vd.preset_of(FPS), vd.gate_rules(), vd.measures()
        with pytest.raises(ValueError, match="platform must be a non-empty text"):
            QualityGate(" ", preset, rules, healthy)
        with pytest.raises(ValueError, match="preset must be a PlatformPreset"):
            QualityGate("x", "preset", rules, healthy)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="the gate rules lack loudness, size"):
            QualityGate("x", preset, rules[:6], healthy)

    @pytest.mark.parametrize(
        ("check_id", "rows"),
        [
            ("video", [FPS]),
            ("audio", [row("audio_codecs", ["aac"])]),
            ("loudness", LOUD),
            ("size", [row("file_size_max", 3_000_000)]),
        ],
    )
    def test_facts_that_cannot_be_read_fail_the_check_with_their_reason(
        self, check_id: str, rows: Rows
    ) -> None:
        broken = vd.measures(facts=vd.cannot("ffprobe could not read 'a.mp4'"))
        result = judged(check_id, *rows, on=broken)
        assert verdicts(result) == {"facts_unmeasurable": "fail"}
        assert result.findings[0].message == "ffprobe could not read 'a.mp4'"


AUDIO = [
    pytest.param([row("audio_codecs", ["aac", "opus"])], {}, {"audio_codec": "pass"}, id="codec"),
    pytest.param(
        [row("audio_codecs", ["aac"])], {"codec": "mp3"}, {"audio_codec": "fail"}, id="codec-other"
    ),
    pytest.param([row("audio_profile", "lc")], {}, {"audio_profile": "pass"}, id="profile"),
    pytest.param(
        [row("audio_profile", "lc")], {"profile": "HE-AAC"}, {"audio_profile": "fail"}, id="he-aac"
    ),
    pytest.param(
        [row("audio_sample_rates", [48000, 96000])], {}, {"audio_rate": "pass"}, id="rate"
    ),
    pytest.param(
        [row("audio_sample_rates", [48000, 96000])],
        {"sample_rate": 44100},
        {"audio_rate": "fail"},
        id="rate-other",
    ),
    pytest.param([row("audio_channels", [2])], {}, {"audio_channels": "pass"}, id="stereo"),
    pytest.param(
        [row("audio_channels", [2])], {"channels": 1}, {"audio_channels": "fail"}, id="mono"
    ),
    pytest.param(
        [row("audio_bitrate_min", 128000)], {}, {"audio_bitrate": "pass"}, id="bitrate-floor"
    ),
    pytest.param(
        [row("audio_bitrate_min", 128000)],
        {"bit_rate": 127_500},
        {"audio_bitrate": "pass"},
        id="aac-lands-a-little-under",
    ),
    pytest.param(
        [row("audio_bitrate_min", 128000)],
        {"bit_rate": 125_000},
        {"audio_bitrate": "fail"},
        id="bitrate-under",
    ),
    pytest.param(
        [row("audio_bitrate_min", 128000)],
        {"bit_rate": None},
        {"audio_bitrate_unknown": "warn"},
        id="no-bitrate",
    ),
    pytest.param(
        [row("audio_codecs", ["aac"])],
        {"codec": None},
        {"audio_codec_unknown": "warn"},
        id="no-codec",
    ),
]


class TestAudio:
    @pytest.mark.parametrize(("rows", "changes", "expected"), AUDIO)
    def test_each_rule_decides(
        self, rows: Rows, changes: dict[str, object], expected: dict[str, str]
    ) -> None:
        on = vd.measures(facts=vd.facts(audio=vd.audio(**changes)))
        assert verdicts(judged("audio", *rows, on=on)) == {**expected, "av_sync": "pass"}

    def test_a_file_without_sound_fails(self) -> None:
        on = vd.measures(facts=vd.facts(audio=None))
        assert verdicts(judged("audio", row("audio_codecs", ["aac"]), on=on)) == {
            "no_audio": "fail"
        }

    @pytest.mark.parametrize(
        ("audio_s", "expected"),
        [(3.02, "pass"), (3.2, "fail"), (2.8, "fail"), (None, "warn")],
    )
    def test_sound_and_picture_end_within_a_frame_of_each_other(
        self, audio_s: float | None, expected: str
    ) -> None:
        on = vd.measures(facts=vd.facts(audio=vd.audio(duration_s=audio_s)))
        result = judged("audio", row("audio_codecs", ["aac"]), on=on)
        assert only(result, "av_sync" if audio_s else "av_sync_unknown").level.value == expected

    def test_a_file_with_sound_only_has_no_picture_to_keep_in_step_with(self) -> None:
        on = vd.measures(facts=vd.facts(video=None))
        result = judged("audio", row("audio_codecs", ["aac"]), on=on)
        assert verdicts(result) == {"audio_codec": "pass"}

    def test_a_gap_of_exactly_one_frame_is_still_in_step(self) -> None:
        rate = Rate(25, 1)
        picture = {"duration_s": 3.04, "r_frame_rate": rate, "avg_frame_rate": rate}
        result = judged(
            "audio", row("audio_codecs", ["aac"]), on=vd.measures(facts=vd.facts_with(picture))
        )
        assert only(result, "av_sync").level is Level.PASS

    def test_the_messages_say_what_is_wrong(self) -> None:
        rows = [row("audio_sample_rates", [48000, 96000]), row("audio_bitrate_min", 128000)]
        audio = vd.audio(sample_rate=44100, bit_rate=96_000, duration_s=3.2)
        result = judged("audio", *rows, on=vd.measures(facts=vd.facts(audio=audio)))
        assert only(result, "audio_rate").message == "sample rate 44100, wanted 48000 or 96000"
        assert only(result, "audio_bitrate").message == (
            "audio bit rate 96 kbps, wanted at least 128 kbps"
        )
        assert only(result, "av_sync").message == (
            "audio and video durations differ by 0.2 s, over one frame (0.033 s)"
        )


class TestDecode:
    def test_a_quiet_decode_passes(self) -> None:
        assert verdicts(judged("decode")) == {"decode": "pass"}

    def test_complaints_fail_and_the_first_ones_are_quoted(self) -> None:
        complaining = DecodeResult(0, ("moov atom not found", "second"), 5)
        result = judged("decode", on=vd.measures(decode=complaining))
        assert verdicts(result) == {"decode": "fail"}
        assert result.findings[0].message == (
            "ffmpeg printed 5 line(s), the first: moov atom not found; second"
        )

    def test_a_failing_exit_status_fails_even_without_a_message(self) -> None:
        result = judged("decode", on=vd.measures(decode=DecodeResult(69)))
        assert verdicts(result) == {"decode": "fail"}
        assert only(result, "decode").message == "ffmpeg exited with status 69"
        assert only(result, "decode").measured == 69

    def test_a_decode_that_could_not_run_fails_with_its_reason(self) -> None:
        result = judged("decode", on=vd.measures(decode=vd.cannot("ffmpeg timed out after 60 s")))
        assert verdicts(result) == {"decode_unmeasurable": "fail"}


def sound(integrated: float, peak: float = -3.0) -> vd.FakeMeasures:
    return vd.measures(loudness=Loudness(integrated=integrated, true_peak=peak))


class TestLoudness:
    @pytest.mark.parametrize(
        ("integrated", "expected"),
        [(-14.0, "pass"), (-15.0, "pass"), (-13.0, "pass"), (-15.1, "fail"), (-12.9, "fail")],
    )
    def test_the_reading_must_be_inside_the_window_around_the_target(
        self, integrated: float, expected: str
    ) -> None:
        assert verdicts(judged("loudness", *LOUD, on=sound(integrated))) == {
            "loudness": expected,
            "true_peak": "pass",
        }

    @pytest.mark.parametrize(("peak", "expected"), [(-1.0, "pass"), (-0.9, "fail")])
    def test_the_true_peak_must_stay_under_the_cap(self, peak: float, expected: str) -> None:
        result = judged("loudness", *LOUD, on=sound(-14.0, peak))
        assert only(result, "true_peak").level.value == expected

    def test_a_missing_tolerance_leaves_the_reading_unjudged(self) -> None:
        result = judged("loudness", LOUD[0], on=sound(-14.0))
        assert verdicts(result) == {"loudness_tolerance_unknown": "warn"}

    def test_a_peak_cap_without_a_target_judges_only_the_peak(self) -> None:
        result = judged("loudness", row("true_peak_max_dbtp", -1), on=sound(-20.0))
        assert verdicts(result) == {"true_peak": "pass"}

    def test_silence_has_no_loudness_and_that_fails(self) -> None:
        result = judged("loudness", *LOUD, on=sound(-70.0, -math.inf))
        assert verdicts(result) == {"loudness_silent": "fail", "true_peak_silent": "pass"}
        assert only(result, "loudness_silent").measured == -math.inf

    def test_a_clip_too_short_for_the_meter_has_no_loudness_either(self) -> None:
        result = judged("loudness", *LOUD, on=sound(-70.0, -3.0))
        assert verdicts(result) == {"loudness_silent": "fail", "true_peak": "pass"}
        assert "shorter than 0.4 s" in only(result, "loudness_silent").message

    def test_a_file_without_sound_has_nothing_to_measure(self) -> None:
        on = vd.measures(facts=vd.facts(audio=None))
        result = judged("loudness", *LOUD, on=on)
        assert verdicts(result) == {"no_audio": "fail"}
        assert result.findings[0].message == "no audio stream, so there is no loudness to measure"

    def test_the_messages_say_what_is_wrong(self) -> None:
        result = judged("loudness", *LOUD, on=sound(-16.5, -0.5))
        assert only(result, "loudness").message == (
            "integrated loudness -16.5 LUFS, wanted -15 to -13 LUFS"
        )
        assert only(result, "true_peak").message == "true peak -0.5 dBTP, wanted up to -1 dBTP"

    def test_a_meter_that_could_not_run_fails_with_its_reason(self) -> None:
        on = vd.measures(loudness=vd.cannot("ffmpeg could not meter 'a.mp4'"))
        assert verdicts(judged("loudness", *LOUD, on=on)) == {"loudness_unmeasurable": "fail"}


def asked(target: float, *rows: Rows, on: vd.FakeMeasures) -> QualityGate:
    preset = vd.preset_of(*(item for group in rows for item in group))
    return QualityGate(vd.PLATFORM, preset, vd.gate_rules(), on, loudness_target=target)


class TestAskedLoudnessTarget:
    @pytest.mark.parametrize(
        ("integrated", "expected"), [(-16.0, "pass"), (-17.0, "pass"), (-14.0, "fail")]
    )
    def test_the_target_given_replaces_the_preset_s_with_its_tolerance(
        self, integrated: float, expected: str
    ) -> None:
        result = asked(-16.0, LOUD, on=sound(integrated)).check("loudness")
        assert verdicts(result) == {"loudness": expected, "true_peak": "pass"}
        assert only(result, "loudness").wanted == "-17 to -15 LUFS"

    def test_only_the_tolerance_row_is_cited_for_it(self) -> None:
        tolerance = row("loudness_tolerance_lu", 1, source_id="S30")
        target = row("loudness_target_lufs", -14, source_id="S33")
        result = asked(-16.0, [target, tolerance], on=sound(-16.0)).check("loudness")
        assert only(result, "loudness").sources == ("S30",)

    def test_a_preset_silent_on_loudness_is_judged_within_one_lu(self) -> None:
        result = asked(-16.0, [], on=sound(-17.2)).check("loudness")
        assert verdicts(result) == {"loudness": "fail"}
        assert only(result, "loudness").message == (
            "integrated loudness -17.2 LUFS, wanted -17 to -15 LUFS"
        )
        assert only(result, "loudness").sources == ()
        assert result.not_stated == ("loudness_tolerance_lu", "true_peak_max_dbtp")

    def test_without_a_target_given_such_a_preset_skips_the_check(self) -> None:
        assert verdicts(judged("loudness", on=sound(-17.2))) == {"not_stated": "skip"}

    def test_silence_still_fails_against_the_target_given(self) -> None:
        result = asked(-16.0, [], on=sound(-70.0, -math.inf)).check("loudness")
        assert verdicts(result) == {"loudness_silent": "fail"}
        assert only(result, "loudness_silent").wanted == "-16 LUFS"

    def test_the_other_checks_do_not_change(self) -> None:
        plain = vd.gate_for(*LOUD, on=sound(-16.0)).run()
        given = asked(-16.0, LOUD, on=sound(-16.0)).run()
        assert [c for c in plain if c.id != "loudness"] == [c for c in given if c.id != "loudness"]

    @pytest.mark.parametrize("target", [math.nan, math.inf, True, "-16"])
    def test_a_target_that_is_no_finite_number_is_refused(self, target: object) -> None:
        with pytest.raises(ValueError, match="the loudness target must be a finite number"):
            asked(target, LOUD, on=sound(-16.0))  # type: ignore[arg-type]


SIZE = [
    pytest.param([row("file_size_max", 3_000_000)], {}, {"file_size_max": "pass"}, id="under-cap"),
    pytest.param(
        [row("file_size_max", 3_000_000)],
        {"size_bytes": 3_500_000},
        {"file_size_max": "fail"},
        id="over-cap",
    ),
    pytest.param(
        [row("file_size_max", 3_000_000)],
        {"size_bytes": 3_000_000},
        {"file_size_max": "pass"},
        id="at-cap",
    ),
    pytest.param([row("file_size_min", 1000)], {}, {"file_size_min": "pass"}, id="over-floor"),
    pytest.param(
        [row("file_size_min", 1000)],
        {"size_bytes": 500},
        {"file_size_min": "fail"},
        id="under-floor",
    ),
    pytest.param(
        [row("duration_s", {"min": 3, "max": 900})], {}, {"duration": "pass"}, id="duration"
    ),
    pytest.param(
        [row("duration_s", {"min": 3, "max": 900})],
        {"duration_s": 2.5},
        {"duration": "fail"},
        id="too-short",
    ),
    pytest.param(
        [row("duration_s", {"max": 180})],
        {"duration_s": 181.0},
        {"duration": "fail"},
        id="too-long",
    ),
    pytest.param(
        [row("duration_s", {"max": 180})],
        {"duration_s": None},
        {"duration_unknown": "warn"},
        id="no-duration",
    ),
]


class TestSize:
    @pytest.mark.parametrize(("rows", "changes", "expected"), SIZE)
    def test_each_rule_decides(
        self, rows: Rows, changes: dict[str, object], expected: dict[str, str]
    ) -> None:
        on = vd.measures(facts=vd.facts(**changes))
        assert verdicts(judged("size", *rows, on=on)) == expected

    def test_the_messages_say_what_is_wrong(self) -> None:
        rows = [row("file_size_max", 3_000_000), row("duration_s", {"min": 3, "max": 900})]
        on = vd.measures(facts=vd.facts(size_bytes=3_500_000, duration_s=2.5))
        result = judged("size", *rows, on=on)
        assert only(result, "file_size_max").message == "file size 3.5 MB, wanted up to 3 MB"
        assert only(result, "duration").message == "duration 2.5 s, wanted 3 to 900 s"


# Values that make the rule of a gate field bite on the healthy file, where the sample would not.
WIRING_VALUES: dict[str, object] = {
    "edit_lists_allowed": False,
    "extra_tracks_allowed": False,
    "pixel_aspect_ratio": "1:1",
    "frame_rate_mode": "constant",
}
# Fields that only qualify another field's rule; the row of that field is added with them.
WIRING_PARTNERS = {"loudness_tolerance_lu": "loudness_target_lufs"}
COMMITTED_GATE = [
    pytest.param(rule.id, name, id=f"{rule.id}.{name}")
    for rule in PlatformSpecs.load().qa_gate()
    for name in rule.fields
]


def wiring_rows(name: str) -> Rows:
    """The row of one gate field, with the row of the field it only qualifies."""
    partners = [WIRING_PARTNERS[name]] if name in WIRING_PARTNERS else []
    return [
        row(field, WIRING_VALUES.get(field, SAMPLE_BY_KIND[FIELDS[field].kind]))
        for field in [name, *partners]
    ]


class TestCommittedGate:
    @pytest.mark.parametrize(("gate_id", "name"), COMMITTED_GATE)
    def test_every_field_the_data_puts_in_the_gate_is_judged(self, gate_id: str, name: str) -> None:
        result = vd.gate_for(*wiring_rows(name), on=vd.measures()).check(gate_id)
        assert any(finding.sources for finding in result.findings), verdicts(result)

    def test_the_gate_the_tests_use_is_the_one_in_the_data(self) -> None:
        committed = {rule.id: list(rule.fields) for rule in PlatformSpecs.load().qa_gate()}
        assert committed == vd.GATE_FIELDS

    def test_the_levels_of_a_clean_file_are_all_pass_or_skip(self) -> None:
        results = vd.gate_for(FPS, *COLOUR, *LOUD).run()
        assert {result.level for result in results} <= {Level.PASS, Level.SKIP}
