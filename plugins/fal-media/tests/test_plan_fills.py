"""The `fills` of a request: a generated shot that fills a gap after another request's picture."""

from __future__ import annotations

import pytest
from fal_plan_docs import Json, plan, plan_of, plate, request, shipped_checker
from falkit.plan_fills import fill_problems
from falkit.plan_loader import parse_plan

FILL: Json = {"after": "clip", "kind": "continue", "seconds": 2}


def filler(name: str = "clip-fill1", **fills: object) -> Json:
    return request(id=name, fills=FILL | fills)


def problems_of(*requests: Json) -> tuple[str, ...]:
    return fill_problems(plan_of(*requests))


class TestTheReader:
    def test_a_request_without_fills_has_none(self) -> None:
        assert parse_plan(plan(request())).plan.steps[0].fills is None  # type: ignore[union-attr]

    @pytest.mark.parametrize("kind", ["continue", "cutback"])
    def test_each_kind_of_the_contract_is_read(self, kind: str) -> None:
        step = parse_plan(plan(request(), filler(kind=kind))).plan.steps[1]  # type: ignore[union-attr]

        assert step.fills is not None
        assert (step.fills.after, step.fills.kind, step.fills.seconds) == ("clip", kind, 2)

    @pytest.mark.parametrize(
        ("fills", "message"),
        [
            (
                {"after": "clip", "kind": "hold", "seconds": 2},
                "requests[1]/fills/kind must be one of",
            ),
            ({"after": "clip", "kind": "continue", "seconds": 0}, "requests[1]/fills/seconds"),
            ({"after": "clip", "kind": "continue", "seconds": "2"}, "requests[1]/fills/seconds"),
            ({"after": "clip", "kind": "continue"}, "requests[1]/fills/seconds"),
            ({"kind": "continue", "seconds": 2}, "requests[1]/fills/after"),
            ({"after": "clip", "kind": "continue", "seconds": 2, "zoom": 1.08}, "zoom"),
            ("clip", "requests[1]/fills must be an object"),
        ],
    )
    def test_a_fault_of_the_shape_is_named_with_its_place(
        self, fills: object, message: str
    ) -> None:
        found = parse_plan(plan(request(), request(id="b", fills=fills)))

        assert any(message in each for each in found.problems), found.problems

    def test_a_fill_on_a_request_that_makes_no_video_is_refused(self) -> None:
        found = parse_plan(plan(request(), plate(fills=FILL)))

        assert any("only a video request fills a gap" in each for each in found.problems)


class TestTheFillsOfAPlan:
    def test_a_fill_after_an_earlier_video_request_is_sound(self) -> None:
        assert problems_of(request(), filler()) == ()

    def test_a_fill_after_no_request_names_it(self) -> None:
        assert problems_of(filler(after="ghost")) == (
            "clip-fill1: fills names ghost, but no request has that id",
        )

    def test_a_fill_after_itself_is_named(self) -> None:
        assert problems_of(filler(after="clip-fill1")) == ("clip-fill1: fills names itself",)

    def test_a_fill_after_an_image_is_named(self) -> None:
        found = problems_of(plate(), filler(after="plate"))

        assert found == (
            "clip-fill1: fills names plate, which makes image; only a take has a kept picture",
        )

    def test_a_fill_listed_before_its_request_is_named(self) -> None:
        found = problems_of(filler(), request())

        assert found == ("clip-fill1: fills names clip, which comes later in the plan",)

    def test_a_fill_of_a_fill_is_named(self) -> None:
        found = problems_of(request(), filler(), filler("clip-fill2", after="clip-fill1"))

        assert found == (
            "clip-fill2: fills names clip-fill1, which is a fill itself; "
            "fill after the shot's own request",
        )


class TestTheCheckOfAPlan:
    def test_a_broken_fill_stops_every_request(self) -> None:
        found = shipped_checker().review(plan_of(filler(after="ghost")))

        expected = ("clip-fill1: fills names ghost, but no request has that id",)
        assert found.plan_problems == expected
