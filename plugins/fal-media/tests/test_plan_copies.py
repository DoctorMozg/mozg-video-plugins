"""The note on a request whose shows were copied from a request of another shot."""

from __future__ import annotations

from fal_judge_docs import place, shows
from fal_plan_docs import Json, pinned_checker, plan_of, plate, request

LOUNGE = place("Lounge", spec="a dark lounge", lighting="a chandelier")
STREET = place("Street", spec="a wet street", lighting="street lamps")
CHANDELIER = [{"source": "the chandelier", "side": "above"}]
LAMPS = [{"source": "the street lamps", "side": "back"}]
PROPS = [{"name": "Banknotes", "size_cm": 15, "size_axis": "length"}]


def frame(step_id: str, at: Json, needs: tuple[str, ...] = (), **parts: object) -> Json:
    refs = {"image_urls": [f"@ref:{each}" for each in needs]} if needs else {}
    return plate(
        id=step_id,
        input={"prompt": f"{step_id} frame", **refs},
        depends_on=list(needs),
        shows=shows(place=at, **parts),
    )


def shot(shot_id: str, frame_id: str) -> Json:
    return request(
        id=shot_id,
        input={"duration": "4", "prompt": "a take"},
        depends_on=[frame_id],
        links={"shot_id": shot_id},
    )


def notes(*requests: Json) -> tuple[str, ...]:
    return pinned_checker().review(plan_of(*requests, film_folder=".")).notes


def street_plate() -> Json:
    return frame("street-plate", STREET, light=LAMPS)


class TestCopiedShows:
    def test_street_frame_with_the_lounge_shows_names_both_requests_and_the_fields(self) -> None:
        found = notes(
            frame("lounge-frame", LOUNGE, props=PROPS, light=CHANDELIER),
            shot("s04", "lounge-frame"),
            street_plate(),
            frame("street-frame", LOUNGE, ("street-plate",), props=PROPS, light=CHANDELIER),
            shot("s12", "street-frame"),
        )

        assert len(found) == 1
        assert found[0].startswith("street-frame: shows.place, shows.props, shows.light equal")
        assert "lounge-frame" in found[0]
        assert "set shows from the own shot of street-frame" in found[0]

    def test_two_shots_that_share_a_place_have_no_note(self) -> None:
        found = notes(
            frame("lounge-frame", LOUNGE, light=CHANDELIER),
            shot("s04", "lounge-frame"),
            frame("second-frame", LOUNGE, ("lounge-frame",), light=CHANDELIER),
            shot("s05", "second-frame"),
        )

        assert found == ()

    def test_a_frame_that_borrows_clothes_from_another_place_but_shows_its_own_has_no_note(
        self,
    ) -> None:
        found = notes(
            frame("lounge-frame", LOUNGE, light=CHANDELIER),
            shot("s04", "lounge-frame"),
            street_plate(),
            frame("street-frame", STREET, ("lounge-frame", "street-plate"), light=LAMPS),
            shot("s12", "street-frame"),
        )

        assert found == ()

    def test_requests_of_the_same_shot_have_no_note(self) -> None:
        found = notes(
            frame("street-frame", LOUNGE, ("street-plate",), light=CHANDELIER),
            frame("street-frame-fix1", LOUNGE, ("street-plate",), light=CHANDELIER),
            street_plate(),
            shot("s12", "street-frame"),
            shot("s12-redraw1", "street-frame-fix1") | {"links": {"shot_id": "s12"}},
        )

        assert found == ()

    def test_two_views_of_one_place_are_not_copies_of_each_other(self) -> None:
        porch = place("Porch", spec="a wooden porch", lighting="morning sun")
        found = notes(
            frame("porch-view", porch | {"view": VIEW}, light=LAMPS),
            shot("s04", "porch-view"),
            street_plate(),
            frame("porch-frame", porch | {"view": OTHER_VIEW}, ("street-plate",), light=LAMPS),
            shot("s12", "porch-frame"),
        )

        assert found == ()


VIEW = {"side": "a", "size": "wide", "angle": "eye"}
OTHER_VIEW = {"side": "b", "size": "medium", "angle": "eye"}


class TestCopiedOut:
    def take(self, step_id: str, shot_id: str, out: str) -> Json:
        return request(
            id=step_id, input={"duration": "4", "prompt": "a take"}, links={"shot_id": shot_id}
        ) | {"out": out}

    def test_a_take_of_one_shot_that_writes_into_another_shots_folder_is_noted(self) -> None:
        found = notes(
            self.take("s06", "s06", "media/takes/s06"),
            self.take("s07", "s07", "media/takes/s06"),
        )

        assert found == (
            "s07: out is media/takes/s06, the folder of shot 's06', but s07 makes shot 's07', so "
            "its takes would land among those of 's06'; set out to the folder of its own shot",
        )

    def test_a_redraw_of_the_same_shot_may_share_its_folder(self) -> None:
        found = notes(
            self.take("s06", "s06", "media/takes/s06"),
            self.take("s06-redraw1", "s06", "media/takes/s06"),
            self.take("s07", "s07", "media/takes/s07"),
        )

        assert found == ()
