"""`falkit judge offer`: an insert and an extension of a flagged take, each at a size and price."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fal_judge_docs import everything_passes
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import clip_showing, event, motion, scan_of
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_insert import EXTEND_ENDPOINT, INSERT_ENDPOINT, fitting
from falkit.judge_take_scan import TakeScan

MakeJudge = Callable[..., JudgeRig]
FROZEN = scan_of(72, event("freeze", 20, 50))
CALM = scan_of(72)


def judged(make_judge: MakeJudge, scan: TakeScan = FROZEN, **sent: object) -> JudgeRig:
    """A take laid, scanned and recorded: a freeze in the scan flags it."""
    take = clip_showing(motion=motion(action="she turns to the door"))
    take["input"] |= sent  # type: ignore[operator]
    rig = make_judge(take)
    rig.lay(Laid("shot", kind="video"))
    rig.keep_scan("shot", scan)
    done = rig.record("shot", rig.write_answer(everything_passes(rig.take_sheet("shot", scan))))
    assert done.status == EXIT_OK, done.err
    return rig


def offered(rig: JudgeRig, *extra: str) -> Outcome:
    return rig.run("offer", str(rig.plan_path), "--step", "shot", *extra)


def offers_of(rig: JudgeRig, *extra: str) -> dict[str, dict[str, object]]:
    done = offered(rig, "--json", *extra)
    assert done.status == EXIT_OK, done.err
    found: list[dict[str, object]] = json.loads(done.out)["offers"]
    return {str(each["repair"]): each for each in found}


class TestTheSizeThatFits:
    @pytest.mark.parametrize(
        ("sizes", "planned", "size"),
        [
            (("480p", "768p"), "480p", "480p"),
            (("480p", "768p"), "720p", "768p"),
            (("480p", "768p"), "768P", "768p"),
            (("480p", "768p"), "1080p", None),
            (("480P", "768P", "1080P", "2K"), "1080p", "1080P"),
            (("480P", "768P", "1080P", "2K"), "2K", "2K"),
            (("480P", "768P", "1080P", "2K"), "4K", None),
        ],
    )
    def test_is_the_smallest_as_tall_as_the_take_or_the_one_of_its_name(
        self, sizes: tuple[str, ...], planned: str, size: str | None
    ) -> None:
        assert fitting(sizes, planned) == size


class TestTheOffers:
    def test_a_take_planned_at_720p_is_offered_both_at_sizes_that_fit_with_prices(
        self, make_judge: MakeJudge
    ) -> None:
        offers = offers_of(judged(make_judge, resolution="720p"))

        insert, extend = offers["insert"], offers["extend"]
        assert (insert["endpoint"], insert["resolution"]) == (INSERT_ENDPOINT, "768p")
        assert insert["how"] == "which fits the take's 720p"
        # Five seconds of new scene, the endpoint's default, at $0.06 a second.
        assert (insert["expected_usd"], insert["worst_case_usd"]) == (0.3, 0.315)
        assert (extend["endpoint"], extend["resolution"]) == (EXTEND_ENDPOINT, "768P")
        # A continuation: the 1.625 s repeat of the take's end and 5 s new, at $0.08 a second.
        assert extend["expected_usd"] == pytest.approx(0.53)

    def test_the_text_names_each_size_and_price_and_leaves_the_decision_to_the_person(
        self, make_judge: MakeJudge
    ) -> None:
        out = offered(judged(make_judge, resolution="720p")).out

        assert "the person decides, and nothing is added to the plan" in out
        assert (
            f"insert at 768p ({INSERT_ENDPOINT}), which fits the take's 720p: a new scene in "
            "place of a stretch of the take; expected $0.30, worst case $0.315"
        ) in out
        assert f"extend at 768P ({EXTEND_ENDPOINT}), which fits the take's 720p" in out
        assert "the source around it is not billed" in out
        assert "(UNTESTED)" in out

    def test_a_take_with_no_size_named_is_sized_by_its_endpoints_default(
        self, make_judge: MakeJudge
    ) -> None:
        offers = offers_of(judged(make_judge))

        assert offers["insert"]["resolution"] == "768p"
        assert offers["insert"]["how"] == "which fits the take's 720p, its endpoint's default"

    def test_an_insert_smaller_than_the_take_is_not_offered_and_says_how_to_accept_one(
        self, make_judge: MakeJudge
    ) -> None:
        offers = offers_of(judged(make_judge, resolution="1080p"))

        assert offers["insert"]["offered"] is False
        assert offers["insert"]["why"] == (
            "not offered: it comes out at 480p or 768p, and none fits the take's 1080p; on the "
            "person's yes to a smaller insert, run again with --accept 768p"
        )
        assert offers["extend"]["resolution"] == "1080P"

    def test_the_size_the_person_accepts_is_offered_where_none_fits(
        self, make_judge: MakeJudge
    ) -> None:
        offers = offers_of(judged(make_judge, resolution="1080p"), "--accept", "480p")

        assert offers["insert"]["resolution"] == "480p"
        assert offers["insert"]["how"] == "which the person accepted for the take's 1080p"
        assert offers["insert"]["expected_usd"] == 0.25
        # The extension fits the take, so what the person accepted does not shrink it.
        assert offers["extend"]["resolution"] == "1080P"

    def test_nothing_is_written_into_the_plan(self, make_judge: MakeJudge) -> None:
        rig = judged(make_judge, resolution="720p")
        before = rig.plan_text()

        offered(rig)

        assert rig.plan_text() == before


class TestWhatIsRefused:
    def test_a_take_that_passed_is_offered_nothing(self, make_judge: MakeJudge) -> None:
        done = offered(judged(make_judge, CALM))

        assert done.status == EXIT_REFUSED
        assert "shot-t1.mp4 has a record deciding pass" in done.err

    def test_a_take_with_no_record_is_offered_nothing(self, make_judge: MakeJudge) -> None:
        rig = make_judge(clip_showing(motion=motion(action="she turns to the door")))
        rig.lay(Laid("shot", kind="video"))

        done = offered(rig)

        assert done.status == EXIT_REFUSED
        assert "shot-t1.mp4 has no record" in done.err

    def test_the_flag_line_of_a_take_names_the_offer(self, make_judge: MakeJudge) -> None:
        take = clip_showing(motion=motion(action="she turns to the door"))
        rig = make_judge(take)
        rig.lay(Laid("shot", kind="video"))
        rig.keep_scan("shot", FROZEN)

        done = rig.record(
            "shot", rig.write_answer(everything_passes(rig.take_sheet("shot", FROZEN)))
        )

        assert "prices an insert or an extension to put to them" in done.out
        assert "falkit judge offer " in done.out
