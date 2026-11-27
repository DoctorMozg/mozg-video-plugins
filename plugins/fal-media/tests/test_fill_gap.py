"""A take kept shorter than its shot plans: the gap, and the footage offered to fill it."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import pytest
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    Call,
    clip_from,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shipped_schemas,
    status_for,
)
from falkit.estimate_core import usd
from falkit.fill_gap import (
    Fill,
    Gap,
    fills_cover_s,
    fills_for,
    gap_document,
    gap_of,
    gap_text,
    gaps_of,
    planned_use_s,
    voice_over,
)
from falkit.journal_rows import Head, Row
from falkit.metrics_file import Method, record_metrics
from falkit.plan_model import Plan, Step
from falkit.trim_window import TrimLimits, shipped_limits

SHA = "c" * 64
ESTIMATOR = shipped_estimator()
NO_MARGIN = replace(shipped_limits(), fill_handle_s=0.0)
I2V = "bytedance/seedance-2.5/image-to-video"


def step_of(**changes: object) -> Step:
    return plan_of(request(**changes)).steps[0]


@pytest.fixture
def take(tmp_path: Path) -> Path:
    file = tmp_path / "clip-t1.mp4"
    file.write_bytes(b"not a video; only its metrics are read")
    return file


def kept(file: Path, start: float, end: float, sha: str = SHA) -> None:
    window = {"window": {"from_s": start, "to_s": end}}
    record_metrics(file, sha, {"window": window}, [Method("window", "1")])


def user_says(start: float, end: float) -> Row:
    fields = {"by": "user", "verdict": "pass", "file_sha256": SHA}
    fields["usable"] = [{"from_s": start, "to_s": end}]  # type: ignore[assignment]
    return Row("verdict", 10.0, Head("c1", CLIP), fields)


class TestThePlannedUse:
    def test_the_window_of_the_request_comes_first(self) -> None:
        step = step_of(expect={"duration_s": 5, "window": {"in_s": 1, "out_s": 3.5}})

        assert planned_use_s(step) == 2.5

    def test_then_the_length_the_file_is_to_have(self) -> None:
        assert planned_use_s(step_of(expect={"duration_s": 6})) == 6

    def test_then_the_duration_the_request_asks_for(self) -> None:
        assert planned_use_s(step_of()) == 4
        assert planned_use_s(step_of(input={"duration": 7})) == 7

    def test_a_request_that_names_no_length_plans_none(self) -> None:
        assert planned_use_s(step_of(input={"prompt": "a pier"})) is None
        assert planned_use_s(step_of(input={"duration": "auto"})) is None


class TestWhatTheKeptPartLeaves:
    def test_a_4_s_use_cut_to_2_2_s_leaves_1_8_s(self, take: Path) -> None:
        kept(take, 0.0, 2.2)

        gap = gap_of(step_of(), take, SHA, [])

        assert gap is not None
        assert (gap.kept_from_s, gap.kept_to_s, gap.planned_s) == (0.0, 2.2, 4.0)
        assert gap.missing_s == pytest.approx(1.8)

    def test_a_part_a_hair_short_leaves_no_gap(self, take: Path) -> None:
        kept(take, 0.0, 3.8)

        assert gap_of(step_of(), take, SHA, []) is None

    def test_a_part_just_past_the_tolerance_does(self, take: Path) -> None:
        kept(take, 0.0, 3.7)

        assert gap_of(step_of(), take, SHA, []) is not None

    def test_a_take_with_no_cut_leaves_none(self, take: Path) -> None:
        assert gap_of(step_of(), take, SHA, []) is None

    def test_the_stretch_the_user_chose_wins_over_the_measure(self, take: Path) -> None:
        kept(take, 0.0, 2.2)

        gap = gap_of(step_of(), take, SHA, [user_says(0.0, 4.0)])

        assert gap is None

    def test_a_request_that_makes_no_video_has_none(self, take: Path) -> None:
        kept(take, 0.0, 0.2)
        image = plan_of(plate(input={"prompt": "a pier", "duration": "4"})).steps[0]

        assert gap_of(image, take, SHA, []) is None

    def test_a_request_that_plans_no_length_has_none(self, take: Path) -> None:
        kept(take, 0.0, 1.0)

        assert gap_of(step_of(input={"prompt": "x"}), take, SHA, []) is None


GAP = Gap("clip", "clip-t1.mp4", 0.0, 2.2, 4.0)


def offered(
    gap: Gap = GAP, limits: TrimLimits | None = None, **changes: object
) -> tuple[Fill, ...]:
    return fills_for(gap, step_of(**changes), ESTIMATOR, shipped_schemas(), limits)


class TestWhatCouldFillIt:
    def test_the_order_is_a_continue_then_a_cutback_then_a_new_take(self) -> None:
        fills = offered()

        assert [each.kind for each in fills] == ["continue", "cutback", "take"]
        assert all(each.estimate is not None for each in fills)

    def test_a_continue_opens_on_the_last_kept_frame_and_covers_the_missing_seconds(self) -> None:
        fill = offered(limits=NO_MARGIN)[0]

        assert "opens on the last kept frame (2.20 s of the take)" in fill.how
        assert "covers the missing 1.80 s" in fill.how
        assert "falkit plan fill PLAN --after clip --seconds 1.80 --action TEXT" in fill.how

    def test_the_seconds_asked_are_whole_and_hold_a_trim_margin(self) -> None:
        with_margin = offered(limits=replace(NO_MARGIN, fill_handle_s=1.0))[0]

        assert with_margin.seconds == 4

    def test_a_longer_margin_asks_more_seconds(self) -> None:
        wide = Gap("clip", "clip-t1.mp4", 0.0, 2.2, 7.4)

        shorter = offered(wide, replace(NO_MARGIN, fill_handle_s=1.0))[0]
        longer = offered(wide, replace(NO_MARGIN, fill_handle_s=2.0))[0]

        assert (shorter.seconds, longer.seconds) == (7, 8)

    def test_a_continue_is_priced_as_the_request_the_plan_fill_would_write(self) -> None:
        fill = offered()[0]
        written = ESTIMATOR.estimate(I2V, {"image_url": "@frame:clip:2.2", "duration": "4"})

        assert fill.estimate == written

    def test_a_cutback_costs_what_a_continue_costs_and_names_how_to_ask_for_it(self) -> None:
        fills = offered()

        assert fills[1].estimate == fills[0].estimate
        assert "--cutback EARLIER_SHOT --at SECONDS" in fills[1].how

    def test_a_request_with_no_endpoint_that_opens_on_a_frame_is_offered_neither(self) -> None:
        odd = offered(endpoint="vendor/odd/text-to-video", input={"duration": "4"})

        assert [each.estimate for each in odd[:2]] == [None, None]
        assert "not offered" in odd[0].how

    def test_a_new_take_is_the_request_priced_again(self) -> None:
        take = offered()[2]

        assert take.estimate == ESTIMATOR.estimate(CLIP, {"duration": "4"})

    def test_a_hold_a_slow_down_or_a_push_in_is_offered_in_no_form(self) -> None:
        text = " ".join(each.how for each in offered()).lower()

        assert not any(word in text for word in ("hold the", "slow", "zoom", "push-in"))


class TestAGapAgainstTheVoice:
    def test_a_voice_line_longer_than_the_plan_sets_the_need(self, take: Path) -> None:
        kept(take, 0.0, 4.0)

        gap = gap_of(step_of(), take, SHA, [], voice_s=5.1)

        assert gap is not None
        assert (gap.needed_s, round(gap.missing_s, 2)) == (5.1, 1.1)

    def test_a_voice_line_shorter_than_the_plan_changes_nothing(self, take: Path) -> None:
        kept(take, 0.0, 3.0)

        gap = gap_of(step_of(), take, SHA, [], voice_s=2.0)

        assert gap is not None
        assert (gap.needed_s, gap.missing_s) == (4.0, 1.0)

    def test_the_text_names_the_voice_as_the_reason(self) -> None:
        gap = Gap("clip", "clip-t1.mp4", 0.0, 0.75, 4.0, voice_s=4.1)

        text = gap_text(gap, offered(gap))

        assert "the voice line over it runs 4.10 s" in text
        assert "3.35 s are missing" in text

    def test_the_command_line_form_is_a_shot_and_its_seconds(self) -> None:
        assert voice_over("s03=4.1") == ("s03", 4.1)

    @pytest.mark.parametrize("text", ["s03", "=4", "s03=", "s03=x", "s03=0", "s03=-1"])
    def test_a_form_that_is_not_that_is_refused(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="SHOT=SECONDS"):
            voice_over(text)


class TestTheGapsOfAPlan:
    def test_a_request_whose_standing_take_is_cut_short_has_one(self, take: Path) -> None:
        kept(take, 0.0, 2.2)
        call = Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)

        found = gaps_of(status_for(plan_of(request()), call), [])

        assert [(each.step_id, round(each.missing_s, 2)) for each in found] == [("clip", 1.8)]

    def test_a_request_without_a_verified_take_has_none(self, take: Path) -> None:
        kept(take, 0.0, 2.2)
        call = Call("t1", CLIP, CLIP_A1, "fetched", file_path=str(take), file_sha256=SHA)

        assert gaps_of(status_for(plan_of(request()), call), []) == []

    def test_a_plan_with_nothing_run_has_none(self) -> None:
        assert gaps_of(status_for(plan_of(plate(), clip_from("plate"))), []) == []


REDRAW_SHA = "f" * 64


class TestARootDrawnAgain:
    @pytest.fixture
    def calls(self, take: Path, tmp_path: Path) -> tuple[Call, Call]:
        """The root cut to 2.2 s, and its redraw, whole and fetched."""
        kept(take, 0.0, 2.2)
        again = tmp_path / "clip-redraw1-t1.mp4"
        again.write_bytes(b"a redraw; only its metrics are read")
        kept(again, 0.0, 4.0, REDRAW_SHA)
        payload = {"duration": "4", "end_user_id": "clip-redraw1-a1"}
        return (
            Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA),
            Call("t2", CLIP, payload, file_path=str(again), file_sha256=REDRAW_SHA),
        )

    @staticmethod
    def plan_with_redraw() -> Plan:
        return plan_of(
            request(), request(id="clip-redraw1", input={"duration": "4"}, redraws="clip")
        )

    @staticmethod
    def said(call: str, sha: str, verdict: str) -> Row:
        fields = {"by": "agent", "verdict": verdict, "file_sha256": sha}
        return Row("verdict", 10.0, Head(call, CLIP), fields)

    def test_a_root_a_passed_redraw_took_the_place_of_has_no_gap(
        self, calls: tuple[Call, Call]
    ) -> None:
        rows = [self.said("t2", REDRAW_SHA, "pass")]

        found = gaps_of(status_for(self.plan_with_redraw(), *calls), rows)

        assert found == []

    def test_a_redraw_nobody_passed_leaves_the_roots_gap(self, calls: tuple[Call, Call]) -> None:
        found = gaps_of(status_for(self.plan_with_redraw(), *calls), [])

        assert [each.step_id for each in found] == ["clip"]

    def test_a_redraw_sent_back_leaves_the_roots_gap(self, calls: tuple[Call, Call]) -> None:
        rows = [self.said("t2", REDRAW_SHA, "redo")]

        found = gaps_of(status_for(self.plan_with_redraw(), *calls), rows)

        assert [each.step_id for each in found] == ["clip"]


FILL_SHA = "e" * 64
FILL = {"after": "clip", "kind": "continue", "seconds": 2}


@pytest.fixture
def fill_take(tmp_path: Path) -> Path:
    file = tmp_path / "clip-fill1-t1.mp4"
    file.write_bytes(b"a fill; only its metrics are read")
    return file


def fill_plan() -> Plan:
    return plan_of(request(), request(id="clip-fill1", input={"duration": "4"}, fills=FILL))


def calls_of(take: Path, fill: Path, state: str = "verified") -> tuple[Call, Call]:
    own = Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)
    payload = {"duration": "4", "end_user_id": "clip-fill1-a1"}
    return own, Call("t2", CLIP, payload, state, file_path=str(fill), file_sha256=FILL_SHA)


class TestAGapThatHasFills:
    def test_a_verified_fill_that_covers_the_missing_seconds_closes_it(
        self, take: Path, fill_take: Path
    ) -> None:
        kept(take, 0.0, 2.2)

        assert gaps_of(status_for(fill_plan(), *calls_of(take, fill_take)), []) == []

    def test_a_fill_the_cut_kept_less_of_covers_only_that(
        self, take: Path, fill_take: Path
    ) -> None:
        kept(take, 0.0, 2.2)
        kept(fill_take, 0.0, 1.0, FILL_SHA)

        [gap] = gaps_of(status_for(fill_plan(), *calls_of(take, fill_take)), [])

        assert (gap.step_id, gap.filled_s, round(gap.missing_s, 2)) == ("clip", 1.0, 0.8)

    def test_a_fill_that_is_not_verified_yet_covers_nothing(
        self, take: Path, fill_take: Path
    ) -> None:
        kept(take, 0.0, 2.2)

        [gap] = gaps_of(status_for(fill_plan(), *calls_of(take, fill_take, "fetched")), [])

        assert (gap.filled_s, round(gap.missing_s, 2)) == (0.0, 1.8)

    def test_a_fill_that_follows_another_request_closes_nothing_here(
        self, take: Path, fill_take: Path
    ) -> None:
        kept(take, 0.0, 2.2)
        other = request(id="other", input={"duration": "4"})
        fill = request(id="clip-fill1", input={"duration": "4"}, fills=FILL | {"after": "other"})
        calls = calls_of(take, fill_take)

        [gap] = gaps_of(status_for(plan_of(request(), other, fill), *calls), [])

        assert (gap.step_id, gap.filled_s) == ("clip", 0.0)

    def test_a_fill_kept_longer_than_it_was_made_for_covers_what_it_was_made_for(
        self, take: Path, fill_take: Path
    ) -> None:
        kept(take, 0.0, 1.0)
        kept(fill_take, 0.0, 3.0, FILL_SHA)

        [gap] = gaps_of(status_for(fill_plan(), *calls_of(take, fill_take)), [])

        assert (gap.filled_s, round(gap.missing_s, 2)) == (2.0, 1.0)

    def test_a_fill_has_no_gap_of_its_own(self, take: Path, fill_take: Path) -> None:
        kept(take, 0.0, 4.0)
        kept(fill_take, 0.0, 0.5, FILL_SHA)

        assert gaps_of(status_for(fill_plan(), *calls_of(take, fill_take)), []) == []

    def test_the_seconds_the_fills_cover_are_told_for_one_request(
        self, take: Path, fill_take: Path
    ) -> None:
        status = status_for(fill_plan(), *calls_of(take, fill_take))

        assert fills_cover_s(status, fill_plan().steps[0], []) == 2

    def test_a_voice_line_over_the_shot_makes_a_gap_of_a_full_take(self, take: Path) -> None:
        kept(take, 0.0, 4.0)
        call = Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)
        status = status_for(plan_of(request(links={"shot_id": "s03"})), call)

        [gap] = gaps_of(status, [], voice={"s03": 5.0})

        assert (gap.voice_s, round(gap.missing_s, 2)) == (5.0, 1.0)


class TestTheTexts:
    def test_the_text_lists_the_gap_and_every_fill_with_its_price(self) -> None:
        fills = offered(limits=NO_MARGIN)

        text = gap_text(GAP, fills)

        assert "gap in clip: clip-t1.mp4 is kept from 0.00 to 2.20 s (2.20 s)" in text
        assert "the shot plans 4 s, so 1.80 s are missing" in text
        assert text.index("  continue:") < text.index("  cutback:") < text.index("  take:")
        assert f"expected {usd(fills[0].estimate.expected_usd)}" in text  # type: ignore[union-attr]
        assert "nothing runs until the user says yes" in text
        assert "A hold, a slow-down or a push-in of the last frame is not a fill." in text

    def test_a_fill_already_made_is_said(self) -> None:
        part = Gap("clip", "clip-t1.mp4", 0.0, 2.2, 4.0, filled_s=1.0)

        text = gap_text(part, offered(part))

        assert "1.00 s of it filled already" in text
        assert "0.80 s are missing" in text

    def test_a_fill_that_cannot_be_offered_says_why_and_has_no_price(self) -> None:
        text = gap_text(GAP, offered(endpoint="vendor/odd/text-to-video", input={}))

        assert "  continue: not offered:" in text

    def test_the_document_carries_the_prices_of_the_fills_that_have_one(self) -> None:
        document = gap_document(GAP, offered(endpoint="vendor/odd/text-to-video", input={}))

        assert (document["request"], document["missing_s"]) == ("clip", 1.8)
        fills = document["fills"]
        assert isinstance(fills, list)
        assert "expected_usd" not in fills[0]
