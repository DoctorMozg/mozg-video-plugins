"""Inserts in the conform plan: their values, the checks of the plan and its JSON."""

from __future__ import annotations

import json

import pytest
from conform_model_docs import (
    bed_stem,
    edited,
    insert_file,
    insert_lane,
    insert_placement,
    insert_plan,
    make_plan,
    music_track,
    picture_file,
    plan_document,
    skipped_insert,
    skipped_shot,
    sound_file,
    text_of,
    without,
)
from dvrkit.conform_model import ConformPlan, PlanFormatError
from dvrkit.conform_values import Skipped


class TestInsertPlacement:
    def test_an_insert_that_plays_under_places_no_sound(self) -> None:
        insert = insert_placement()

        assert (insert.sound, insert.sound_track, insert.end_frame) == ("under", None, 72)

    def test_it_lies_on_v2_or_above_because_v1_carries_the_shots(self) -> None:
        with pytest.raises(ValueError, match="track must be 2 or more, got 1: V1 carries"):
            insert_placement(track=1)

    @pytest.mark.parametrize("track", [True, 2.0, "2", None])
    def test_the_track_is_a_whole_number(self, track: object) -> None:
        with pytest.raises(ValueError, match="track must be 2 or more"):
            insert_placement(track=track)

    def test_it_reads_as_many_frames_as_it_lasts(self) -> None:
        with pytest.raises(
            ValueError, match="lasts 48 frames but reads 47: a plan does not retime"
        ):
            insert_placement(source_out=47)

    def test_it_names_a_shot_file(self) -> None:
        with pytest.raises(ValueError, match="names 'stem:bed', not a shot file"):
            insert_placement(media_key="stem:bed")

    @pytest.mark.parametrize("sound", ["mute", "", None])
    def test_the_sound_is_one_of_the_three_modes(self, sound: object) -> None:
        with pytest.raises(ValueError, match="sound must be one of under, add, own"):
            insert_placement(sound=sound)

    def test_an_insert_that_is_under_has_no_sound_to_place(self) -> None:
        with pytest.raises(ValueError, match="is under, so it places no sound"):
            insert_placement(sound="under", sound_track=3)

    def test_an_own_insert_puts_its_sound_on_a1_and_nowhere_else(self) -> None:
        assert insert_placement(sound="own", sound_track=1).sound_track == 1
        with pytest.raises(ValueError, match="is own, so its sound goes on A1"):
            insert_placement(sound="own", sound_track=3)

    @pytest.mark.parametrize("mode", ["add", "duck"])
    @pytest.mark.parametrize("track", [1, 0, 2.5, True])
    def test_an_insert_on_a_lane_puts_its_sound_above_a1(self, track: object, mode: str) -> None:
        with pytest.raises(ValueError, match=f"is {mode}, so its sound goes on A2 or above"):
            insert_placement(sound=mode, sound_track=track)

    def test_an_insert_that_places_no_sound_may_be_add_or_own(self) -> None:
        assert insert_placement(sound="add").sound_track is None
        assert insert_placement(sound="own").sound_track is None


class TestSkippedInserts:
    def test_an_insert_left_out_may_give_a_reason_only_inserts_have(self) -> None:
        assert skipped_insert(reason="anchor_skipped").insert is True

    def test_a_shot_skipped_from_the_segments_may_not(self) -> None:
        with pytest.raises(ValueError, match="reason must be one of status_planned"):
            skipped_shot(reason="insert_past_end")

    def test_an_insert_left_out_may_give_a_reason_a_file_gives(self) -> None:
        assert skipped_insert(reason="status_missing").reason == "status_missing"

    def test_the_flag_is_a_flag(self) -> None:
        with pytest.raises(ValueError, match="insert must be true or false"):
            Skipped("s3", "sc2", "status_planned", insert=1)  # type: ignore[arg-type]


class TestPlanWithInserts:
    def test_a_plan_with_an_insert_survives_a_round_trip_through_its_json(self) -> None:
        plan = insert_plan()

        assert ConformPlan.from_json(plan.to_json()) == plan

    def test_the_insert_is_written_under_its_own_key_after_the_segments(self) -> None:
        document = json.loads(insert_plan().to_json())

        assert list(document).index("inserts") == list(document).index("segments") + 1
        assert document["inserts"] == [
            {
                "shot_id": "i01",
                "scene_id": "sc1",
                "media_key": "shot:i01",
                "track": 2,
                "start_frame": 24,
                "frames": 48,
                "source_in": 0,
                "source_out": 48,
                "sound": "under",
                "sound_track": None,
                "key": None,
            }
        ]

    def test_an_insert_adds_no_time_to_the_pictures(self) -> None:
        assert insert_plan().length == make_plan().length

    def test_the_totals_count_inserts_apart_from_the_shots(self) -> None:
        plan = insert_plan(skipped=(skipped_shot(), skipped_insert()))

        totals = plan.totals

        assert (totals.placed, totals.gaps, totals.skipped) == (1, 1, 1)
        assert (totals.inserts, totals.inserts_skipped) == (1, 1)
        assert (totals.frames, totals.seconds) == (192, 8.0)

    def test_an_insert_may_end_exactly_at_the_end_of_the_pictures(self) -> None:
        plan = insert_plan(inserts=(insert_placement(start_frame=144),))

        assert plan.inserts[0].end_frame == plan.length

    def test_an_insert_one_frame_past_the_end_is_refused(self) -> None:
        with pytest.raises(ValueError, match="insert 'i01' ends at frame 193, after the pictures"):
            insert_plan(inserts=(insert_placement(start_frame=145),))

    def test_an_insert_may_start_at_frame_zero(self) -> None:
        assert insert_plan(inserts=(insert_placement(start_frame=0),)).inserts[0].start_frame == 0

    def test_inserts_that_overlap_are_on_different_tracks(self) -> None:
        later = insert_placement(shot_id="i02", track=3, start_frame=48, media_key="shot:i02")
        plan = insert_plan(
            media=(picture_file(), sound_file(), insert_file(), insert_file(key="shot:i02")),
            inserts=(insert_placement(), later),
        )

        assert [insert.track for insert in plan.inserts] == [2, 3]

    def test_inserts_on_one_track_may_not_overlap(self) -> None:
        second = insert_placement(shot_id="i02", start_frame=48, media_key="shot:i02")
        with pytest.raises(ValueError, match="insert 'i02' overlaps another insert on V2"):
            insert_plan(
                media=(picture_file(), sound_file(), insert_file(), insert_file(key="shot:i02")),
                inserts=(insert_placement(), second),
            )

    def test_inserts_on_one_track_may_follow_each_other_without_a_gap(self) -> None:
        second = insert_placement(shot_id="i02", start_frame=72, media_key="shot:i02")
        plan = insert_plan(
            media=(picture_file(), sound_file(), insert_file(), insert_file(key="shot:i02")),
            inserts=(insert_placement(), second),
        )

        assert len(plan.inserts) == 2

    def test_inserts_go_by_start(self) -> None:
        first = insert_placement(start_frame=60)
        second = insert_placement(shot_id="i02", track=3, start_frame=10, media_key="shot:i02")
        with pytest.raises(ValueError, match="insert 'i02' is out of order: inserts go by start"):
            insert_plan(
                media=(picture_file(), sound_file(), insert_file(), insert_file(key="shot:i02")),
                inserts=(first, second),
            )

    def test_an_insert_reads_a_file_the_plan_lists(self) -> None:
        with pytest.raises(ValueError, match="insert 'i01' names 'shot:i01', which media does not"):
            insert_plan(media=(picture_file(), sound_file()))

    def test_an_insert_cannot_read_past_the_frames_of_its_file(self) -> None:
        with pytest.raises(ValueError, match="insert 'i01' reads up to frame 48 of 'shot:i01'"):
            insert_plan(media=(picture_file(), sound_file(), insert_file(frames=40)))

    def test_a_shot_is_a_segment_or_an_insert_and_not_both(self) -> None:
        with pytest.raises(ValueError, match="shot 's01' is both a segment and an insert"):
            insert_plan(inserts=(insert_placement(shot_id="s01"),))

    def test_an_insert_placed_cannot_also_be_left_out(self) -> None:
        with pytest.raises(ValueError, match="insert 'i01' is placed and also skipped"):
            insert_plan(skipped=(skipped_insert(shot_id="i01"),))

    def test_an_insert_appears_once(self) -> None:
        with pytest.raises(ValueError, match="insert 'i01' appears twice"):
            insert_plan(inserts=(insert_placement(), insert_placement(track=3)))


class TestSoundOfInserts:
    def test_an_add_insert_whose_file_has_sound_names_a_lane_for_it(self) -> None:
        added = insert_placement(sound="add", sound_track=3)

        plan = insert_plan(audio_tracks=(music_track(), insert_lane()), inserts=(added,))

        assert plan.inserts[0].sound_track == 3

    def test_an_add_insert_whose_file_has_sound_must_say_where_it_goes(self) -> None:
        with pytest.raises(ValueError, match="is add and its file has sound, so sound_track must"):
            insert_plan(inserts=(insert_placement(sound="add"),))

    def test_an_add_insert_whose_file_has_none_places_nothing(self) -> None:
        silent = insert_file(has_audio=False, audio_codec=None, audio_rate=None)

        plan = insert_plan(
            media=(picture_file(), sound_file(), silent), inserts=(insert_placement(sound="add"),)
        )

        assert plan.inserts[0].sound_track is None

    def test_a_silent_file_cannot_be_given_a_lane(self) -> None:
        silent = insert_file(has_audio=False, audio_codec=None, audio_rate=None)
        with pytest.raises(ValueError, match="its file lacks sound, so sound_track must be null"):
            insert_plan(
                media=(picture_file(), sound_file(), silent),
                audio_tracks=(music_track(), insert_lane()),
                inserts=(insert_placement(sound="add", sound_track=3),),
            )

    @pytest.mark.parametrize("mode", ["add", "duck"])
    @pytest.mark.parametrize("track", [2, 7])
    def test_the_lane_is_a_listed_track_of_the_insert_kind(self, mode: str, track: int) -> None:
        with pytest.raises(ValueError, match=f"A{track}, which is not a listed insert lane"):
            insert_plan(inserts=(insert_placement(sound=mode, sound_track=track),))

    def test_two_sounds_may_not_overlap_on_one_lane(self) -> None:
        first = insert_placement(sound="add", sound_track=3)
        second = insert_placement(
            shot_id="i02", media_key="shot:i02", track=3, start_frame=48, sound="add", sound_track=3
        )
        with pytest.raises(ValueError, match="insert 'i02' overlaps another insert sound on A3"):
            insert_plan(
                media=(picture_file(), sound_file(), insert_file(), insert_file(key="shot:i02")),
                audio_tracks=(music_track(), insert_lane()),
                inserts=(first, second),
            )

    def test_an_own_insert_with_sound_puts_it_on_a1(self) -> None:
        plan = insert_plan(inserts=(insert_placement(sound="own", sound_track=1),))

        assert plan.inserts[0].sound_track == 1

    def test_an_insert_that_is_under_may_have_a_file_with_sound(self) -> None:
        assert insert_plan().inserts[0].sound == "under"

    def test_a_stem_cannot_sit_on_an_insert_lane(self) -> None:
        with pytest.raises(ValueError, match="stem 'bed' is a music on a insert track"):
            insert_plan(audio_tracks=(insert_lane(index=2),), stems=(bed_stem(),))

    def test_an_insert_lane_is_a_track_of_a_kind_like_any(self) -> None:
        plan = insert_plan(audio_tracks=(music_track(), insert_lane()))

        assert [(track.index, track.kind, track.lane) for track in plan.audio_tracks] == [
            (2, "music", 0),
            (3, "insert", 0),
        ]


class TestInsertsInTheJson:
    def test_a_plan_of_version_2_needs_its_inserts_key(self) -> None:
        document = without(plan_document(), "/inserts")

        with pytest.raises(PlanFormatError, match="the plan lacks 'inserts'"):
            ConformPlan.from_json(text_of(document))

    def test_a_plan_of_version_1_may_not_have_it(self) -> None:
        document = plan_document(conform_plan_version=1)

        with pytest.raises(PlanFormatError, match="the plan has unknown 'inserts'"):
            ConformPlan.from_json(text_of(document))

    def test_an_insert_that_the_totals_do_not_count_is_refused(self) -> None:
        document = json.loads(insert_plan().to_json())
        document["totals"]["inserts"] = 0

        with pytest.raises(PlanFormatError, match=r"/totals say .* the segments add up to"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize(
        ("pointer", "value", "message"),
        [
            ("/inserts/0/track", 1, "/inserts/0: track must be 2 or more"),
            ("/inserts/0/sound", "mute", "/inserts/0: sound must be one of under, add, own"),
            ("/inserts/0/frames", 47, "/inserts/0: insert 'i01' lasts 47 frames but reads 48"),
            ("/inserts/0/extra", 1, "/inserts/0 has unknown 'extra'"),
            ("/skipped/1/reason", "anchor_skipped", "/skipped/1: reason must be one of"),
        ],
    )
    def test_a_value_an_insert_cannot_hold_is_refused_at_its_place(
        self, pointer: str, value: object, message: str
    ) -> None:
        document = json.loads(
            insert_plan(
                skipped=(skipped_shot(), skipped_insert()),
            ).to_json()
        )
        document = edited(document, pointer, value)
        if pointer == "/skipped/1/reason":
            document = edited(document, "/skipped/1/insert", False)

        with pytest.raises(PlanFormatError, match=message):
            ConformPlan.from_json(text_of(document))
