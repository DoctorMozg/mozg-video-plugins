"""CHR-035: a floor plan names its pieces and cameras once, and what it names exists."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_floor_plans import floor_plans
from export_docs import Json, adding
from issue_docs import one, paths, skipped
from package_docs import MakeSubject

PLAN = "locations[0].floor_plan"
PIER_WEST = {"id": "pier-west", "at": {"x_m": 11, "y_m": 8, "z_m": 1.6}, "lens_mm": 35}
VIEW: Json = {
    "id": "harbour-pier-view",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The pier from its west end.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {
        "side": "a",
        "size": "medium",
        "angle": "eye",
        "faces": "the pier",
        "plan_camera": "pier-west",
    },
}


class TestTheExample:
    def test_its_floor_plan_and_views_are_whole(self, make_subject: MakeSubject) -> None:
        assert floor_plans(make_subject(adding("assets", VIEW))) == []

    def test_a_package_with_no_plan_and_no_view_over_one_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"{PLAN}": None})

        assert skipped(lambda: floor_plans(subject)) == (
            "no location has a floor plan and no view names a plan camera"
        )


class TestTheIdsOfThePlan:
    def test_a_piece_id_used_twice_is_a_finding_at_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(floor_plans(make_subject({f"{PLAN}.pieces[1].id": "pier"})))

        assert (issue.path, issue.message) == (
            f"{PLAN}.pieces[1].id",
            f"The piece id 'pier' is already the id of {PLAN}.pieces[0].",
        )

    def test_a_camera_may_not_share_the_id_of_a_piece(self, make_subject: MakeSubject) -> None:
        issue = one(floor_plans(make_subject({f"{PLAN}.cameras[0].id": "pier"})))

        assert issue.path == f"{PLAN}.cameras[0].id"

    def test_a_camera_called_iso_would_overwrite_the_isometric_view(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(floor_plans(make_subject({f"{PLAN}.cameras[0].id": "iso"})))

        assert (issue.path, issue.fix_kind) == (f"{PLAN}.cameras[0].id", FixKind.CREATIVE)
        assert "isometric view" in issue.message


class TestWhatAPieceStandsFor:
    @pytest.mark.parametrize(
        ("piece", "named", "lacking"),
        [
            pytest.param(2, "anchor", "is no prop of the package", id="a prop"),
            pytest.param(3, "boat", "is no character of the package", id="a person"),
        ],
    )
    def test_a_piece_that_stands_for_nothing_the_package_has_is_a_finding(
        self, make_subject: MakeSubject, piece: int, named: str, lacking: str
    ) -> None:
        issue = one(floor_plans(make_subject({f"{PLAN}.pieces[{piece}].of": named})))

        assert issue.path == f"{PLAN}.pieces[{piece}].of"
        assert issue.message.endswith(f"'{named}', which {lacking}.")


class TestTheCameras:
    def test_a_camera_that_looks_at_its_own_point_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        still = {f"{PLAN}.cameras[0]": {**PIER_WEST, "looks_at": PIER_WEST["at"]}}

        issue = one(floor_plans(make_subject(still)))

        assert (issue.path, issue.message) == (
            f"{PLAN}.cameras[0].looks_at",
            "The camera 'pier-west' looks at the point it stands on, so it has no direction.",
        )

    def test_a_view_over_a_camera_the_plan_lacks_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        stray = {**VIEW, "place_view": {**VIEW["place_view"], "plan_camera": "pier-east"}}

        issue = one(floor_plans(make_subject(adding("assets", stray))))

        assert issue.path == "assets[2].place_view.plan_camera"
        assert "'pier-east', which is no camera of its location's floor plan" in issue.message

    def test_a_view_over_a_camera_of_a_place_with_no_plan_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**adding("assets", VIEW), PLAN: None})

        assert paths(floor_plans(subject)) == ["assets[2].place_view.plan_camera"]
