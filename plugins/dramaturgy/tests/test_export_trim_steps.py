"""The steps after the light that a prompt past the exporter's ceiling gives up: the sizes of
props, where people stand, the looks their pictures show, what a picture sent already shows, and
what each picture is used for. Two real films' first frames ran 344 to 459 words and takes 317.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from itertools import pairwise

import pytest
from dramakit.export_budget import Trim, char_count, trim_note
from dramakit.export_media_prompts import (
    Parent,
    PlateView,
    compose_plate_prompt,
)
from dramakit.export_media_prompts import (
    compose_within as compose_plate_within,
)
from dramakit.export_opening import Opening, Person
from dramakit.export_refs import MediaRefs, RefKind
from dramakit.export_video_prompt import ShotView, compose_video_prompt, compose_within
from dramakit.package import Character, IdentityAnchors, Package, Prop
from dramakit.package_terms import SizeAxis
from dramakit.profile_values import ImagePart, VideoPart
from export_docs import REQUEST_SHAPE

VIDEO_FACT_PARTS = (VideoPart.STYLE, VideoPart.LOCATION, VideoPart.CHARACTERS)
MakePackage = Callable[..., Package]
PARTS = (
    VideoPart.LOCATION,
    VideoPart.CHARACTERS,
    VideoPart.PROPS,
    VideoPart.SCALE,
    VideoPart.STAGING,
    VideoPart.ACTION,
)
OAR = Prop(
    id="oar",
    name="Oar",
    spec="a long ash oar with a worn grip",
    size_cm=200,
    size_axis=SizeAxis.LENGTH,
)


@pytest.fixture
def view(make_package: MakePackage) -> ShotView:
    """Shot s03 of the harbour package as an H3 take: a place plate, the fisherman's plate and a
    sized prop with a plate, so every step has something to give up.
    """
    package = make_package()
    refs = MediaRefs(REQUEST_SHAPE)
    plate = refs.add(RefKind.IMAGE, "@ref:harbour-plate")
    fisherman = refs.add(RefKind.IMAGE, "@ref:fisherman-ref")
    oar = refs.add(RefKind.IMAGE, "@ref:oar-ref")
    shot = package.shot("s03")
    assert shot is not None
    return ShotView(
        shot=shot,
        location=package.location("harbour"),
        location_refs=(plate,),
        characters=(package.character("fisherman"),),  # type: ignore[arg-type]
        props=(OAR,),
        subject_refs={"fisherman": (fisherman,), "oar": (oar,)},
        names={"fisherman": "The fisherman"},
        h3_words=True,
    )


def said(view: ShotView, step: Trim, *parts: VideoPart) -> str:
    return compose_video_prompt(replace(view, trim=step), parts or PARTS).text


class TestATakeGivesUpStepByStep:
    def test_the_sizes_of_props_go_at_their_step_and_not_before(self, view: ShotView) -> None:
        assert "The oar is about" in said(view, Trim.LIGHT, VideoPart.SCALE)
        assert said(view, Trim.SCALE, VideoPart.SCALE) == ""

    def test_where_people_stand_goes_at_its_step_and_not_before(self, view: ShotView) -> None:
        assert "of the frame" in said(view, Trim.SCALE, VideoPart.STAGING)
        assert "of the frame" not in said(view, Trim.POSITIONS, VideoPart.STAGING)

    def test_a_person_with_a_picture_keeps_every_anchor_at_every_step(self, view: ShotView) -> None:
        for step in Trim:
            assert "male, late 50s" in said(view, step, VideoPart.CHARACTERS), step

    def test_a_person_with_no_picture_keeps_every_anchor(self, view: ShotView) -> None:
        bare = replace(view, subject_refs={})

        assert "male, late 50s" in said(bare, Trim.ROLES, VideoPart.CHARACTERS)

    def test_the_words_for_a_prop_go_where_its_picture_is_sent(self, view: ShotView) -> None:
        assert "a long ash oar" in said(view, Trim.POSITIONS, VideoPart.PROPS)
        assert "a long ash oar" not in said(view, Trim.PICTURED, VideoPart.PROPS)

    def test_the_words_for_a_prop_stay_where_no_picture_is_sent(self, view: ShotView) -> None:
        pictureless = replace(view, subject_refs={})

        assert "a long ash oar" in said(pictureless, Trim.ROLES, VideoPart.PROPS)

    def test_what_a_place_and_a_prop_picture_are_used_for_goes_last(self, view: ShotView) -> None:
        full = said(view, Trim.PICTURED, VideoPart.LOCATION, VideoPart.PROPS)
        bare = said(view, Trim.ROLES, VideoPart.LOCATION, VideoPart.PROPS)

        assert "used only for" in full
        assert "used only for" not in bare

    def test_a_person_picture_is_never_given_up(self, view: ShotView) -> None:
        assert "@Image2: the fisherman." in said(view, Trim.ROLES, VideoPart.CHARACTERS)

    def test_each_step_is_shorter_than_the_one_before_and_the_limit_stops_it(
        self, view: ShotView
    ) -> None:
        counts = {step: char_count(said(view, step)) for step in Trim}
        steps = [Trim.LIGHT, Trim.SCALE, Trim.POSITIONS, Trim.PICTURED]

        assert all(counts[later] < counts[earlier] for earlier, later in pairwise(steps))
        for step in [*steps[1:], Trim.ROLES]:
            made = compose_within(view, PARTS, counts[step])
            assert made.trimmed is step, step


OPENING = Opening(
    "medium close-up",
    (
        Person(
            "Mira",
            ("Mira: female, mid 20s, black hair, cobalt bodysuit.",),
            True,
        ),
    ),
    True,
    (),
)


def frame(**changes: object) -> PlateView:
    parents = (Parent("location plate", "Gift box"), Parent("character reference", "Mira"))
    return replace(
        PlateView(brief="Mira stands in the box.", parents=parents, composed=True, opening=OPENING),
        **changes,  # type: ignore[arg-type]
    )


FRAME_PARTS = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.FRAMING, ImagePart.IDENTITY)


class TestTheCutOrder:
    def test_what_the_pictures_are_used_for_is_the_last_step(self) -> None:
        steps = list(Trim)

        assert steps[-1] is Trim.ROLES
        assert steps.index(Trim.SCALE) < steps.index(Trim.PICTURED) < steps.index(Trim.ROLES)

    def test_the_note_names_each_step_taken(self) -> None:
        note = trim_note("a frame", 6400, 5800, 6000, Trim.SCALE)

        assert "the light, the sizes of props" in note
        assert "the style" not in note


class TestAFrameGivesUpStepByStep:
    def test_the_sizes_of_props_go_at_their_step(self) -> None:
        sized = frame(props=(OAR,))

        assert "The oar is about" in compose_plate_prompt(
            replace(sized, trim=Trim.LIGHT), (ImagePart.SCALE,)
        )
        assert compose_plate_prompt(replace(sized, trim=Trim.SCALE), (ImagePart.SCALE,)) == ""

    def test_the_framing_sentence_goes_with_what_a_picture_shows(self) -> None:
        assert "Frame the picture" in compose_plate_prompt(frame(trim=Trim.POSITIONS), FRAME_PARTS)
        assert "Frame the picture" not in compose_plate_prompt(
            frame(trim=Trim.PICTURED), FRAME_PARTS
        )

    def test_what_each_picture_is_used_for_goes_last(self) -> None:
        full = compose_plate_prompt(frame(trim=Trim.PICTURED), FRAME_PARTS)
        bare = compose_plate_prompt(frame(trim=Trim.ROLES), FRAME_PARTS)

        assert "Image 1 is the location plate of Gift box, used only for" in full
        assert "Image 1 is the location plate of Gift box. Image 2 is the character" in bare
        assert "used only for" not in bare

    def test_a_frame_stops_at_the_step_that_brings_it_in(self) -> None:
        counts = {
            step: char_count(compose_plate_prompt(frame(trim=step), FRAME_PARTS)) for step in Trim
        }

        for step in (Trim.PICTURED, Trim.ROLES):
            _, _, reached = compose_plate_within(frame(), FRAME_PARTS, counts[step])
            assert reached is step, step


STYLE = "black-and-white 16 mm film, hard light, heavy grain"
COW = Character(
    id="cow",
    name="The Brahmin",
    identity_anchors=IdentityAnchors(
        sex="a cow",
        age_range="full-grown",
        hair="short tan hide, two heads side by side on one neck, each with horns",
        outfit="a leather collar",
        base_expression="both heads placid",
        build="a stocky bovine on four legs",
    ),
)


class TestTheTrimNeverDropsAFact:
    """Each earlier field failure: a style cut to its first clause drew colour film, a place spec
    left out drew another place, a creature's two heads cut to the clothes drew an ordinary cow.
    """

    @pytest.fixture
    def stripped(self, view: ShotView) -> str:
        shown = replace(
            view,
            style_line=STYLE,
            characters=(COW,),
            subject_refs={"cow": view.subject_refs["fisherman"]},
        )
        return compose_within(shown, (*VIDEO_FACT_PARTS,), 1).text

    def test_the_last_step_leaves_the_whole_style_line(self, stripped: str) -> None:
        assert STYLE in stripped

    def test_the_last_step_leaves_the_spec_of_the_place(
        self, stripped: str, make_package: MakePackage
    ) -> None:
        spec = make_package().location("harbour").spec  # type: ignore[union-attr]

        assert str(spec) in stripped

    def test_the_last_step_leaves_every_anchor_of_a_person_with_a_picture(
        self, stripped: str
    ) -> None:
        assert (
            "The Brahmin: a cow, full-grown, short tan hide, two heads side by side on one neck, "
            "each with horns, a leather collar, both heads placid, a stocky bovine on four legs."
        ) in stripped

    def test_a_frame_keeps_the_style_and_the_looks_of_its_people_at_its_last_step(self) -> None:
        last = list(Trim)[-1]
        said = compose_plate_prompt(
            frame(trim=last, style_line=STYLE),
            (*FRAME_PARTS, ImagePart.STYLE),
        )

        assert STYLE in said
        assert "mid 20s" in said
