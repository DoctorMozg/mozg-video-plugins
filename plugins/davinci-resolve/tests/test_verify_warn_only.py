"""The gate and rows that only warn: a failure that nothing else asks for is a warning."""

from __future__ import annotations

import logging
from typing import Any

import pytest
import verify_docs as vd
from dvrkit.probe import Rate
from dvrkit.verify_model import Level
from verify_docs import Rows, judged, only, row, verdicts

NOTE = "Contradicted by the same page, so a checker should warn only."
LOGGER = "dvrkit.verify_ruling"


def box(width: int, height: int, source_id: str, **changes: object) -> dict[str, Any]:
    return row("size_max", {"width": width, "height": height}, source_id=source_id, **changes)


def caps(*, source_id: str = "S22") -> dict[str, Any]:
    """A size limit that its own page contradicts, so it only warns."""
    return box(1280, 1024, source_id, confidence="l", note=NOTE, warn_only=True)


STRICT_BOX = box(1920, 1200, "S21")
UNDER_30 = row("fps_range", {"below": 30}, source_id="S23", note=NOTE, warn_only=True)
UP_TO_60 = row("fps_range", {"min": 10, "max": 60}, source_id="S24", confidence="l")


def sized(width: int, height: int) -> vd.FakeMeasures:
    return vd.measures(facts=vd.facts_with({"width": width, "height": height}))


def paced(rate: Rate) -> vd.FakeMeasures:
    return vd.measures(facts=vd.facts_with({"r_frame_rate": rate, "avg_frame_rate": rate}))


class TestASizeThatOnlyAWarnOnlyRowRefuses:
    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [
            pytest.param(1080, 1920, "warn", id="over-the-warn-only-box"),
            pytest.param(1200, 1920, "warn", id="on-the-edge-of-the-strict-box"),
            pytest.param(1201, 1920, "fail", id="over-both-boxes"),
            pytest.param(1280, 1024, "pass", id="inside-both"),
            pytest.param(1024, 1280, "pass", id="inside-both-turned"),
            pytest.param(720, 1280, "pass", id="portrait-720p"),
        ],
    )
    def test_the_file_is_judged_by_the_rows_that_can_fail_it(
        self, width: int, height: int, expected: str
    ) -> None:
        result = judged("video", caps(), STRICT_BOX, on=sized(width, height))

        assert verdicts(result) == {"size_max": expected}

    def test_the_warning_keeps_the_numbers_the_pages_and_says_whose_rows_ask_for_it(self) -> None:
        finding = only(judged("video", caps(), STRICT_BOX), "size_max")

        assert finding.level is Level.WARN
        assert finding.measured == "1080x1920"
        assert finding.wanted == "at most 1024x1280, either way round"
        assert finding.sources == ("S21", "S22")
        assert finding.message == (
            "size 1080x1920, wanted at most 1024x1280, either way round; "
            "only warn-only rows (S22) ask for it"
        )

    def test_a_field_with_nothing_but_a_warn_only_row_only_warns_too(self) -> None:
        assert verdicts(judged("video", caps())) == {"size_max": "warn"}

    def test_a_failure_that_stands_has_the_plain_message(self) -> None:
        finding = only(judged("video", caps(), STRICT_BOX, on=sized(1300, 1920)), "size_max")

        assert finding.level is Level.FAIL
        assert "warn-only" not in finding.message

    def test_every_warn_only_page_is_named_in_source_order(self) -> None:
        rows = [caps(source_id="S10"), caps(source_id="S9"), STRICT_BOX]

        message = only(judged("video", *rows), "size_max").message

        assert message.endswith("only warn-only rows (S9, S10) ask for it")

    def test_it_is_logged_with_the_rule_and_the_pages(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            judged("video", caps(), STRICT_BOX)

        assert "video: size_max fails only on warn-only rows (S22)" in caplog.text


class TestAFrameRateThatOnlyAWarnOnlyRowRefuses:
    @pytest.mark.parametrize(
        ("rate", "expected"),
        [
            pytest.param(Rate(30, 1), "warn", id="exactly-30"),
            pytest.param(Rate(3003, 100), "warn", id="a-hair-over-30"),
            pytest.param(Rate(60000, 1001), "warn", id="59.94"),
            pytest.param(Rate(30000, 1001), "pass", id="29.97"),
            pytest.param(Rate(5, 1), "fail", id="under-both-ranges"),
            pytest.param(Rate(61, 1), "fail", id="over-both-ranges"),
        ],
    )
    def test_a_rate_the_other_page_takes_is_a_warning(self, rate: Rate, expected: str) -> None:
        result = judged("video", UNDER_30, UP_TO_60, on=paced(rate))

        assert verdicts(result) == {"fps": expected}

    def test_the_message_keeps_the_strict_reading_and_both_pages(self) -> None:
        finding = only(judged("video", UNDER_30, UP_TO_60, on=paced(Rate(30, 1))), "fps")

        assert finding.sources == ("S23", "S24")
        assert finding.message == (
            "frame rate 30 fps, wanted 10 to under 30 fps; only warn-only rows (S23) ask for it"
        )


class TestWhatStaysAFailure:
    def test_another_rule_of_the_same_check_still_fails(self) -> None:
        result = judged("video", caps(), STRICT_BOX, row("pix_fmt", "yuv444p"))

        assert verdicts(result) == {"pix_fmt": "fail", "size_max": "warn"}
        assert result.level is Level.FAIL

    def test_a_measurement_that_cannot_be_made_is_not_softened_and_is_not_made_again(self) -> None:
        broken = vd.measures(facts=vd.cannot("ffprobe could not read 'a.mp4'"))

        result = judged("video", caps(), STRICT_BOX, on=broken)

        assert verdicts(result) == {"facts_unmeasurable": "fail"}
        assert broken.calls["facts"] == 1

    def test_a_warn_only_row_of_another_check_softens_nothing_here(self) -> None:
        result = judged("size", caps(), row("file_size_max", 1_000_000))

        assert verdicts(result) == {"file_size_max": "fail"}

    def test_the_check_without_fields_is_left_alone(self) -> None:
        on = vd.measures()

        assert verdicts(judged("decode", caps(), on=on)) == {"decode": "pass"}
        assert on.calls["decode"] == 1


class TestNothingIsMeasuredTwiceWithoutCause:
    @pytest.mark.parametrize(
        ("rows", "on"),
        [
            pytest.param([box(720, 1280, "S21")], vd.measures(), id="a-plain-failure"),
            pytest.param([caps(), STRICT_BOX], sized(1280, 1024), id="a-pass"),
            pytest.param([STRICT_BOX], vd.measures(), id="no-warn-only-row"),
        ],
    )
    def test_each_measurement_is_made_once(self, rows: Rows, on: vd.FakeMeasures) -> None:
        judged("video", *rows, on=on)

        assert dict(on.calls) == {"facts": 1}


class TestTheWholeGate:
    def test_a_softened_failure_makes_its_check_a_warning_and_no_check_a_failure(self) -> None:
        results = vd.gate_for(caps(), STRICT_BOX).run()

        levels = {result.id: result.level for result in results}
        assert levels["video"] is Level.WARN
        assert Level.FAIL not in levels.values()
