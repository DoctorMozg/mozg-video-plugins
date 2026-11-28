"""The questions a request's `shows` asks: who may be in the picture, what they wear, where they
are, the place, the light on people and the medium."""

from __future__ import annotations

from datetime import date

import pytest
from falkit.judge_look import FamilySigns, MediumSignals
from falkit.judge_shows import Asked, ShowsQuestions, questions_from
from falkit.plan_shows import (
    Face,
    LightSide,
    RequestShows,
    ShownLight,
    ShownMedium,
    ShownPerson,
    ShownPlace,
    ShownProp,
)

MARA = ShownPerson("Mara", height_cm=170, wears="a green coat")
TOM = ShownPerson("Tom")
INGA = ShownPerson("Inga")
FACES_HIDDEN: tuple[Face, ...] = ("hidden", "out_of_frame")


def on_sheet(*labels: str) -> tuple[str, ...]:
    return labels


def asked(
    shows: RequestShows, references: dict[str, tuple[str, ...]] | None = None
) -> dict[str, Asked]:
    found = questions_from(shows, references or {})
    assert len({q.key for q in found.asked}) == len(found.asked)
    return {q.key: q for q in found.asked}


def questions(
    shows: RequestShows, references: dict[str, tuple[str, ...]] | None = None
) -> ShowsQuestions:
    return questions_from(shows, references or {})


class TestWhoMayBeInThePicture:
    def test_a_request_that_does_not_list_people_gets_no_such_question(self) -> None:
        assert asked(RequestShows(props=(ShownProp("rope"),))) == {}

    def test_a_single_person_is_the_only_person(self) -> None:
        question = asked(RequestShows(people=(MARA,)))["extra_person"]

        assert question.ask == "Is Mara the only person in the picture?"
        assert (question.severity, question.tag) == ("critical", "extra_person")

    @pytest.mark.parametrize(
        ("people", "named"),
        [
            ((MARA, TOM), "Mara and Tom"),
            ((MARA, TOM, INGA), "Mara, Tom and Inga"),
        ],
    )
    def test_several_people_are_named_together(
        self, people: tuple[ShownPerson, ...], named: str
    ) -> None:
        question = asked(RequestShows(people=people))["extra_person"]

        assert question.ask == f"Are {named} the only people in the picture?"

    def test_an_empty_list_of_people_means_nobody_is_in_the_picture(self) -> None:
        question = asked(RequestShows(people=()))["extra_person"]

        assert question.ask == "Is the picture free of people?"
        assert question.severity == "critical"
        assert "Fail on any person" in question.look_for

    @pytest.mark.parametrize("people", [(MARA,), ()], ids=["a listed person", "nobody"])
    def test_people_the_prompt_asks_for_are_no_extra_person(
        self, people: tuple[ShownPerson, ...]
    ) -> None:
        look = asked(RequestShows(people=people))["extra_person"].look_for

        assert "whom the prompt does not ask for" in look
        # The longer allowance leaked leniency into other questions: keep it out.
        assert "up to the number" not in look

    def test_a_mirror_image_of_a_listed_person_is_not_another_person(self) -> None:
        question = asked(RequestShows(people=(MARA,)))["extra_person"]

        assert "copies someone in view is that person's reflection" in question.look_for

    def test_a_figure_in_glass_that_copies_nobody_in_view_is_a_person(self) -> None:
        # Calibration: two extra figures in a mirrored wall were passed as reflections of no one.
        question = asked(RequestShows(people=(MARA,)))["extra_person"]

        assert "copies nobody in view is a person" in question.look_for


class TestFaces:
    def test_a_seen_face_with_a_reference_picture_is_compared_with_it(self) -> None:
        found = asked(RequestShows(people=(TOM,)), {"tom": on_sheet("R1")})

        question = found["face_unlike:Tom"]
        assert question.severity == "critical"
        assert question.tag == "face_unlike"
        assert question.ask == (
            "Does the face of Tom look like the same person as in reference picture R1?"
        )
        assert question.look_for.startswith("Open R1 (listed under references;")
        assert "compare the face of Tom with it:" in question.look_for

    def test_several_reference_pictures_are_all_named(self) -> None:
        found = asked(RequestShows(people=(TOM,)), {"tom": on_sheet("R1", "R3")})

        question = found["face_unlike:Tom"]
        assert question.ask == (
            "Does the face of Tom look like the same person as in reference pictures R1 and R3?"
        )
        assert question.look_for.startswith("Open R1 and R3 (listed under references;")
        assert "with each of them:" in question.look_for

    def test_three_reference_pictures_are_listed_with_commas(self) -> None:
        found = asked(RequestShows(people=(TOM,)), {"tom": on_sheet("R1", "R2", "R4")})

        assert "pictures R1, R2 and R4?" in found["face_unlike:Tom"].ask

    def test_the_question_remembers_which_pictures_it_compares_with(self) -> None:
        found = asked(RequestShows(people=(TOM,)), {"tom": on_sheet("R2", "R5")})

        assert found["face_unlike:Tom"].labels == ("R2", "R5")

    def test_every_case_in_which_no_picture_can_be_opened_ends_in_unverified(self) -> None:
        question = asked(RequestShows(people=(TOM,)), {"tom": on_sheet("R1")})["face_unlike:Tom"]

        assert "no picture to compare with can be opened" in question.look_for

    def test_a_person_with_no_reference_gets_a_remark_and_no_question(self) -> None:
        found = questions(RequestShows(people=(TOM,)))

        assert "face_unlike:Tom" not in {q.key for q in found.asked}
        assert found.notes == ("no face question for Tom: no reference among the inputs",)

    @pytest.mark.parametrize("face", FACES_HIDDEN)
    def test_a_face_the_picture_hides_is_not_compared_and_not_remarked_on(self, face: Face) -> None:
        shown = ShownPerson("Tom", face=face)

        found = questions(RequestShows(people=(shown,)), {"tom": on_sheet("R1")})

        assert all(not q.key.startswith("face_unlike") for q in found.asked)
        assert found.notes == ()

    def test_a_face_the_frame_keeps_out_is_asked_to_stay_out(self) -> None:
        found = asked(RequestShows(people=(ShownPerson("Tom", face="out_of_frame"),)))

        kept = found["face_shown:Tom"]
        assert kept.severity == "critical"
        assert kept.tag == "extra_person"
        assert "face of Tom stay out of the frame" in kept.ask

    def test_a_hidden_face_is_not_asked_to_stay_out(self) -> None:
        found = asked(RequestShows(people=(ShownPerson("Tom", face="hidden"),)))

        assert all(not key.startswith("face_shown") for key in found)

    def test_a_face_in_view_is_not_asked_to_stay_out(self) -> None:
        assert all(not key.startswith("face_shown") for key in asked(RequestShows(people=(TOM,))))

    def test_a_face_stated_in_frame_is_compared_like_one_that_says_nothing(self) -> None:
        found = asked(RequestShows(people=(ShownPerson("Tom", face="in_frame"),)), {"tom": ("R1",)})

        assert "face_unlike:Tom" in found

    def test_the_reference_is_found_whatever_the_case_or_the_spaces_of_the_name(self) -> None:
        found = asked(RequestShows(people=(ShownPerson("  Tom "),)), {"tom": on_sheet("R1")})

        assert "face_unlike:  Tom " in found

    def test_each_person_gets_a_question_only_when_they_have_a_reference(self) -> None:
        found = asked(RequestShows(people=(MARA, TOM)), {"mara": on_sheet("R1")})

        assert "face_unlike:Mara" in found
        assert "face_unlike:Tom" not in found


class TestWardrobe:
    def test_a_person_with_an_outfit_is_checked_against_it(self) -> None:
        question = asked(RequestShows(people=(MARA,)))["wardrobe:Mara"]

        assert question.ask == "Is Mara dressed as described: a green coat?"
        assert (question.severity, question.tag) == ("critical", "wardrobe")

    def test_a_person_without_an_outfit_gets_no_wardrobe_question(self) -> None:
        assert "wardrobe:Tom" not in asked(RequestShows(people=(TOM,)))


class TestBuild:
    def test_a_person_with_a_build_is_asked_whether_the_body_matches_it_quoted(self) -> None:
        stated = ShownPerson("Tom", build="rugby-forward, about 90 kg")

        question = asked(RequestShows(people=(stated,)))["build:Tom"]

        assert question.ask == (
            'Does the body of Tom match the build the package gives, "rugby-forward, about 90 kg"?'
        )
        assert (question.severity, question.tag) == ("major", "other")
        assert "Answer unverified" in question.look_for

    def test_a_person_without_a_build_gets_no_build_question(self) -> None:
        assert not [
            key for key in asked(RequestShows(people=(TOM, MARA))) if key.startswith("build")
        ]


class TestPlacement:
    def test_a_person_the_package_places_is_asked_whether_they_are_there(self) -> None:
        placed = ShownPerson("The Clerk", placed="inside the booth")

        question = asked(RequestShows(people=(placed,)))["placement:The Clerk"]

        assert question.ask == "Is The Clerk inside the booth?"
        assert (question.severity, question.tag) == ("major", "other")

    def test_a_prop_the_package_places_is_asked_the_same(self) -> None:
        lamp = ShownProp("the brass lamp", placed="on the desk")

        question = asked(RequestShows(props=(lamp,)))["placement:the brass lamp"]

        assert question.ask == "Is the brass lamp on the desk?"
        assert question.tag == "other"

    def test_a_subject_with_no_position_gets_no_such_question(self) -> None:
        shows = RequestShows(people=(MARA,), props=(ShownProp("rope"),))

        assert not [key for key in asked(shows) if key.startswith("placement")]

    def test_the_question_says_what_to_do_when_the_subject_or_its_holder_is_hidden(self) -> None:
        placed = ShownPerson("The Clerk", placed="inside the booth")

        look = asked(RequestShows(people=(placed,)))["placement:The Clerk"].look_for

        assert "inside the booth" in look
        assert "Answer unverified" in look

    def test_positions_follow_the_wardrobe_of_the_people_and_come_before_the_place(self) -> None:
        shows = RequestShows(
            people=(ShownPerson("Mara", wears="a green coat", placed="at the desk"),),
            props=(ShownProp("rope", placed="on the floor"),),
            place=ShownPlace("the pier"),
        )

        keys = [q.key for q in questions(shows).asked]

        assert keys == [
            "extra_person",
            "wardrobe:Mara",
            "placement:Mara",
            "placement:rope",
            "location",
            "openings",
        ]


class TestPlace:
    def test_a_bare_place_asks_only_where(self) -> None:
        found = asked(RequestShows(place=ShownPlace("the pier")))

        assert list(found) == ["location", "openings"]
        assert (found["location"].severity, found["location"].tag) == ("major", "location")

    def test_every_door_window_and_stair_must_stand_in_a_wall(self) -> None:
        found = asked(RequestShows(place=ShownPlace("the pier")))["openings"]

        assert (found.severity, found.tag) == ("major", "location")
        assert "door, window and stair" in found.ask
        assert "free-standing" in found.look_for
        assert "as in R<n>" in found.look_for

    def test_a_frame_with_no_opening_passes_and_unverified_is_for_a_hidden_wall(self) -> None:
        found = asked(RequestShows(place=ShownPlace("the pier")))["openings"]

        assert 'pass with the evidence "no door, window or stair in view"' in found.look_for
        assert "unverified only when an opening is in view" in found.look_for

    def test_the_description_of_the_place_goes_into_the_question(self) -> None:
        found = asked(RequestShows(place=ShownPlace("the pier", spec="wooden, in fog")))

        assert "the pier (wooden, in fog)" in found["location"].ask

    def test_lighting_and_the_hour_are_asked_apart_from_each_other(self) -> None:
        place = ShownPlace("the pier", time_of_day="dawn", lighting="a lantern on a post")

        found = asked(RequestShows(place=place))

        assert list(found) == ["location", "openings", "light:lighting", "light:time_of_day"]
        assert "a lantern on a post" in found["light:lighting"].ask
        assert "dawn" in found["light:time_of_day"].ask
        assert {found[k].tag for k in ("light:lighting", "light:time_of_day")} == {"light"}
        assert {found[k].severity for k in ("light:lighting", "light:time_of_day")} == {"major"}


class TestWhatAPlaceInherits:
    PLACE = ShownPlace("the pier", time_of_day="dawn", lighting="a lantern on a post")

    @pytest.mark.parametrize("key", ["location", "openings", "light:lighting", "light:time_of_day"])
    def test_a_feature_a_reference_already_shows_passes_as_in_that_reference(
        self, key: str
    ) -> None:
        text = asked(RequestShows(place=self.PLACE))[key].look_for

        assert "a reference picture of the place, or the first frame the take starts from" in text
        assert 'write "as in R<n>" in the evidence' in text

    def test_the_other_questions_are_judged_on_the_picture_itself(self) -> None:
        found = asked(RequestShows(people=(MARA,), props=(ShownProp("shard", 60, "height"),)))

        assert all("as in R<n>" not in question.look_for for question in found.values())


class TestSizes:
    def test_a_sized_prop_beside_a_person_is_a_pair_whose_severity_the_ratio_decides(self) -> None:
        found = asked(RequestShows(people=(MARA,), props=(ShownProp("shard", 60, "height"),)))

        question = found["scale:shard/Mara"]
        assert question.severity is None
        assert question.tag == "scale"
        assert question.scale is not None
        assert "should be 0.353" in question.ask

    def test_a_pair_allows_perspective_and_says_how_far_off_counts(self) -> None:
        found = asked(RequestShows(people=(MARA,), props=(ShownProp("shard", 60, "height"),)))

        look = found["scale:shard/Mara"].look_for
        assert "nearer the camera than the other looks larger by perspective" in look
        assert "never answer from the raw pixel sizes" in look
        assert "off by 25% of the expected one or more is a fault" in look
        assert "by 50% or more a critical one" in look

    def test_pairs_that_do_not_fit_the_sheet_are_remarked_on(self) -> None:
        props = tuple(ShownProp(f"prop{n}", 10 + n, "height") for n in range(5))

        found = questions(RequestShows(people=(), props=props))

        [note] = [each for each in found.notes if "size pair" in each]
        assert note.endswith("are not asked: the sheet holds the first")

    def test_props_without_a_size_are_not_measured(self) -> None:
        found = asked(RequestShows(people=(MARA,), props=(ShownProp("rope"),)))

        assert found.keys() == {"extra_person", "wardrobe:Mara"}


class TestOrderAndInput:
    def test_people_come_first_then_the_place_then_the_sizes(self) -> None:
        shows = RequestShows(
            people=(MARA,),
            props=(ShownProp("shard", 60, "height"),),
            place=ShownPlace("the pier"),
        )

        keys = [q.key for q in questions(shows).asked]

        assert keys == ["extra_person", "wardrobe:Mara", "location", "openings", "scale:shard/Mara"]

    def test_shows_that_state_nothing_ask_nothing(self) -> None:
        assert questions(RequestShows()) == ShowsQuestions(())

    def test_something_that_is_not_shows_is_refused(self) -> None:
        with pytest.raises(ValueError, match="shows must be RequestShows"):
            questions_from({"people": []}, {})  # type: ignore[arg-type]


LAMP = ShownLight("a lantern", "left")
SUN = ShownLight("the low sun", "back")


class TestLightOnPeople:
    def test_people_in_a_lit_scene_are_asked_whether_its_sources_light_them(self) -> None:
        found = asked(RequestShows(people=(MARA, TOM), light=(LAMP, SUN)))

        light = found["light_people"]
        assert (light.severity, light.tag) == ("major", "light")
        assert light.ask == (
            "Are Mara and Tom lit by the light of the scene, a lantern from the left and the low "
            "sun from behind, and not by an even light of their own?"
        )
        assert "lit evenly from the front, as on a reference sheet" in light.look_for
        assert 'write "as in R<n>"' in light.look_for

    @pytest.mark.parametrize(
        "shows",
        [
            RequestShows(light=(LAMP,)),
            RequestShows(people=(), light=(LAMP,)),
            RequestShows(people=(MARA,), place=ShownPlace("the pier", lighting="a lantern")),
        ],
        ids=["nobody listed", "nobody to be shown", "no source of light"],
    )
    def test_it_is_not_asked_without_people_or_a_source(self, shows: RequestShows) -> None:
        assert "light_people" not in asked(shows)

    @pytest.mark.parametrize(
        ("side", "said"),
        [("right", "from the right"), ("front", "from the front"), ("above", "from above")],
    )
    def test_each_side_is_said_as_the_camera_sees_it(self, side: LightSide, said: str) -> None:
        found = asked(RequestShows(people=(MARA,), light=(ShownLight("a window", side),)))

        assert f"Is Mara lit by the light of the scene, a window {said}," in (
            found["light_people"].ask
        )


SIGNALS = MediumSignals(
    date(2026, 11, 4),
    2,
    {"live_action": FamilySigns("filmed live action", "drawn", ("outlines", "flat tones"))},
)


class TestTheMedium:
    def test_the_medium_of_the_film_is_asked_with_its_signs(self) -> None:
        found = questions_from(RequestShows(medium=ShownMedium("live_action")), {}, SIGNALS)

        [medium] = found.asked
        assert (medium.key, medium.severity, medium.tag) == ("medium", "major", "artefact")
        assert medium.ask.startswith("Is the picture made as filmed live action throughout")
        assert "(1) outlines; (2) flat tones. Fail only when at least 2" in medium.look_for

    def test_a_mixed_medium_is_remarked_on_and_not_asked(self) -> None:
        found = questions_from(RequestShows(medium=ShownMedium("mixed")), {}, SIGNALS)

        assert found == ShowsQuestions(
            (), ("no medium question: the medium is mixed, so any look may show",)
        )

    def test_the_shipped_signs_are_read_when_none_are_given(self) -> None:
        found = asked(RequestShows(medium=ShownMedium("animation_2d")))

        assert "skin pores" in found["medium"].look_for

    def test_light_and_medium_come_after_the_place_and_before_the_sizes(self) -> None:
        shows = RequestShows(
            people=(MARA,),
            props=(ShownProp("shard", 60, "height"),),
            place=ShownPlace("the pier"),
            light=(LAMP,),
            medium=ShownMedium("live_action"),
        )

        keys = [q.key for q in questions_from(shows, {}, SIGNALS).asked]

        assert keys == [
            "extra_person",
            "wardrobe:Mara",
            "location",
            "openings",
            "light_people",
            "medium",
            "scale:shard/Mara",
        ]
