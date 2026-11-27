"""The pieces behind `falkit recast`: the form of a path, the plan document, the take finder."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import FakeRunner
from fal_plan_docs import plan_of, request
from falkit.ledger_cli_write import Refusal
from falkit.models import Models
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus
from falkit.recast_plan import (
    RecastRequest,
    file_form,
    landing_of,
    recast_document,
    recast_input,
)
from falkit.recast_take import SourceTake, TakeFinder

FILM = Path("/films/harbour")
FOLDER = FILM / "drama/export/r1"
TAKE = FILM / "media/takes/s09/s09-t1.mp4"
PHOTO = Path("/photos/face.jpg")


def a_plan(out: str | None = "media/takes/s09") -> Plan:
    step = request(id="s09", links={"shot_id": "s09"}, **({} if out is None else {"out": out}))
    return replace(plan_of(step, film_folder="../../.."), folder=FOLDER)


def a_request(plan: Plan, **changes: object) -> RecastRequest:
    take = SourceTake(plan.steps[0], 1, TAKE, 10.0)
    return RecastRequest(take, PHOTO, **({"resolution": "1080P"} | changes))  # type: ignore[arg-type]


class TestTheFormOfAPath:
    @pytest.mark.parametrize(
        ("path", "form"),
        [
            (TAKE, "@file:../../../media/takes/s09/s09-t1.mp4"),
            (FOLDER / "a.jpg", "@file:a.jpg"),
            (PHOTO, "@file:../../../../../photos/face.jpg"),
        ],
    )
    def test_a_file_is_named_from_the_folder_of_the_plan_that_holds_the_form(
        self, path: Path, form: str
    ) -> None:
        assert file_form(path, FOLDER) == form


class TestTheInput:
    def test_it_holds_the_take_the_photo_and_the_resolution_only(self) -> None:
        fields = recast_input(a_request(a_plan()), FOLDER)

        assert list(fields) == ["video_url", "reference_image_urls", "resolution"]

    def test_a_prompt_comes_last(self) -> None:
        fields = recast_input(a_request(a_plan(), prompt="keep the coat"), FOLDER)

        assert list(fields)[-1] == "prompt"
        assert fields["prompt"] == "keep the coat"


class TestTheDocument:
    def test_the_film_folder_is_counted_from_the_folder_of_the_new_plan(self) -> None:
        elsewhere = FILM / "drama/export/r2/deeper"

        document = recast_document(a_plan(), a_request(a_plan()), elsewhere)

        assert document["film_folder"] == "../../../.."

    @pytest.mark.parametrize("folder", [Path("export"), "export", None])
    def test_a_folder_that_is_not_absolute_is_refused(self, folder: object) -> None:
        with pytest.raises(ValueError, match="folder must be an absolute Path"):
            recast_document(a_plan(), a_request(a_plan()), folder)  # type: ignore[arg-type]

    def test_a_plan_that_is_not_a_plan_is_refused(self) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            recast_document({}, a_request(a_plan()), FOLDER)  # type: ignore[arg-type]

    def test_a_request_that_is_not_a_request_is_refused(self) -> None:
        with pytest.raises(ValueError, match="request must be a RecastRequest"):
            recast_document(a_plan(), object(), FOLDER)  # type: ignore[arg-type]

    def test_a_plan_that_does_not_place_the_take_is_refused(self) -> None:
        plan = a_plan(out=None)

        with pytest.raises(Refusal, match="does not say where the take lies"):
            recast_document(plan, a_request(plan), FOLDER)

    def test_the_landing_is_the_folder_of_the_take(self) -> None:
        plan = a_plan()

        assert landing_of(plan, plan.steps[0]) == FILM / "media/takes/s09"

    def test_a_take_with_no_place_has_no_landing(self) -> None:
        plan = a_plan(out=None)

        with pytest.raises(Refusal, match="no out"):
            landing_of(plan, plan.steps[0])


class TestTheFinderTakesOnlyWhatItCanUse:
    @staticmethod
    def finder() -> TakeFinder:
        return TakeFinder(Models.load(), FakeRunner())

    def test_a_status_that_is_not_a_status_is_refused(self) -> None:
        with pytest.raises(ValueError, match="status must be a PlanStatus"):
            self.finder().find({}, "s09")  # type: ignore[arg-type]

    @pytest.mark.parametrize("request_id", ["", "  "])
    def test_a_blank_request_is_refused(self, request_id: str) -> None:
        status = PlanStatus(a_plan(), (), ())

        with pytest.raises(ValueError, match="request must be a non-empty text"):
            self.finder().find(status, request_id)

    @pytest.mark.parametrize("attempt", [0, -2, True, 1.5])
    def test_an_attempt_below_one_is_refused(self, attempt: object) -> None:
        status = PlanStatus(a_plan(), (), ())

        with pytest.raises(ValueError, match="attempt must be a whole number"):
            self.finder().find(status, "s09", attempt)  # type: ignore[arg-type]
