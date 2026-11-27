"""The values a verification is made of, and the comparisons every rule of the gate shares."""

from __future__ import annotations

import json
import math
from itertools import combinations

import pytest
import verify_docs as vd
from dvrkit.deliver import Loudness
from dvrkit.probe import Rate
from dvrkit.spec_fields import Range
from dvrkit.verify_model import (
    MESSAGE_LIMIT,
    TEXT_LIMIT,
    CheckResult,
    ClaimResult,
    ClaimStatus,
    DecodeResult,
    Finding,
    Level,
    OpenGop,
    has_loudness,
    json_safe,
    show,
    worst,
)
from dvrkit.verify_ruling import (
    NO_SLACK,
    Rule,
    Slack,
    bytes_text,
    frame_rate_of,
    range_text,
    widened,
)

PASS = Finding(Level.PASS, "a", "rule a holds")
WARN = Finding(Level.WARN, "b", "rule b is doubtful")
FAIL = Finding(Level.FAIL, "c", "rule c is broken")
SKIP = Finding(Level.SKIP, "d", "not stated for x")
RANKED = [Level.SKIP, Level.PASS, Level.WARN, Level.FAIL]
RULE = Rule("thing", "the thing", "fps_range", " u")
PLAIN = Rule("thing", "the thing")


class TestShow:
    @pytest.mark.parametrize(
        ("value", "text"),
        [
            (None, "-"),
            (True, "true"),
            (False, "false"),
            (30.0, "30"),
            (29.97, "29.97"),
            (0.5625, "0.5625"),
            (-0.0, "0"),
            (12, "12"),
            (math.inf, "inf"),
            (-math.inf, "-inf"),
            ((1, 2.5, None), "1, 2.5, -"),
            ("text", "text"),
        ],
    )
    def test_a_value_reads_the_way_a_person_writes_it(self, value: object, text: str) -> None:
        assert show(value) == text

    def test_long_text_is_cut_to_the_limit(self) -> None:
        assert len(show("x" * 500)) == TEXT_LIMIT


class TestJsonSafe:
    def test_non_finite_numbers_become_text_and_tuples_become_lists(self) -> None:
        assert json_safe((1, -math.inf, (math.nan, math.inf))) == [1, "-inf", ["nan", "inf"]]

    def test_a_finding_with_infinity_is_valid_strict_json(self) -> None:
        finding = Finding(Level.FAIL, "silent", "no reading", measured=-math.inf, wanted=(1, 2))
        text = json.dumps(finding.as_dict(), allow_nan=False)
        assert json.loads(text)["measured"] == "-inf"


class TestLevels:
    def test_the_worst_level_wins_and_nothing_judged_is_skip(self) -> None:
        assert worst([Level.PASS, Level.FAIL, Level.WARN]) is Level.FAIL
        assert worst([Level.SKIP, Level.PASS, Level.WARN]) is Level.WARN
        assert worst([Level.SKIP, Level.PASS]) is Level.PASS
        assert worst([]) is Level.SKIP

    @pytest.mark.parametrize(("low", "high"), list(combinations(RANKED, 2)))
    def test_levels_rank_skip_pass_warn_fail(self, low: Level, high: Level) -> None:
        assert worst([low, high]) is high
        assert worst([high, low]) is high

    @pytest.mark.parametrize(
        ("integrated", "metered"),
        [(-14.0, True), (-69.9, True), (-70.0, False), (-math.inf, False), (math.nan, False)],
    )
    def test_the_meter_floor_is_no_loudness(self, integrated: float, metered: bool) -> None:
        assert has_loudness(Loudness(integrated=integrated, true_peak=-3.0)) is metered


class TestFinding:
    @pytest.mark.parametrize(
        ("args", "words"),
        [
            (("pass", "code", "message"), "level must be a Level"),
            ((Level.PASS, " ", "message"), "code must be a non-empty text"),
            ((Level.PASS, "code", ""), "message must be a non-empty text"),
        ],
    )
    def test_a_finding_needs_a_level_a_code_and_a_message(
        self, args: tuple[object, str, str], words: str
    ) -> None:
        with pytest.raises(ValueError, match=words):
            Finding(*args)  # type: ignore[arg-type]

    def test_a_long_message_is_cut(self) -> None:
        assert len(Finding(Level.WARN, "c", "word " * 500).message) == MESSAGE_LIMIT

    def test_it_is_a_plain_dict_for_json(self) -> None:
        finding = Finding(Level.FAIL, "fps", "24 fps", 24.0, "30 to 60", ["S3", "S7"])  # type: ignore[arg-type]
        assert finding.as_dict() == {
            "level": "fail",
            "code": "fps",
            "message": "24 fps",
            "measured": 24.0,
            "wanted": "30 to 60",
            "sources": ["S3", "S7"],
        }


class TestCheckResult:
    def test_the_id_must_be_one_of_the_gate(self) -> None:
        with pytest.raises(ValueError, match="id must be one of container, video, gop"):
            CheckResult("nope", (PASS,))

    @pytest.mark.parametrize("findings", [(), ("text",), (PASS, "text")])
    def test_it_needs_findings(self, findings: tuple[object, ...]) -> None:
        with pytest.raises(ValueError, match="needs at least one Finding"):
            CheckResult("video", findings)  # type: ignore[arg-type]

    def test_its_level_is_the_worst_of_its_findings(self) -> None:
        assert CheckResult("video", (PASS, WARN)).level is Level.WARN
        assert CheckResult("video", (SKIP,)).level is Level.SKIP

    @pytest.mark.parametrize(
        ("findings", "summary"),
        [
            ((PASS, FAIL, PASS), "rule c is broken; 2 other rule(s) hold"),
            ((FAIL, WARN), "rule c is broken; rule b is doubtful"),
            ((PASS, WARN), "rule b is doubtful; 1 other rule(s) hold"),
            ((PASS, PASS), "rule a holds; rule a holds"),
            ((SKIP,), "not stated for x"),
        ],
    )
    def test_the_summary_names_what_decided_the_level(
        self, findings: tuple[Finding, ...], summary: str
    ) -> None:
        assert CheckResult("video", findings).summary == summary

    def test_it_lists_the_fields_nobody_stated(self) -> None:
        result = CheckResult("video", (PASS,), ["size", "pix_fmt"])  # type: ignore[arg-type]
        assert result.as_dict() == {
            "id": "video",
            "level": "pass",
            "not_stated": ["size", "pix_fmt"],
            "findings": [PASS.as_dict()],
        }


class TestClaimResult:
    def test_an_unverified_claim_carries_its_reason(self) -> None:
        with pytest.raises(ValueError, match="needs the reason"):
            ClaimResult("fps", 30, ClaimStatus.UNVERIFIED)

    @pytest.mark.parametrize(
        ("key", "status", "words"),
        [("", ClaimStatus.VERIFIED, "key must be"), ("fps", "verified", "status must be")],
    )
    def test_a_claim_needs_a_key_and_a_status(self, key: str, status: object, words: str) -> None:
        with pytest.raises(ValueError, match=words):
            ClaimResult(key, 30, status)  # type: ignore[arg-type]

    def test_the_detail_shows_what_was_measured_or_why_not(self) -> None:
        verified = ClaimResult("fps", 30, ClaimStatus.VERIFIED, 30.0)
        contradicted = ClaimResult("fps", 30, ClaimStatus.CONTRADICTED, 29.97, "NTSC rate")
        unverified = ClaimResult("lufs", -14, ClaimStatus.UNVERIFIED, reason="no audio stream")
        assert (verified.detail, contradicted.detail, unverified.detail) == (
            "measured 30",
            "measured 29.97 (NTSC rate)",
            "no audio stream",
        )

    def test_it_is_a_plain_dict_for_json(self) -> None:
        result = ClaimResult("lufs", -14.0, ClaimStatus.CONTRADICTED, -math.inf, "silent")
        assert result.as_dict() == {
            "key": "lufs",
            "claimed": -14.0,
            "status": "contradicted",
            "measured": "-inf",
            "reason": "silent",
        }


class TestMeasurementValues:
    def test_an_open_gop_is_true_false_or_unknown(self) -> None:
        assert [OpenGop(value, "x264").open for value in (True, False, None)] == [True, False, None]

    @pytest.mark.parametrize(("value", "evidence"), [("yes", "x264"), (1, "x264"), (True, " ")])
    def test_an_open_gop_refuses_a_loose_value(self, value: object, evidence: str) -> None:
        with pytest.raises(ValueError, match=r"open must be|evidence must be"):
            OpenGop(value, evidence)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("result", "clean"),
        [
            (DecodeResult(0), True),
            (DecodeResult(1), False),
            (DecodeResult(0, ("error",), 1), False),
        ],
    )
    def test_a_decode_is_clean_without_complaints_and_with_status_zero(
        self, result: DecodeResult, clean: bool
    ) -> None:
        assert result.clean is clean


class TestRangeText:
    @pytest.mark.parametrize(
        ("allowed", "text"),
        [
            (Range(30, 60), "30 to 60 u"),
            (Range(None, 180), "up to 180 u"),
            (Range(None, 30, high_open=True), "under 30 u"),
            (Range(30, None), "at least 30 u"),
            (Range(30, None, low_open=True), "over 30 u"),
            (Range(10, 30, high_open=True), "10 to under 30 u"),
            (Range(10, 30, low_open=True), "over 10 to 30 u"),
            (Range(30, 30), "exactly 30 u"),
            (Range(None, None), "any"),
        ],
    )
    def test_a_range_reads_as_words(self, allowed: Range, text: str) -> None:
        assert range_text(allowed, " u") == text

    def test_numbers_can_be_written_another_way(self) -> None:
        assert range_text(Range(None, 300_000_000), fmt=bytes_text) == "up to 300 MB"


class TestWidened:
    def test_closed_bounds_move_out_and_open_bounds_stay(self) -> None:
        assert widened(Range(30, 60), Slack(0.5)) == Range(29.5, 60.5)
        assert widened(Range(10, 30, high_open=True), Slack(0.5)) == Range(9.5, 30, False, True)
        assert widened(Range(None, 30), Slack(0.5)) == Range(None, 30.5)

    def test_a_relative_slack_is_a_fraction_of_each_bound(self) -> None:
        wide = widened(Range(30, 60), Slack(0.001, relative=True))
        assert (round(wide.low or 0, 6), round(wide.high or 0, 6)) == (29.97, 60.06)

    def test_no_slack_changes_nothing(self) -> None:
        assert widened(Range(30, 60), NO_SLACK) == Range(30, 60)


class TestSmallHelpers:
    @pytest.mark.parametrize(
        ("count", "text"),
        [
            (999, "999 B"),
            (1000, "1 KB"),
            (1500, "1.5 KB"),
            (1_000_000, "1 MB"),
            (2_000_000, "2 MB"),
            (300_004_000, "300.004 MB"),
            (1_000_000_000, "1 GB"),
            (1_500_000_000, "1.5 GB"),
        ],
    )
    def test_bytes_are_written_in_decimal_units(self, count: float, text: str) -> None:
        assert bytes_text(count) == text

    def test_the_frame_rate_is_the_average_or_else_the_base_rate(self) -> None:
        assert frame_rate_of(vd.video(avg_frame_rate=Rate(25, 1))) == 25.0
        assert frame_rate_of(vd.video(avg_frame_rate=None)) == 30.0
        assert frame_rate_of(vd.video(avg_frame_rate=None, r_frame_rate=None)) is None


class TestRuling:
    def test_a_finding_cites_the_pages_behind_its_field(self) -> None:
        rows = [
            vd.row("fps_range", {"min": 30, "max": 60}, source_id=name) for name in ("S3", "S9")
        ]
        ruling = vd.ruling("video", *rows)
        ruling.passed(RULE, "fine")
        ruling.passed(Rule("free", "free thing"), "no field behind it")
        assert [finding.sources for finding in ruling.findings] == [("S3", "S9"), ()]

    def test_a_measurement_that_cannot_be_made_becomes_a_failing_finding(self) -> None:
        ruling = vd.ruling("size", on=vd.measures(facts=vd.cannot("ffprobe said no")))
        assert ruling.facts() is None
        [finding] = ruling.findings
        assert (finding.level, finding.code, finding.message) == (
            Level.FAIL,
            "facts_unmeasurable",
            "ffprobe said no",
        )

    def test_a_file_without_a_picture_has_no_video_to_look_at(self) -> None:
        ruling = vd.ruling("video", on=vd.measures(facts=vd.facts(video=None)))
        assert ruling.picture() is None
        assert [(f.level, f.code) for f in ruling.findings] == [(Level.FAIL, "no_video")]

    def test_the_result_carries_the_findings_and_the_unstated_fields(self) -> None:
        ruling = vd.ruling()
        ruling.passed(RULE, "fine")
        result = ruling.result(["size"])
        assert (result.id, result.not_stated, len(result.findings)) == ("video", ("size",), 1)

    def test_an_unreported_value_is_a_warning_unless_told_otherwise(self) -> None:
        ruling = vd.ruling()
        ruling.unknown(RULE, "30")
        ruling.unknown(RULE, "30", Level.FAIL)
        assert [(f.level, f.code, f.message) for f in ruling.findings] == [
            (Level.WARN, "thing_unknown", "the thing is not reported, wanted 30"),
            (Level.FAIL, "thing_unknown", "the thing is not reported, wanted 30"),
        ]

    @pytest.mark.parametrize(
        ("measured", "level", "message"),
        [
            ("HIGH", Level.PASS, "the thing HIGH"),
            ("main", Level.FAIL, "the thing main, wanted high"),
            (None, Level.WARN, "the thing is not reported, wanted high"),
        ],
    )
    def test_text_is_compared_ignoring_case(
        self, measured: str | None, level: Level, message: str
    ) -> None:
        ruling = vd.ruling()
        ruling.text_rule(PLAIN, measured, "high")
        assert [(f.level, f.message) for f in ruling.findings] == [(level, message)]

    def test_text_that_is_missing_can_count_as_a_failure(self) -> None:
        ruling = vd.ruling()
        ruling.text_rule(PLAIN, None, "bt709", Level.FAIL)
        assert ruling.findings[0].level is Level.FAIL

    @pytest.mark.parametrize(
        ("measured", "level", "message"),
        [
            (48000, Level.PASS, "the thing 48000"),
            ("AAC", Level.PASS, "the thing AAC"),
            (44100, Level.FAIL, "the thing 44100, wanted 48000 or aac"),
            (None, Level.WARN, "the thing is not reported, wanted 48000 or aac"),
        ],
    )
    def test_a_value_must_be_one_of_the_stated_ones(
        self, measured: str | int | None, level: Level, message: str
    ) -> None:
        ruling = vd.ruling()
        ruling.one_of_rule(PLAIN, measured, [48000, "aac"])
        assert [(f.level, f.message) for f in ruling.findings] == [(level, message)]

    @pytest.mark.parametrize(
        ("measured", "level", "message"),
        [
            (30.0, Level.PASS, "the thing 30 u"),
            (29.99, Level.FAIL, "the thing 29.99 u, wanted 30 to 60 u"),
            (60.0, Level.PASS, "the thing 60 u"),
            (60.01, Level.FAIL, "the thing 60.01 u, wanted 30 to 60 u"),
            (None, Level.WARN, "the thing is not reported, wanted 30 to 60 u"),
            (math.nan, Level.WARN, "the thing is not reported, wanted 30 to 60 u"),
            (math.inf, Level.WARN, "the thing is not reported, wanted 30 to 60 u"),
        ],
    )
    def test_a_number_must_lie_in_the_range(
        self, measured: float | None, level: Level, message: str
    ) -> None:
        ruling = vd.ruling()
        ruling.range_rule(RULE, measured, Range(30, 60))
        assert [(f.level, f.message) for f in ruling.findings] == [(level, message)]

    def test_a_slack_forgives_the_edge_of_a_closed_bound_only(self) -> None:
        ruling = vd.ruling()
        ruling.range_rule(RULE, 29.97, Range(30, 60), Slack(0.001, relative=True))
        ruling.range_rule(RULE, 29.97, Range(30, 60, low_open=True), Slack(0.001, relative=True))
        assert [f.level for f in ruling.findings] == [Level.PASS, Level.FAIL]

    def test_a_rule_can_write_its_numbers_its_own_way(self) -> None:
        ruling = vd.ruling()
        ruling.range_rule(
            Rule("size", "file size", fmt=bytes_text), 3_500_000, Range(None, 3_000_000)
        )
        assert ruling.findings[0].message == "file size 3.5 MB, wanted up to 3 MB"
