"""The prompts the exports compose: a video shot, a plate and a music cue."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import replace

import pytest
from dramakit.export_eyeline import Gaze
from dramakit.export_index import SubjectKind
from dramakit.export_media_prompts import (
    Parent,
    PlateView,
    compose_music_prompt,
    compose_plate_prompt,
)
from dramakit.export_refs import MediaRefs, RefKind
from dramakit.export_video_prompt import (
    ONE_TAKE,
    ShotView,
    VoiceRef,
    Wearing,
    compose_video_prompt,
)
from dramakit.export_wording import PLAIN_SURFACES
from dramakit.package import (
    Camera,
    Character,
    IdentityAnchors,
    Look,
    Package,
    StagedSubject,
    Staging,
)
from dramakit.package_terms import AudioContent, CameraSide, Eyes, Face, Facing, Screen
from dramakit.profile_values import ImagePart, MusicPart, VideoPart
from dramakit.shot_picture import Pictured, ShotPicture
from export_docs import BLANK_TEXTS, BUILD, EMPTY_PLACE, EVEN_LIGHT, NO_WORDS, REQUEST_SHAPE, Json
from look_docs import DRY, TOWN

MakeView = Callable[..., ShotView]
MakeCast = Callable[..., dict[str, object]]
MakePackage = Callable[..., Package]

# What the characters part says of the fisherman of the harbour package when he has a plate.
IDENTITY = (
    "The fisherman's identity comes only from @Image2; do not copy the pose, background or "
    "lighting from it."
)
FISHERMAN = (
    "The fisherman: male, late 50s, short grey hair under a dark wool cap, yellow oilskin coat, "
    f"dark trousers, rubber boots, calm and weathered. {IDENTITY}"
)
LIT = "Light the fisherman as the setting is lit."
# What is not copied from a picture of a character: the clothes too, when it is not the look's.
NOT_COPIED = [
    pytest.param(True, "the pose, background or lighting", id="a plate of the look"),
    pytest.param(False, "the clothes, pose, background or lighting", id="no plate of the look"),
]


@pytest.fixture
def make_view(make_package: MakePackage) -> MakeView:
    """The view of shot s02 of the harbour package, with its location plate and the fisherman's.
    Keyword changes replace fields of the view, and `shot_changes` replace fields of the shot.
    """
    package = make_package()

    def make(*, shot_changes: dict[str, object] | None = None, **changes: object) -> ShotView:
        refs = MediaRefs(REQUEST_SHAPE)
        plate = refs.add(RefKind.IMAGE, "@ref:harbour-plate")
        fisherman = refs.add(RefKind.IMAGE, "@ref:fisherman-ref")
        shot = package.shot("s02")
        assert shot is not None
        view = ShotView(
            shot=replace(shot, **(shot_changes or {})),  # type: ignore[arg-type]
            style_line="Soft dawn light.",
            location=package.location("harbour"),
            location_refs=(plate,),
            characters=(package.character("fisherman"),),  # type: ignore[arg-type]
            subject_refs={"fisherman": (fisherman,)},
            names={"fisherman": "The fisherman"},
        )
        return replace(view, **changes)  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_cast() -> MakeCast:
    """View fields for characters of the given names, each with a plate except those in `bare`."""

    def make(*names: str, bare: Collection[str] = ()) -> dict[str, object]:
        refs = MediaRefs(REQUEST_SHAPE)
        cast = tuple(Character(id=name.lower().replace(" ", "-"), name=name) for name in names)
        plates = {
            each.id: (refs.add(RefKind.IMAGE, f"@ref:{each.id}-ref"),)
            for each in cast
            if each.name not in bare
        }
        return {"characters": cast, "subject_refs": plates}

    return make


def said(view: ShotView, *parts: VideoPart) -> str:
    return compose_video_prompt(view, parts).text


def camera_said(view: ShotView) -> str:
    """The camera part without the sentence that closes it, which test_export_one_take reads."""
    return said(view, VideoPart.CAMERA).removesuffix(ONE_TAKE).strip()


def lit_by(view: ShotView, lighting: str | None) -> ShotView:
    assert view.location is not None
    return replace(view, location=replace(view.location, lighting=lighting))


def with_anchors(view: ShotView, **changes: str | None) -> ShotView:
    """The view with some anchors of its only character changed."""
    (fisherman,) = view.characters
    assert fisherman.identity_anchors is not None
    anchors = replace(fisherman.identity_anchors, **changes)
    return replace(view, characters=(replace(fisherman, identity_anchors=anchors),))


def worn(look: Json, *, plate: bool) -> dict[str, Wearing]:
    """What a view holds when the fisherman wears a look of look_docs, with a plate of it or not."""
    return {"fisherman": Wearing(Look(**look), has_plate=plate)}


class TestComposition:
    def test_the_parts_come_in_the_order_the_profile_names_them(self, make_view: MakeView) -> None:
        view = make_view()
        forward = said(view, VideoPart.STYLE, VideoPart.ACTION)
        backward = said(view, VideoPart.ACTION, VideoPart.STYLE)
        assert forward == (
            "Soft dawn light. A fisherman in a yellow oilskin coat coils a wet rope on the pier."
        )
        assert backward == (
            "A fisherman in a yellow oilskin coat coils a wet rope on the pier. Soft dawn light."
        )

    def test_only_the_parts_named_are_used(self, make_view: MakeView) -> None:
        assert said(make_view(), VideoPart.END_STATE) == (
            "Ending state: the rope is coiled and he turns toward the boat."
        )

    @pytest.mark.parametrize("part", list(VideoPart))
    def test_every_part_a_profile_may_name_has_a_builder(
        self, make_view: MakeView, part: VideoPart
    ) -> None:
        assert isinstance(said(make_view(), part), str)

    def test_a_part_with_nothing_to_say_adds_nothing(self, make_view: MakeView) -> None:
        view = make_view(style_line=None, location=None, characters=(), subject_refs={})
        assert said(view, VideoPart.STYLE, VideoPart.LOCATION, VideoPart.CHARACTERS) == ""

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_style_with_nothing_in_it_adds_nothing(
        self, make_view: MakeView, nothing: str | None
    ) -> None:
        assert said(make_view(style_line=nothing), VideoPart.STYLE) == ""


class TestContinuation:
    def test_a_continuous_shot_continues_after_the_end_of_the_clip_before(
        self, make_view: MakeView
    ) -> None:
        tail = MediaRefs(REQUEST_SHAPE).add(RefKind.VIDEO, "@tail:s02:3", "s02")
        assert said(make_view(tail=tail), VideoPart.CONTINUATION) == (
            "Continue after the final moment of @Video1; preserve its velocity, camera direction, "
            "spatial state and momentum, and do not replay, restart, loop or summarize it."
        )

    def test_a_cut_names_no_clip_before(self, make_view: MakeView) -> None:
        assert said(make_view(), VideoPart.CONTINUATION) == ""


class TestSetting:
    def test_the_setting_is_described_and_tied_to_its_plate(self, make_view: MakeView) -> None:
        assert said(make_view(), VideoPart.LOCATION) == (
            "Setting: Fishing harbour, small stone harbour with a wooden pier, moored fishing "
            "boats and a narrow harbour mouth, dawn, low sun through thin mist, cool shadows, "
            "warm highlights. The setting comes only from @Image1; do not copy people or the "
            "camera angle from it."
        )

    def test_a_setting_without_a_plate_is_only_described(self, make_view: MakeView) -> None:
        assert "comes only from" not in said(make_view(location_refs=()), VideoPart.LOCATION)

    def test_several_plates_of_a_setting_are_all_named(self, make_view: MakeView) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        view = make_view(
            location_refs=(refs.add(RefKind.IMAGE, "@ref:a"), refs.add(RefKind.IMAGE, "@ref:b"))
        )
        assert said(view, VideoPart.LOCATION).endswith(
            "The setting comes only from @Image1 and @Image2; do not copy people or the camera "
            "angle from them."
        )

    def test_no_setting_adds_nothing(self, make_view: MakeView) -> None:
        assert said(make_view(location=None), VideoPart.LOCATION) == ""


class TestPeople:
    def test_a_character_is_described_by_the_anchors_in_the_order_of_the_contract(
        self, make_view: MakeView
    ) -> None:
        assert said(make_view(), VideoPart.CHARACTERS) == (
            f"{FISHERMAN} Light the fisherman as the setting is lit."
        )

    def test_a_character_without_a_plate_is_only_described(self, make_view: MakeView) -> None:
        assert "comes only from" not in said(make_view(subject_refs={}), VideoPart.CHARACTERS)

    def test_a_character_without_anchors_is_named_only_through_its_plate(
        self, make_view: MakeView, make_package: MakePackage
    ) -> None:
        narrator = make_package().character("narrator")
        refs = MediaRefs(REQUEST_SHAPE).add(RefKind.IMAGE, "@ref:narrator-ref")
        view = make_view(characters=(narrator,), subject_refs={"narrator": (refs,)})
        assert said(view, VideoPart.CHARACTERS) == (
            "The narrator's identity comes only from @Image1; do not copy the pose, background "
            "or lighting from it. Light the narrator as the setting is lit."
        )

    def test_a_prop_is_described_by_its_spec_and_tied_to_its_plate(
        self, make_view: MakeView, make_package: MakePackage
    ) -> None:
        boat = make_package().prop("boat")
        assert boat is not None
        plate = MediaRefs(REQUEST_SHAPE).add(RefKind.IMAGE, "@ref:boat-plate")
        view = make_view(props=(boat,), subject_refs={"boat": (plate,)})
        assert said(view, VideoPart.PROPS) == (
            "Small blue boat: weathered clinker-built dinghy, faded blue, a coil of rope in the "
            "bow. Small blue boat's design comes only from @Image1; do not copy the background "
            "or lighting from it."
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_prop_with_no_words_for_a_spec_is_named_only_through_its_plate(
        self, make_view: MakeView, make_package: MakePackage, nothing: str | None
    ) -> None:
        boat = make_package().prop("boat")
        assert boat is not None
        plate = MediaRefs(REQUEST_SHAPE).add(RefKind.IMAGE, "@ref:boat-plate")
        view = make_view(props=(replace(boat, spec=nothing),), subject_refs={"boat": (plate,)})
        assert said(view, VideoPart.PROPS) == (
            "Small blue boat's design comes only from @Image1; do not copy the background or "
            "lighting from it."
        )


class TestBuild:
    def test_the_build_follows_the_base_expression(self, make_view: MakeView) -> None:
        view = with_anchors(make_view(), build=BUILD)
        assert said(view, VideoPart.CHARACTERS) == (
            "The fisherman: male, late 50s, short grey hair under a dark wool cap, yellow oilskin "
            f"coat, dark trousers, rubber boots, calm and weathered, {BUILD}. {IDENTITY} {LIT}"
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_build_with_no_words_adds_nothing(
        self, make_view: MakeView, nothing: str | None
    ) -> None:
        view = with_anchors(make_view(), build=nothing)
        assert said(view, VideoPart.CHARACTERS) == f"{FISHERMAN} {LIT}"

    def test_a_build_is_said_when_it_is_the_only_anchor(self, make_view: MakeView) -> None:
        (fisherman,) = make_view().characters
        view = make_view(
            characters=(replace(fisherman, identity_anchors=IdentityAnchors(build=BUILD)),)
        )
        assert said(view, VideoPart.CHARACTERS).startswith(f"The fisherman: {BUILD}. ")


class TestLooksWorn:
    def test_a_look_stands_in_for_the_outfit_and_the_hair_of_the_anchors(
        self, make_view: MakeView
    ) -> None:
        view = make_view(wearing=worn(TOWN, plate=True))
        assert said(view, VideoPart.CHARACTERS) == (
            f"The fisherman: male, late 50s, {TOWN['hair']}, {TOWN['outfit']}, "
            f"calm and weathered. {IDENTITY} {LIT}"
        )

    def test_a_look_that_sets_no_hair_keeps_the_hair_of_the_anchors(
        self, make_view: MakeView
    ) -> None:
        view = make_view(wearing=worn(DRY, plate=True))
        assert said(view, VideoPart.CHARACTERS) == (
            "The fisherman: male, late 50s, short grey hair under a dark wool cap, "
            f"{DRY['outfit']}, calm and weathered. {IDENTITY} {LIT}"
        )

    def test_the_build_stays_after_the_base_expression_when_a_look_dresses_the_character(
        self, make_view: MakeView
    ) -> None:
        view = with_anchors(make_view(wearing=worn(TOWN, plate=True)), build=BUILD)
        assert said(view, VideoPart.CHARACTERS).startswith(
            f"The fisherman: male, late 50s, {TOWN['hair']}, {TOWN['outfit']}, "
            f"calm and weathered, {BUILD}. "
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_look_with_no_words_for_its_hair_sets_none(
        self, make_view: MakeView, nothing: str | None
    ) -> None:
        view = make_view(wearing=worn(TOWN | {"hair": nothing}, plate=True))
        assert said(view, VideoPart.CHARACTERS) == (
            "The fisherman: male, late 50s, short grey hair under a dark wool cap, "
            f"{TOWN['outfit']}, calm and weathered. {IDENTITY} {LIT}"
        )

    @pytest.mark.parametrize("blank", BLANK_TEXTS)
    def test_a_look_with_no_words_for_its_outfit_leaves_the_outfit_of_the_anchors(
        self, make_view: MakeView, blank: str
    ) -> None:
        view = make_view(wearing=worn(TOWN | {"outfit": blank}, plate=True))
        assert said(view, VideoPart.CHARACTERS) == (
            f"The fisherman: male, late 50s, {TOWN['hair']}, yellow oilskin coat, dark trousers, "
            f"rubber boots, calm and weathered. {IDENTITY} {LIT}"
        )

    def test_a_character_without_anchors_is_dressed_by_the_look_alone(
        self, make_view: MakeView, make_package: MakePackage
    ) -> None:
        narrator = make_package().character("narrator")
        wearing = {"narrator": Wearing(Look(**DRY), has_plate=False)}
        view = make_view(characters=(narrator,), subject_refs={}, wearing=wearing)
        assert said(view, VideoPart.CHARACTERS) == f"The narrator: {DRY['outfit']}."

    @pytest.mark.parametrize(("has_plate", "ignored"), NOT_COPIED)
    def test_the_clothes_are_not_copied_from_a_picture_that_is_not_of_the_look(
        self, make_view: MakeView, has_plate: bool, ignored: str
    ) -> None:
        view = make_view(wearing=worn(TOWN, plate=has_plate))
        assert f"identity comes only from @Image2; do not copy {ignored} from it." in said(
            view, VideoPart.CHARACTERS
        )

    def test_every_picture_of_the_character_is_named_when_the_clothes_are_not_copied(
        self, make_view: MakeView
    ) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        plates = (refs.add(RefKind.IMAGE, "@ref:a"), refs.add(RefKind.IMAGE, "@ref:b"))
        view = make_view(subject_refs={"fisherman": plates}, wearing=worn(TOWN, plate=False))
        assert (
            "identity comes only from @Image1 and @Image2; do not copy the clothes, pose, "
            "background or lighting from them." in said(view, VideoPart.CHARACTERS)
        )

    def test_a_character_with_no_picture_is_only_described_whatever_the_look(
        self, make_view: MakeView
    ) -> None:
        view = make_view(subject_refs={}, wearing=worn(TOWN, plate=False))
        assert said(view, VideoPart.CHARACTERS) == (
            f"The fisherman: male, late 50s, {TOWN['hair']}, {TOWN['outfit']}, calm and weathered."
        )

    @pytest.mark.parametrize(("has_plate", "ignored"), NOT_COPIED)
    def test_a_look_changes_what_is_said_of_the_character_who_wears_it_only(
        self, make_view: MakeView, make_cast: MakeCast, has_plate: bool, ignored: str
    ) -> None:
        wearing = {"mara": Wearing(Look(**TOWN), has_plate=has_plate)}
        view = make_view(**make_cast("Mara", "Ben"), wearing=wearing)
        assert said(view, VideoPart.CHARACTERS) == (
            f"Mara: {TOWN['hair']}, {TOWN['outfit']}. "
            f"Mara's identity comes only from @Image1; do not copy {ignored} from it. "
            "Ben's identity comes only from @Image2; do not copy the pose, background or "
            "lighting from it. Light Mara and Ben as the setting is lit."
        )

    def test_a_look_of_a_character_the_view_does_not_list_changes_nothing(
        self, make_view: MakeView
    ) -> None:
        wearing = {"mara": Wearing(Look(**TOWN), has_plate=False)}
        assert said(make_view(wearing=wearing), VideoPart.CHARACTERS) == f"{FISHERMAN} {LIT}"


class TestSettingLight:
    @pytest.mark.parametrize(
        ("names", "said_of_them"),
        [
            (("Mara",), "Light Mara as the setting is lit."),
            (("Mara", "Ben"), "Light Mara and Ben as the setting is lit."),
            (("Mara", "Ben", "Cy"), "Light Mara, Ben and Cy as the setting is lit."),
            (("The fisherman",), "Light the fisherman as the setting is lit."),
        ],
    )
    def test_the_characters_with_a_plate_are_lit_as_the_setting_is_in_one_sentence(
        self, make_view: MakeView, make_cast: MakeCast, names: tuple[str, ...], said_of_them: str
    ) -> None:
        said_of_cast = said(make_view(**make_cast(*names)), VideoPart.CHARACTERS)
        assert said_of_cast.endswith(f" {said_of_them}")
        assert said_of_cast.count("as the setting is lit") == 1

    def test_a_character_with_no_plate_is_left_out_of_the_sentence(
        self, make_view: MakeView, make_cast: MakeCast
    ) -> None:
        view = make_view(**make_cast("Mara", "Ben", bare=("Ben",)))
        assert said(view, VideoPart.CHARACTERS).endswith(" Light Mara as the setting is lit.")

    def test_a_character_with_two_plates_is_named_once(self, make_view: MakeView) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        plates = (refs.add(RefKind.IMAGE, "@ref:a"), refs.add(RefKind.IMAGE, "@ref:b"))
        view = make_view(subject_refs={"fisherman": plates})
        assert said(view, VideoPart.CHARACTERS).endswith(
            " Light the fisherman as the setting is lit."
        )

    @pytest.mark.parametrize(
        "has_plate",
        [
            pytest.param(True, id="the picture is a plate of the look"),
            pytest.param(False, id="the picture is the plate of the character in other clothes"),
        ],
    )
    def test_a_character_dressed_by_a_look_is_lit_as_the_setting_is(
        self, make_view: MakeView, has_plate: bool
    ) -> None:
        view = make_view(wearing=worn(TOWN, plate=has_plate))
        assert said(view, VideoPart.CHARACTERS).endswith(f" {LIT}")

    def test_a_character_in_a_look_with_no_picture_at_all_is_left_out_of_the_sentence(
        self, make_view: MakeView, make_cast: MakeCast
    ) -> None:
        wearing = {"mara": Wearing(Look(**TOWN), has_plate=False)}
        view = make_view(**make_cast("Mara", "Ben", bare=("Mara",)), wearing=wearing)
        assert said(view, VideoPart.CHARACTERS).endswith(" Light Ben as the setting is lit.")

    def test_no_character_with_a_plate_means_no_sentence(
        self, make_view: MakeView, make_cast: MakeCast
    ) -> None:
        view = make_view(**make_cast("Mara", "Ben", bare=("Mara", "Ben")))
        assert said(view, VideoPart.CHARACTERS) == ""

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_setting_with_no_words_for_its_light_means_no_sentence(
        self, make_view: MakeView, nothing: str | None
    ) -> None:
        assert said(lit_by(make_view(), nothing), VideoPart.CHARACTERS) == FISHERMAN

    def test_a_shot_with_no_setting_means_no_sentence(self, make_view: MakeView) -> None:
        assert said(make_view(location=None), VideoPart.CHARACTERS) == FISHERMAN


class TestStaging:
    @pytest.mark.parametrize(
        ("screen", "place"),
        [
            (Screen.LEFT, "on the left of the frame"),
            (Screen.CENTER, "in the center of the frame"),
            (Screen.RIGHT, "on the right of the frame"),
        ],
    )
    @pytest.mark.parametrize(
        ("facing", "way"),
        [
            (Facing.LEFT, "facing left"),
            (Facing.RIGHT, "facing right"),
            (Facing.CAMERA, "facing the camera"),
            (Facing.AWAY, "facing away from the camera"),
        ],
    )
    def test_a_subject_stands_in_a_place_of_the_frame_and_faces_a_way(
        self, make_view: MakeView, screen: Screen, place: str, facing: Facing, way: str
    ) -> None:
        staging = Staging(
            camera_side=CameraSide.A,
            subjects=(StagedSubject(id="fisherman", screen=screen, facing=facing),),
        )
        view = make_view(shot_changes={"staging": staging})
        assert said(view, VideoPart.STAGING) == f"The fisherman is {place}, {way}."

    def test_an_empty_frame_is_said_so(self, make_view: MakeView) -> None:
        staging = Staging(camera_side=CameraSide.A, subjects=())
        assert said(make_view(shot_changes={"staging": staging}), VideoPart.STAGING) == (
            "Nobody is in the frame."
        )

    def test_a_subject_without_a_name_is_called_by_its_id(self, make_view: MakeView) -> None:
        assert said(make_view(names={}), VideoPart.STAGING).startswith("Fisherman is on the left")

    def test_a_shot_without_staging_says_nothing_of_it(self, make_view: MakeView) -> None:
        assert said(make_view(shot_changes={"staging": None}), VideoPart.STAGING) == ""

    @pytest.mark.parametrize("tight", [False, True], ids=["wide", "tight"])
    def test_the_eyes_are_placed_after_the_positions_even_in_a_tight_shot(
        self, make_view: MakeView, tight: bool
    ) -> None:
        view = make_view(gazes=(Gaze("The fisherman", Eyes.OFF_LENS),), tight=tight)

        staged = said(view, VideoPart.STAGING)

        assert staged.endswith("The fisherman looks just past the lens, never into it.")
        assert ("is on the left" in staged) is not tight


class TestAction:
    def test_the_states_and_the_action_are_the_words_of_the_package(
        self, make_view: MakeView
    ) -> None:
        assert said(make_view(), VideoPart.START_STATE, VideoPart.ACTION, VideoPart.END_STATE) == (
            "Starting state: the rope lies in a loose heap at his feet. "
            "A fisherman in a yellow oilskin coat coils a wet rope on the pier. "
            "Ending state: the rope is coiled and he turns toward the boat."
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    @pytest.mark.parametrize(
        ("part", "field"),
        [
            (VideoPart.START_STATE, "start_state"),
            (VideoPart.ACTION, "action"),
            (VideoPart.END_STATE, "end_state"),
        ],
    )
    def test_a_state_or_action_with_nothing_in_it_adds_nothing(
        self, make_view: MakeView, part: VideoPart, field: str, nothing: str | None
    ) -> None:
        assert said(make_view(shot_changes={field: nothing}), part) == ""


class TestCamera:
    @pytest.mark.parametrize(
        ("camera", "said_of_it"),
        [
            (
                Camera(size="wide", angle="eye level", movement="push in"),
                "Camera: wide shot, eye level, push in.",
            ),
            (Camera(size="medium close-up", movement="static"), "Camera: medium close-up, static."),
            (Camera(size="close-up"), "Camera: close-up."),
            (Camera(size="overhead shot", angle="high"), "Camera: overhead shot, high."),
            (Camera(angle="low", movement="tilt up"), "Camera: low, tilt up."),
            (
                Camera(size="wide", note="slow, until the boat fills the lower third"),
                "Camera: wide shot; slow, until the boat fills the lower third.",
            ),
            (Camera(note="handheld"), "Camera: handheld."),
            (Camera(size="wide", note="  "), "Camera: wide shot."),
            (Camera(size="wide", note=""), "Camera: wide shot."),
        ],
    )
    def test_the_camera_is_said_in_size_angle_movement_and_note(
        self, make_view: MakeView, camera: Camera, said_of_it: str
    ) -> None:
        assert camera_said(make_view(shot_changes={"camera": camera})) == said_of_it

    @pytest.mark.parametrize("camera", [None, Camera(), Camera(note=""), Camera(note=" \n ")])
    def test_a_shot_that_says_nothing_of_its_camera_has_no_camera_line(
        self, make_view: MakeView, camera: Camera | None
    ) -> None:
        assert camera_said(make_view(shot_changes={"camera": camera})) == ""


class TestAudio:
    def test_ambience_is_the_natural_sound_of_the_setting_without_music(
        self, make_view: MakeView
    ) -> None:
        assert said(make_view(), VideoPart.AUDIO) == (
            "Audio: the natural ambience of the setting, no music; "
            "nobody speaks and every mouth stays closed."
        )

    def test_ambience_follows_the_sound_cues_of_the_shot(self, make_view: MakeView) -> None:
        view = make_view(sounds=("rope scraping on stone", "gulls far off"))
        assert said(view, VideoPart.AUDIO) == (
            "Audio: rope scraping on stone; gulls far off, no music; "
            "nobody speaks and every mouth stays closed."
        )

    def test_a_silent_shot_adds_nothing(self, make_view: MakeView) -> None:
        view = make_view(shot_changes={"audio_content": AudioContent.NONE})
        assert said(view, VideoPart.AUDIO) == ""

    def test_a_lip_sync_shot_names_the_voice_it_is_sent(self, make_view: MakeView) -> None:
        voice = VoiceRef(
            "The fisherman", MediaRefs(REQUEST_SHAPE).add(RefKind.AUDIO, "@ref:line_1", "line_1")
        )
        view = make_view(
            shot_changes={"audio_content": AudioContent.SPEECH_LIPSYNC}, voices=(voice,)
        )
        assert said(view, VideoPart.AUDIO) == (
            "Audio: @Audio1 carries the voice of the fisherman; preserve its spoken voice and "
            "timing, with precise lip articulation and continuous natural micro-expressions. "
            "Add no music."
        )

    def test_several_voices_are_named_each_by_its_token(self, make_view: MakeView) -> None:
        refs = MediaRefs(REQUEST_SHAPE)
        voices = (
            VoiceRef("Anna", refs.add(RefKind.AUDIO, "@ref:a", "a")),
            VoiceRef(None, refs.add(RefKind.AUDIO, "@ref:b", "b")),
        )
        view = make_view(shot_changes={"audio_content": AudioContent.SPEECH_LIPSYNC}, voices=voices)
        assert said(view, VideoPart.AUDIO) == (
            "Audio: @Audio1 carries the voice of Anna and @Audio2 carries the voice of the "
            "speaker; preserve their spoken voice and timing, with precise lip articulation and "
            "continuous natural micro-expressions. Add no music."
        )

    @pytest.mark.parametrize(
        ("listener_face", "added"),
        [
            pytest.param(None, True, id="a listener in the frame"),
            pytest.param(Face.OUT_OF_FRAME, False, id="the listener's face out of frame"),
            pytest.param(Face.HIDDEN, False, id="the listener's face hidden"),
        ],
    )
    def test_a_two_shot_asks_for_each_syllable_and_a_closed_listener_mouth(
        self, make_view: MakeView, listener_face: Face | None, added: bool
    ) -> None:
        anna, ben = Character(id="anna", name="Anna"), Character(id="ben", name="Ben")
        heard = StagedSubject(id="ben", screen=Screen.RIGHT, facing=Facing.LEFT, face=listener_face)
        both = ShotPicture((Pictured(anna, None, None), Pictured(ben, heard, None)), (), None)
        voice = VoiceRef("Anna", MediaRefs(REQUEST_SHAPE).add(RefKind.AUDIO, "@ref:a", "a"))
        view = make_view(
            shot_changes={"audio_content": AudioContent.SPEECH_LIPSYNC},
            voices=(voice,),
            picture=both,
        )

        audio = said(view, VideoPart.AUDIO)

        two_shot = (
            "Anna shapes every syllable with the lips, even through a smile, and Ben keeps the "
            "mouth closed while Anna speaks."
        )
        assert (two_shot in audio) is added

    def test_a_speaker_alone_in_the_frame_gets_no_two_shot_line(self, make_view: MakeView) -> None:
        anna = Character(id="anna", name="Anna")
        voice = VoiceRef("Anna", MediaRefs(REQUEST_SHAPE).add(RefKind.AUDIO, "@ref:a", "a"))
        view = make_view(
            shot_changes={"audio_content": AudioContent.SPEECH_LIPSYNC},
            voices=(voice,),
            picture=ShotPicture((Pictured(anna, None, None),), (), None),
        )

        assert "every syllable" not in said(view, VideoPart.AUDIO)

    def test_a_lip_sync_shot_without_a_voice_adds_nothing(self, make_view: MakeView) -> None:
        view = make_view(shot_changes={"audio_content": AudioContent.SPEECH_LIPSYNC})
        assert said(view, VideoPart.AUDIO) == ""


LOCATION_USE = "the layout, materials, colours and light of the place"
PROP_USE = "the shape, colour and material of the object"
PERSON_USE = "the face, hair, build and clothes of the person"


class TestPlatePrompt:
    PARTS = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE, ImagePart.LIGHT)

    def test_a_plate_with_no_picture_to_start_from_is_its_brief_and_the_style(self) -> None:
        view = PlateView(brief="Wide harbour at dawn", style_line="Soft light.")
        assert compose_plate_prompt(view, self.PARTS) == "Wide harbour at dawn. Soft light."

    def test_a_plate_that_starts_from_pictures_names_what_each_shows(self) -> None:
        parents = (Parent("location plate", "Fishing harbour"), Parent("prop sheet"))
        view = PlateView(brief="The fisherman on the pier.", parents=parents)
        assert compose_plate_prompt(view, self.PARTS) == (
            "Image 1 is the location plate of Fishing harbour, used only for "
            f"{LOCATION_USE}. Image 2 is the prop sheet, used only for {PROP_USE}. "
            f"Keep these as the pictures show them. {PLAIN_SURFACES} The fisherman on the pier."
        )

    def test_one_picture_is_kept_as_it_shows(self) -> None:
        view = PlateView(brief="Brief.", parents=(Parent("plate"),))
        assert "Image 1 is the plate, used only for what it shows." in compose_plate_prompt(
            view, self.PARTS
        )

    def test_the_parts_follow_the_profile(self) -> None:
        view = PlateView(brief="Brief.", parents=(Parent("plate"),), style_line="Style.")
        assert compose_plate_prompt(view, (ImagePart.STYLE, ImagePart.BRIEF)) == "Style. Brief."

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_style_with_nothing_in_it_adds_nothing(self, nothing: str | None) -> None:
        view = PlateView(brief="Brief.", style_line=nothing)
        assert compose_plate_prompt(view, self.PARTS) == "Brief."

    @pytest.mark.parametrize("blank", BLANK_TEXTS)
    def test_a_plate_with_no_words_in_its_brief_is_refused(self, blank: str) -> None:
        with pytest.raises(ValueError, match="the brief of a plate"):
            PlateView(brief=blank)

    @pytest.mark.parametrize(
        "shows",
        [
            SubjectKind.CHARACTER,
            SubjectKind.LOCATION,
            SubjectKind.PROP,
            SubjectKind.LOOK,
            None,
        ],
    )
    def test_a_plate_that_puts_no_look_on_anyone_keeps_its_sentence_whatever_it_shows(
        self, shows: SubjectKind | None
    ) -> None:
        parents = (Parent("character reference", "Mara"),)
        view = PlateView(brief="Brief.", parents=parents, shows=shows)
        assert compose_plate_prompt(view, (ImagePart.INPUTS,)) == (
            f"Image 1 is the character reference of Mara, used only for {PERSON_USE}. "
            f"Keep these as the pictures show them. {PLAIN_SURFACES}"
        )

    @pytest.mark.parametrize(
        ("name", "inside"),
        [("The fisherman", "the fisherman"), ("The Old Mill", "the Old Mill"), ("Theo", "Theo")],
    )
    def test_the_name_of_what_a_picture_shows_stands_inside_the_sentence(
        self, name: str, inside: str
    ) -> None:
        view = PlateView(brief="Brief.", parents=(Parent("location plate", name),))
        assert compose_plate_prompt(view, (ImagePart.INPUTS,)) == (
            f"Image 1 is the location plate of {inside}, used only for {LOCATION_USE}. "
            f"Keep these as the pictures show them. {PLAIN_SURFACES}"
        )


class TestFirstFramePrompt:
    # A frame poses a character in a place and may break what the plate shows whole.
    def test_a_frame_from_several_pictures_composes_them_and_lets_the_brief_change_them(
        self,
    ) -> None:
        parents = (Parent("location plate", "Rooftop"), Parent("character reference", "Mara"))
        view = PlateView(brief="Mara crouches by the burst wall.", parents=parents, composed=True)

        assert compose_plate_prompt(view, (ImagePart.INPUTS,)) == (
            f"Image 1 is the location plate of Rooftop, used only for {LOCATION_USE}. "
            f"Image 2 is the character reference of Mara, used only for {PERSON_USE}. "
            "Compose what they show into the one moment this brief describes; where the brief "
            "changes a pose or a state, the brief wins. " + PLAIN_SURFACES
        )

    def test_a_frame_from_one_picture_places_what_it_shows(self) -> None:
        view = PlateView(brief="Brief.", parents=(Parent("plate"),), composed=True)

        assert compose_plate_prompt(view, (ImagePart.INPUTS,)) == (
            "Image 1 is the plate, used only for what it shows. Compose what they show into the "
            "one moment this brief describes; where the brief changes a pose or a state, the "
            "brief wins. " + PLAIN_SURFACES
        )

    def test_a_frame_with_no_picture_to_start_from_is_its_brief(self) -> None:
        view = PlateView(brief="Brief.", composed=True)

        assert compose_plate_prompt(view, (ImagePart.INPUTS, ImagePart.BRIEF)) == "Brief."


class TestLookPlatePrompt:
    PARTS = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE, ImagePart.LIGHT)
    INPUTS = (ImagePart.INPUTS,)

    def look_plate(self, *parents: Parent, look: Json = DRY) -> PlateView:
        return PlateView(
            brief="The fisherman in town clothes.",
            parents=parents,
            shows=SubjectKind.LOOK,
            look=Look(**look),
        )

    def test_a_look_keeps_the_person_of_the_picture_it_starts_from_and_is_dressed_by_the_brief(
        self,
    ) -> None:
        view = self.look_plate(Parent("character reference", "The fisherman"))
        assert compose_plate_prompt(view, self.PARTS) == (
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            "Show the person from Image 1 dressed as this brief says; their clothing from "
            "Image 1 is not used. Ensure the features of the person from Image 1 remain "
            f"completely unchanged. The fisherman in town clothes. {EVEN_LIGHT}"
        )

    def test_a_look_that_sets_hair_takes_the_hair_from_the_brief_as_well(self) -> None:
        view = self.look_plate(Parent("character reference", "The fisherman"), look=TOWN)
        assert compose_plate_prompt(view, self.INPUTS) == (
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            "Show the person from Image 1 dressed and with their hair styled as this brief "
            "says; their clothing from Image 1 is not used. Ensure the features of the person "
            "from Image 1 remain completely unchanged."
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_look_with_no_words_for_its_hair_leaves_the_hair_to_the_person(
        self, nothing: str | None
    ) -> None:
        view = self.look_plate(Parent("character reference", "Mara"), look=TOWN | {"hair": nothing})
        assert "Show the person from Image 1 dressed as this brief says;" in compose_plate_prompt(
            view, self.INPUTS
        )

    def test_several_pictures_are_named_one_by_one_and_the_person_they_show_is_kept(self) -> None:
        parents = (Parent("character reference", "The fisherman"), Parent("location plate", "Pier"))
        assert compose_plate_prompt(self.look_plate(*parents), self.INPUTS) == (
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            f"Image 2 is the location plate of Pier, used only for {LOCATION_USE}. "
            "Show the person from Image 1 dressed as this brief says; their clothing from "
            "Image 1 is not used. Ensure the features of the person from Image 1 remain "
            "completely unchanged."
        )

    @pytest.mark.parametrize(
        ("name", "inside"),
        [("The fisherman", "the fisherman"), ("Mara", "Mara"), ("Theo", "Theo")],
    )
    def test_the_name_of_the_wearer_stands_inside_the_sentence(
        self, name: str, inside: str
    ) -> None:
        view = self.look_plate(Parent("character reference", name))
        assert compose_plate_prompt(view, self.INPUTS).startswith(
            f"Image 1 is the character reference of {inside}, used only for "
        )

    def test_a_picture_with_no_subject_is_named_by_its_kind_alone(self) -> None:
        view = self.look_plate(Parent("character reference"))
        assert compose_plate_prompt(view, self.INPUTS).startswith(
            "Image 1 is the character reference, used only for "
        )

    def test_a_look_that_starts_from_no_picture_has_no_sentence_about_pictures(self) -> None:
        assert compose_plate_prompt(self.look_plate(), self.PARTS) == (
            f"The fisherman in town clothes. {EVEN_LIGHT}"
        )


class TestPlateLight:
    PARTS = (ImagePart.BRIEF, ImagePart.STYLE, ImagePart.LIGHT)

    @pytest.mark.parametrize("shows", [SubjectKind.CHARACTER, SubjectKind.LOOK, SubjectKind.PROP])
    def test_a_character_a_look_or_a_prop_is_lit_evenly_after_the_style(
        self, shows: SubjectKind
    ) -> None:
        view = PlateView(brief="Brief.", style_line="Style.", shows=shows)
        assert compose_plate_prompt(view, self.PARTS) == f"Brief. Style. {EVEN_LIGHT}"

    def test_a_location_keeps_its_own_light_and_is_held_empty(self) -> None:
        view = PlateView(brief="Brief.", style_line="Style.", shows=SubjectKind.LOCATION)
        assert compose_plate_prompt(view, self.PARTS) == f"Brief. Style. {EMPTY_PLACE}"

    def test_a_plate_that_shows_nothing_ends_with_the_style(self) -> None:
        view = PlateView(brief="Brief.", style_line="Style.")
        assert compose_plate_prompt(view, self.PARTS) == "Brief. Style."

    def test_the_light_stands_where_the_profile_puts_it(self) -> None:
        view = PlateView(brief="Brief.", style_line="Style.", shows=SubjectKind.CHARACTER)
        parts = (ImagePart.LIGHT, ImagePart.BRIEF)
        assert compose_plate_prompt(view, parts) == f"{EVEN_LIGHT} Brief."

    def test_a_profile_that_does_not_name_the_light_leaves_it_out(self) -> None:
        view = PlateView(brief="Brief.", style_line="Style.", shows=SubjectKind.PROP)
        parts = (ImagePart.BRIEF, ImagePart.STYLE)
        assert compose_plate_prompt(view, parts) == "Brief. Style."

    def test_the_light_is_said_without_a_style_line_too(self) -> None:
        view = PlateView(brief="Brief.", shows=SubjectKind.CHARACTER)
        assert compose_plate_prompt(view, self.PARTS) == f"Brief. {EVEN_LIGHT}"


class TestMusicPrompt:
    PARTS = (MusicPart.INTENT, MusicPart.TONE, MusicPart.INTENSITY)

    def test_a_cue_is_asked_for_by_its_intent_the_tone_and_the_intensity(self) -> None:
        assert compose_music_prompt("slow acoustic bed", "calm, warm", 1, self.PARTS) == (
            "Instrumental music: slow acoustic bed. Mood: calm, warm. "
            "Intensity: 1 on a scale from 0 to 3."
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_an_intent_with_nothing_in_it_is_left_out(self, nothing: str | None) -> None:
        assert compose_music_prompt(nothing, "calm", None, self.PARTS) == "Mood: calm."

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_tone_with_nothing_in_it_is_left_out(self, nothing: str | None) -> None:
        assert compose_music_prompt("slow bed", nothing, None, self.PARTS) == (
            "Instrumental music: slow bed."
        )

    def test_an_intensity_of_zero_is_still_said(self) -> None:
        assert compose_music_prompt(None, None, 0, self.PARTS) == (
            "Intensity: 0 on a scale from 0 to 3."
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_nothing_given_is_an_empty_prompt(self, nothing: str | None) -> None:
        assert compose_music_prompt(nothing, nothing, None, self.PARTS) == ""
