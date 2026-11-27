"""The premise classes of a plan: which requests carry each, and which class no verified take has
tried yet, as `plan status` and `plan next` warn of it."""

from __future__ import annotations

import logging

import pytest
from fal_plan_docs import (
    CLIP,
    CLIP_A1,
    PIER,
    PLATE,
    Call,
    Json,
    plan_of,
    plate,
    request,
    status_for,
)
from falkit.plan_premise import PremiseClass, premise_classes, untried
from falkit.plan_render import premise_notice
from falkit.plan_status import PlanStatus

PLATE_MADE = Call("p1", PLATE, PIER)
CLIP_MADE = Call("c1", CLIP, CLIP_A1)


def carrying(*premise: str, **changes: object) -> Json:
    """The take `clip`, carrying these premise classes."""
    return request(id="clip", premise=list(premise), **changes)


def status_with(*requests: Json, calls: tuple[Call, ...] = ()) -> PlanStatus:
    return status_for(plan_of(*requests), *calls)


class TestTheClassesOfAPlan:
    def test_a_plan_whose_requests_carry_no_premise_has_no_class(self) -> None:
        assert premise_classes(status_with(plate(), request(id="clip"))) == ()

    def test_each_class_lists_its_requests_in_plan_order_in_the_order_it_is_first_named(
        self,
    ) -> None:
        status = status_with(
            plate(premise=["body_part_closeup"]),
            carrying("reflection", "body_part_closeup"),
            request(id="wide", premise=["reflection"]),
        )

        assert premise_classes(status) == (
            PremiseClass("body_part_closeup", ("plate", "clip"), ()),
            PremiseClass("reflection", ("clip", "wide"), ()),
        )

    def test_a_request_with_a_verified_take_counts_for_each_class_it_carries(self) -> None:
        status = status_with(
            plate(premise=["strike_break"]),
            carrying("strike_break", "one_becomes_many"),
            calls=(CLIP_MADE,),
        )

        assert premise_classes(status) == (
            PremiseClass("strike_break", ("plate", "clip"), ("clip",)),
            PremiseClass("one_becomes_many", ("clip",), ("clip",)),
        )

    @pytest.mark.parametrize("state", ["reserved", "pending", "completed", "fetched"])
    def test_a_take_short_of_verified_does_not_count(self, state: str) -> None:
        status = status_with(carrying("reflection"), calls=(Call("c1", CLIP, CLIP_A1, state),))

        assert premise_classes(status) == (PremiseClass("reflection", ("clip",), ()),)

    def test_what_is_no_status_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"^status must be a PlanStatus, got "):
            premise_classes(plan_of(plate()))  # type: ignore[arg-type]


class TestTheClassesNotTried:
    def test_only_the_classes_without_a_verified_take_are_left(self) -> None:
        status = status_with(
            plate(premise=["body_part_closeup"]), carrying("reflection"), calls=(PLATE_MADE,)
        )

        assert untried(status) == (PremiseClass("reflection", ("clip",), ()),)

    def test_they_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_premise"):
            untried(status_with(carrying("reflection", "strike_break")))

        assert "premise class(es) with no verified take: reflection, strike_break" in caplog.text


class TestTheWarning:
    def test_each_class_not_tried_gets_a_line_naming_its_requests(self) -> None:
        status = status_with(
            plate(premise=["body_part_closeup"]),
            carrying("reflection"),
            request(id="wide", premise=["reflection"]),
        )

        assert premise_notice(status) == (
            "falkit: warning: premise class body_part_closeup has no verified take yet (plate); "
            "generators fail it in known ways, so probe one of them before the rest\n"
            "falkit: warning: premise class reflection has no verified take yet (clip, wide); "
            "generators fail it in known ways, so probe one of them before the rest\n"
        )

    @pytest.mark.parametrize(
        ("requests", "calls"),
        [((plate(), request(id="clip")), ()), ((carrying("reflection"),), (CLIP_MADE,))],
        ids=["no premise", "every class tried"],
    )
    def test_there_is_none_when_no_class_is_left(
        self, requests: tuple[Json, ...], calls: tuple[Call, ...]
    ) -> None:
        assert premise_notice(status_with(*requests, calls=calls)) == ""
