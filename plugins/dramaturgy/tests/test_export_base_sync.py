"""An insert made against the sound of its anchor in the generation plan: the request carries the
stretch of that sound under the take, and waits for the request that makes it.
"""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from export_docs import (
    LIP_SYNC,
    Json,
    MakeSubject,
    as_footage,
    ids,
    plan_of,
    problem_lines,
    problems_at,
    request,
    unsent_tokens,
    waits_for_later,
    waits_wrongly,
)
from frame_docs import FRAME_ASSET, ON_FRAME
from insert_docs import insert_of, synced_of, with_inserts
from package_docs import music_video, song_of

H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}
# The voice request is the one the plan makes for the narration line, which carries its id.
VOICE = "narration_s01"
# The fisherman talks in s02 on H3 Max with no plate, so the voice rides as the target audio.
TALKING: Json = {**LIP_SYNC, **H3, "assets": []}
MOUTH_FRAME: Json = {**FRAME_ASSET, "id": "mouth-frame"}


def inserted(*inserts: Json, edits: Json = TALKING) -> Json:
    return {**edits, **with_inserts(*inserts)}


@pytest.fixture
def sounding(shipped_catalog: Catalog) -> Catalog:
    """H3 Max as a generator that makes sound with the picture and still takes a target audio."""
    return with_generator(shipped_catalog, "h3-max", speech_audio=True)


class TestFollowingAVoice:
    def test_the_request_carries_the_stretch_of_the_voice_under_the_take(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, inserted(synced_of())), "i1")

        assert sent["endpoint"] == "minimax/h3-max/text-to-video"
        assert sent["input"]["target_audio_url"] == f"@part:{VOICE}:1:3"
        assert sent["depends_on"] == [VOICE]

    @pytest.mark.parametrize(
        ("at_s", "stretch"),
        [
            pytest.param(0, "0:2", id="at the start of the anchor"),
            pytest.param(1, "1:3", id="inside the anchor"),
            pytest.param(2, "2:4", id="up to the end of the anchor"),
            pytest.param(1.5, "1.5:3.5", id="between two seconds"),
        ],
    )
    def test_the_stretch_starts_as_far_into_the_voice_as_the_insert_into_its_anchor(
        self, make_subject: MakeSubject, at_s: float, stretch: str
    ) -> None:
        plan = plan_of(make_subject, inserted(synced_of(at_s=at_s)))

        assert request(plan, "i1")["input"]["target_audio_url"] == f"@part:{VOICE}:{stretch}"

    def test_the_stretch_is_as_long_as_the_take_and_not_as_long_as_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, inserted(synced_of(take_s=3, out_s=1.5))), "i1")

        assert sent["input"]["target_audio_url"] == f"@part:{VOICE}:1:4"
        assert sent["input"]["duration"] == 3

    def test_a_window_that_starts_inside_the_take_leaves_the_stretch_where_it_was(
        self, make_subject: MakeSubject
    ) -> None:
        window = synced_of(at_s=1.5, in_s=0.5, out_s=2)

        sent = request(plan_of(make_subject, inserted(window)), "i1")

        assert sent["input"]["target_audio_url"] == f"@part:{VOICE}:1:3"

    def test_a_take_that_starts_a_frame_before_its_anchor_starts_at_the_first_second(
        self, make_subject: MakeSubject
    ) -> None:
        early = synced_of(at_s=0, in_s=0.04, out_s=1.54)

        sent = request(plan_of(make_subject, inserted(early)), "i1")

        assert sent["input"]["target_audio_url"] == f"@part:{VOICE}:0:2"

    def test_an_anchor_that_shows_a_later_part_of_its_take_moves_the_stretch_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        shown = {"shots[1].in_s": 1, "shots[1].out_s": 4, "shots[1].planned_s": 3}
        edits = inserted(synced_of(at_s=0), edits={**TALKING, **shown, "shots[1].take_s": 5})

        sent = request(plan_of(make_subject, edits), "i1")

        assert sent["input"]["target_audio_url"] == f"@part:{VOICE}:1:3"

    def test_the_insert_on_a_first_frame_goes_to_image_to_video_with_the_frame_and_the_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        edits = inserted(
            synced_of(first_frame="mouth-frame"),
            edits={**H3, **LIP_SYNC, "assets": lambda old: [*old, MOUTH_FRAME]},
        )

        sent = request(plan_of(make_subject, edits), "i1")

        assert sent["endpoint"] == "minimax/h3-max/image-to-video"
        assert sent["input"] == {
            "prompt": sent["input"]["prompt"],
            "prompt_expansion_mode": "disabled",
            "image_url": "@ref:mouth-frame",
            "target_audio_url": f"@part:{VOICE}:1:3",
            "resolution": "768P",
            "duration": 2,
        }
        assert sent["depends_on"] == ["mouth-frame", VOICE]

    def test_the_prompt_names_no_token_and_the_insert_adds_no_sound_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, inserted(synced_of()))

        assert unsent_tokens(request(plan, "i1")) == []
        assert "reference_audio_urls" not in request(plan, "i1")["input"]


class TestTheWholeTalkingExample:
    """A talking base on a first frame, and three inserts over it: the room, a sound, a mouth."""

    EDITS = inserted(
        insert_of("s03", 0.5),
        insert_of("s02", 3, insert_sound="add"),
        synced_of(first_frame="mouth-frame"),
        edits={
            **H3,
            **ON_FRAME,
            **LIP_SYNC,
            "assets": lambda old: [*old, {**FRAME_ASSET}, MOUTH_FRAME],
        },
    )

    def test_every_request_waits_for_what_its_markers_name_and_after_it(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, self.EDITS)

        assert problem_lines(plan) == []
        assert waits_wrongly(plan) == []
        assert waits_for_later(plan) == []

    def test_the_base_follows_the_voice_from_its_first_second_and_the_mouth_from_the_middle(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, self.EDITS)

        assert request(plan, "s02")["input"]["target_audio_url"] == f"@ref:{VOICE}"
        assert request(plan, "i3")["input"]["target_audio_url"] == f"@part:{VOICE}:1:3"

    def test_the_other_inserts_follow_nothing(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, self.EDITS)

        assert "target_audio_url" not in request(plan, "i1")["input"]
        assert "target_audio_url" not in request(plan, "i2")["input"]

    def test_the_frames_are_drawn_before_the_shots_that_open_on_them(
        self, make_subject: MakeSubject
    ) -> None:
        order = ids(plan_of(make_subject, self.EDITS))

        assert order.index("frame-1") < order.index("s02")
        assert order.index("mouth-frame") < order.index("i3")


class TestFollowingTheSoundOfAVideo:
    def test_the_request_carries_the_stretch_of_the_video_of_the_anchor_and_waits_for_it(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        plan = plan_of(
            make_subject, inserted(synced_of(), edits={**H3, "assets": []}), catalog=sounding
        )

        sent = request(plan, "i1")
        # The anchor is asked a second of lead-in, which the sound of its file starts after.
        assert sent["input"]["target_audio_url"] == "@part:s02:2:4"
        assert sent["depends_on"] == ["s02"]
        assert ids(plan).index("s02") < ids(plan).index("i1")

    def test_a_reuse_of_the_anchor_follows_the_video_of_the_shot_it_reuses(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        # s04 shows seconds 0 to 4 of the take of s02, so the insert 1 s into s04 is 1 s into it.
        reused = {
            "shots[3].take_from": "s02",
            "shots[3].in_s": 0,
            "shots[3].out_s": 4,
            **dict.fromkeys(f"shots[3].{field}" for field in ("camera", "action", "staging")),
        }
        edits = inserted(synced_of("s04", 1), edits={**H3, **reused, "assets": []})

        sent = request(plan_of(make_subject, edits, catalog=sounding), "i1")

        assert sent["input"]["target_audio_url"] == "@part:s02:1:3"

    def test_an_anchor_made_after_the_insert_cannot_be_waited_for(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        def turned(old: list[Json]) -> list[Json]:
            shots = with_inserts(synced_of())["shots"](old)  # type: ignore[operator]
            first, second = (
                next(each for each in shots if each["id"] == name) for name in ("i1", "s02")
            )
            first["order"], second["order"] = second["order"], first["order"]
            return list(shots)

        plan = plan_of(make_subject, {**H3, "assets": [], "shots": turned}, catalog=sounding)

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the video of s02, whose sound the insert follows, comes later in "
            "the plan"
        ]
        assert "i1" not in ids(plan)

    def test_an_anchor_that_could_not_be_made_leaves_the_insert_without_a_stretch(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        edits = inserted(synced_of(), edits={**H3, "assets": [], "shots[1].take_s": 40})

        plan = plan_of(make_subject, edits, catalog=sounding)

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the video of s02, whose sound the insert follows, had problems"
        ]

    def test_a_take_that_runs_past_the_video_it_follows_is_a_problem(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        edits = inserted(synced_of(at_s=3), edits={**H3, "assets": []})

        plan = plan_of(make_subject, edits, catalog=sounding)

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the take of shot i1 would run to 6 s of the sound of s02, which "
            "lasts 5 s"
        ]


class TestFollowingAClip:
    def test_the_request_carries_the_stretch_of_the_clip_under_the_take(
        self, make_subject: MakeSubject
    ) -> None:
        edits = inserted(synced_of(), edits={**H3, **as_footage(1), "assets": []})

        sent = request(plan_of(make_subject, edits), "i1")

        assert sent["input"]["target_audio_url"] == "@slice:A001_C001.mov:3:5"
        assert "depends_on" not in sent

    def test_a_take_that_runs_past_the_end_of_the_clip_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        short = {"footage[0].duration_s": 4}
        edits = inserted(synced_of(), edits={**H3, **as_footage(1), **short, "assets": []})

        assert problems_at(plan_of(make_subject, edits), "shots[2]") == [
            "shots[2].base_sync: the take of shot i1 would run to 5 s of the sound of A001_C001, "
            "which lasts 4 s"
        ]


class TestWhatCannotBeExported:
    def test_seedance_has_no_field_to_take_the_sound(self, make_subject: MakeSubject) -> None:
        plan = plan_of(
            make_subject, inserted(synced_of(take_s=4), edits={**LIP_SYNC, "assets": []})
        )

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: seedance-2.5 takes no sound in its text-to-video request, which "
            "is where shot i1 goes"
        ]
        assert "i1" not in ids(plan)

    def test_seedance_has_none_on_image_to_video_either(self, make_subject: MakeSubject) -> None:
        edits = inserted(
            synced_of(take_s=4, first_frame="mouth-frame"),
            edits={**LIP_SYNC, "assets": lambda old: [*old, MOUTH_FRAME]},
        )

        assert problems_at(plan_of(make_subject, edits), "shots[2]") == [
            "shots[2].base_sync: seedance-2.5 takes no sound in its image-to-video request, which "
            "is where shot i1 goes"
        ]

    def test_an_anchor_that_plays_no_sound_of_its_own_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, inserted(synced_of(), edits={**H3, "assets": []}))

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the anchor s02 plays no sound of its own to follow: its video is "
            "written without sound, or the generator h3-max makes none"
        ]

    def test_in_a_music_video_the_song_is_what_plays(self, make_subject: MakeSubject) -> None:
        edits = inserted(synced_of(), edits={**TALKING, **music_video(song_of(16))})

        [problem] = problems_at(plan_of(make_subject, edits), "shots[2]")

        assert "plays the song, which a take is made against with song_sync" in problem

    def test_a_shot_of_the_main_line_has_no_anchor_to_follow(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**TALKING, "shots[2].base_sync": True})

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the shot is made against the sound of its anchor and has no anchor"
        ]

    def test_an_insert_made_against_the_song_and_its_anchor_has_two_files_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        edits = inserted(synced_of(song_sync=True), edits={**TALKING, **music_video(song_of(16))})

        assert problems_at(plan_of(make_subject, edits), "shots[2]")[0] == (
            "shots[2].song_sync: the shot is made against the song and the sound of its anchor, "
            "and a request takes one file as target audio"
        )

    def test_an_insert_that_also_speaks_a_voice_has_two_files_to_send(
        self, make_subject: MakeSubject
    ) -> None:
        own_line = {
            "narration": lambda old: [
                *old,
                {**old[0], "id": "narration_i1", "shot_id": "i1", "delivery_mode": "lip_sync"},
            ]
        }
        edits = inserted(synced_of(audio_content="speech_lipsync"), edits={**TALKING, **own_line})

        assert problems_at(plan_of(make_subject, edits), "shots[2]")[0] == (
            "shots[2].base_sync: the shot is made against the sound of its anchor and a voice, "
            "and a request takes one file as target audio"
        )

    def test_a_take_shorter_than_the_least_the_generator_takes_is_a_problem(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        longer = with_generator(shipped_catalog, "h3-max", target_audio_min_s=3)

        plan = plan_of(make_subject, inserted(synced_of()), catalog=longer)

        assert problems_at(plan, "shots[2]") == [
            "shots[2].base_sync: the take lasts 2 s, and h3-max takes a target audio of 3 s at "
            "least"
        ]

    def test_a_voice_that_could_not_be_made_leaves_the_insert_without_a_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(
            make_subject, inserted(synced_of(), edits={**TALKING, "characters[0].voice": None})
        )

        assert "i1" not in ids(plan)
        assert any(line.startswith("shots[2].base_sync:") for line in problem_lines(plan))
