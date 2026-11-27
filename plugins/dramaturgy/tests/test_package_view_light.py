"""SHT-093: a view that faces the outdoors says its own light when its place is lit indoors."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_view_light import view_light
from export_docs import adding
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

CABIN = {
    "locations[0].lighting": "warm cabin lamps over dark wood",
    "locations[0].light": [{"source": "cabin lamps", "side": "above"}],
}


def view(faces: str, **more: object) -> dict[str, object]:
    return {
        "id": "harbour-view",
        "kind": "location view",
        "subject_id": "harbour",
        "brief": "The place, empty.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": {"side": "a", "size": "wide", "angle": "eye", "faces": faces, **more},
    }


def with_view(faces: str, **more: object) -> dict[str, object]:
    return {**CABIN, **adding("assets", view(faces, **more))}


class TestAnOutdoorViewOfAnIndoorLitPlace:
    @pytest.mark.parametrize("faces", ["the apron outside the cabin", "the street", "the terrace"])
    def test_a_view_that_inherits_the_light_is_flagged_at_its_light(
        self, make_subject: MakeSubject, faces: str
    ) -> None:
        issue = one(view_light(make_subject(with_view(faces))))

        assert issue.path.endswith(".place_view.light")
        assert "harbour-view" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert "light" in (issue.suggested_fix or "")

    def test_a_view_that_says_its_light_passes(self, make_subject: MakeSubject) -> None:
        assert view_light(make_subject(with_view("the apron", light="flat daylight"))) == []

    def test_a_view_that_faces_the_inside_passes(self, make_subject: MakeSubject) -> None:
        assert view_light(make_subject(with_view("the bunk and the table"))) == []

    def test_a_place_lit_by_the_sun_passes(self, make_subject: MakeSubject) -> None:
        edits = {
            **adding("assets", view("the apron")),
            "locations[0].lighting": "low sun, thin mist",
        }

        assert view_light(make_subject(edits)) == []

    def test_a_lamp_on_the_street_is_no_indoor_light(self, make_subject: MakeSubject) -> None:
        edits = {
            **adding("assets", view("the street")),
            "locations[0].lighting": "dusk with street lamps along the quay",
        }

        assert view_light(make_subject(edits)) == []

    def test_a_package_with_no_view_is_skipped(self, make_subject: MakeSubject) -> None:
        assert "place_view" in skipped(lambda: view_light(make_subject(CABIN)))

    def test_each_view_is_told_apart(self, make_subject: MakeSubject) -> None:
        second = {**view("the street"), "id": "harbour-street"}
        edits = {**CABIN, **adding("assets", view("the apron"), second)}

        assert len(paths(view_light(make_subject(edits)))) == 2
