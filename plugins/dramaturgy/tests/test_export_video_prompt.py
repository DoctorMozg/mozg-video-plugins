"""What a video prompt says of the place: at a close size its close detail, and a person drawn
from an evenly lit plate lit as the setting is, by each source from the side the camera sees it on;
of a take that keeps the sound of an event on screen, the second it sounds; and of a take made
against the song, how its faces sing and are framed.
"""

from __future__ import annotations

import pytest
from cue_docs import cue_doc, only
from dramakit.export_video_prompt import VOCALS_ONLY
from export_docs import Json, MakeSubject, plan_of, request

SUN = {"source": "low sun", "side": "left"}
LAMP = {"source": "paraffin lamp", "side": "above"}
LIT: Json = {"locations[0].light": [SUN, LAMP]}
# Shot s04 is staged on camera side b; here the fisherman stands in it too.
FISHERMAN_IN_S04: Json = {"shots[3].characters": ["fisherman"]}
CLOSE_SPEC = "wet stone of the quay edge"
WHOLE = (
    "Setting: Fishing harbour, small stone harbour with a wooden pier, moored fishing boats and a "
    "narrow harbour mouth, dawn,"
)
CLOSE = "Setting: Fishing harbour, wet stone of the quay edge, dawn, low sun through thin mist,"
RELIT = (
    "Light the fisherman as the setting is lit, by low sun from the left and paraffin lamp from "
    "above, not by the even light of the reference pictures."
)


def prompt_of(make_subject: MakeSubject, edits: Json | None = None, shot_id: str = "s02") -> str:
    return str(request(plan_of(make_subject, edits), shot_id)["input"]["prompt"])


class TestTheLightOfThePlace:
    def test_a_person_from_a_plate_is_lit_by_each_source_from_its_side(
        self, make_subject: MakeSubject
    ) -> None:
        assert RELIT in prompt_of(make_subject, LIT)

    def test_a_shot_on_side_b_sees_each_source_from_the_other_side(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {**LIT, **FISHERMAN_IN_S04}, "s04")

        assert (
            "Light the fisherman as the setting is lit, by low sun from the right and paraffin "
            "lamp from above, not by the even light of the reference pictures."
        ) in prompt

    def test_the_sources_are_said_although_the_words_of_the_place_say_no_light(
        self, make_subject: MakeSubject
    ) -> None:
        assert RELIT in prompt_of(make_subject, {**LIT, "locations[0].lighting": None})

    def test_a_place_with_words_and_no_source_keeps_the_sentence_of_its_words(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject)

        assert "Light the fisherman as the setting is lit." in prompt
        assert "even light" not in prompt

    def test_a_place_with_neither_relights_nobody(self, make_subject: MakeSubject) -> None:
        assert "as the setting is lit" not in prompt_of(
            make_subject, {"locations[0].lighting": None}
        )

    def test_a_shot_with_no_one_drawn_from_a_plate_relights_nobody(
        self, make_subject: MakeSubject
    ) -> None:
        assert "as the setting is lit" not in prompt_of(make_subject, LIT, "s04")


class TestTheDetailOfAClosePlace:
    @pytest.mark.parametrize("size", ["close-up", "extreme close-up", "Extreme close up"])
    def test_a_close_shot_names_the_close_detail_in_place_of_the_whole(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        edits = {"locations[0].close_spec": CLOSE_SPEC, "shots[1].camera.size": size}

        prompt = prompt_of(make_subject, edits)

        assert CLOSE in prompt
        assert "wooden pier" not in prompt

    @pytest.mark.parametrize("size", ["medium close-up", "medium", "wide"])
    def test_a_shot_that_is_not_held_close_names_the_whole_place(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        edits = {"locations[0].close_spec": CLOSE_SPEC, "shots[1].camera.size": size}

        assert WHOLE in prompt_of(make_subject, edits)

    def test_a_place_with_no_close_detail_is_named_without_its_room_at_a_close_size(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {"shots[1].camera.size": "close-up"})

        assert WHOLE not in prompt
        assert "Setting: Fishing harbour, dawn" in prompt


SYNC_S02: Json = {"shots[1].audio_content": "sync_sfx"}
DOOR_ON_S02: Json = only("audio_cues", cue_doc("door", shot="s02", intent="a door slams"))


class TestTheSoundOfAnEventOnScreen:
    def test_the_take_is_asked_for_its_sound_and_expected_to_have_it(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject, SYNC_S02), "s02")

        assert (shot["input"]["generate_audio"], shot["expect"]["has_audio"]) == (True, True)

    def test_the_cue_of_the_shot_is_heard_at_the_second_of_the_event(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {**SYNC_S02, "shots[1].event_s": 1.5, **DOOR_ON_S02})

        assert (
            "Audio: a door slams, in sync with the picture at 1.5 s, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )

    def test_a_shot_that_names_no_second_keeps_the_sound_in_sync_alone(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {**SYNC_S02, **DOOR_ON_S02})

        assert (
            "Audio: a door slams, in sync with the picture, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )

    def test_a_shot_with_no_cue_asks_for_the_sound_of_its_event(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {**SYNC_S02, "shots[1].event_s": 2.0})

        assert (
            "Audio: the sound of the event on screen, in sync with the picture at 2 s, no music; "
            "nobody speaks and every mouth stays closed."
        ) in prompt


MOUTH = (
    "The fisherman sings only while the voice of the supplied audio is heard, on the start, the "
    "syllables and the breaths of each phrase; a held note keeps one open vowel shape, and the "
    "lips close between phrases."
)
HEAD = "The head of the fisherman fills at least a third of the frame height."
VOCAL_STEM: Json = {"file": "vocal.wav", "sha256": "b" * 64}


def sung(edits: Json | None = None, *, stem: bool = False) -> Json:
    """Shot s02, the fisherman at a medium size, made against the song on H3 Max, which takes a
    song on text-to-video; no plate sends it elsewhere.
    """
    song: Json = {"file": "song.wav", "length_s": 16}
    if stem:
        song["vocal_stem"] = VOCAL_STEM
    return {
        "brief.family": "music-video",
        "brief.structure_template": "song-map@1",
        "brief.song": song,
        "brief.generator_profile": "h3-max@1",
        "brief.resolution": "768p",
        "assets": [],
        "shots[1].song_sync": True,
        "shots[1].audio_content": "none",
        **(edits or {}),
    }


WIDE: Json = {"shots[1].camera.size": "wide"}


class TestTheSingingOfATakeMadeAgainstTheSong:
    def test_the_mouth_follows_the_sung_line_and_the_head_fills_a_third_of_a_near_frame(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, sung())

        assert f"{MOUTH} {HEAD}" in prompt

    def test_the_singing_comes_after_the_camera_and_the_audio_and_before_the_ending_state(
        self, make_subject: MakeSubject
    ) -> None:
        context = request(plan_of(make_subject, sung()), "s02")["context"]

        assert context["prompt_parts"][-4:] == ["camera", "audio", "singing", "end_state"]

    def test_a_take_made_against_the_vocal_stem_hears_the_voice_alone(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, sung(stem=True))

        assert f"{HEAD} {VOCALS_ONLY} Ending state:" in prompt

    def test_a_take_made_against_the_full_mix_is_not_told_it_hears_the_voice_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert VOCALS_ONLY not in prompt_of(make_subject, sung())

    @pytest.mark.parametrize(
        ("staged", "said"),
        [
            (
                {"facing": "away"},
                "The fisherman sings seen from behind, and the face does not turn to the lens.",
            ),
            (
                {"facing": "right", "turn": "profile"},
                "The fisherman sings in profile, and the face does not turn to the lens.",
            ),
            (
                {"facing": "right", "face": "hidden"},
                "The fisherman sings in silhouette, the face kept in shadow.",
            ),
        ],
        ids=["from behind", "in profile", "in silhouette"],
    )
    def test_a_singer_seen_wide_keeps_the_face_the_staging_hides(
        self, make_subject: MakeSubject, staged: Json, said: str
    ) -> None:
        subject = {"id": "fisherman", "screen": "left", **staged}
        prompt = prompt_of(make_subject, sung({**WIDE, "shots[1].staging.subjects": [subject]}))

        assert f"{MOUTH} {said}" in prompt
        assert HEAD not in prompt

    def test_a_singer_seen_wide_with_the_face_to_the_lens_is_asked_for_no_turn(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, sung(WIDE))

        assert MOUTH in prompt
        assert "turn to the lens" not in prompt
        assert HEAD not in prompt

    def test_a_shot_that_names_no_size_frames_no_singer(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, sung({"shots[1].camera.size": None}))

        assert MOUTH in prompt
        assert "frame height" not in prompt

    def test_a_face_out_of_the_frame_sings_nothing_and_is_framed_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        subject = {"id": "fisherman", "screen": "left", "facing": "right", "face": "out_of_frame"}
        prompt = prompt_of(make_subject, sung({"shots[1].staging.subjects": [subject]}))

        assert " sings " not in prompt
        assert "frame height" not in prompt

    def test_a_shot_not_made_against_the_song_is_told_nothing_of_singing(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, sung({"shots[1].song_sync": False}, stem=True))

        assert (" sings " in prompt, HEAD in prompt, VOCALS_ONLY in prompt) == (False, False, False)
