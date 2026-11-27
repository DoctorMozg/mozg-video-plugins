"""Handles in the generation plan: each video request asks for the seconds a shot plays plus a
head and a tail to trim from, and says which part it plans to use."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from catalog_edits import with_generator
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.export_handles import HandleLayout
from dramakit.export_model import Export
from dramakit.package_takes import Handles
from export_docs import (
    LIP_SYNC,
    Json,
    MakeSubject,
    manifest_of,
    plan_of,
    problem_lines,
    request,
    section,
)
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET, WITH_FRAME
from insert_docs import insert_of, with_inserts
from package_docs import music_video, song_of
from take_docs import reuse_of, windowed

SEEDANCE = "seedance-2.5"
H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p", "assets": []}
H3_SONG: Json = {**music_video(song_of(16)), **H3}


def window_of(plan: Export, shot_id: str) -> object:
    return request(plan, shot_id)["expect"].get("window")


def asked(plan: Export, shot_id: str) -> object:
    return request(plan, shot_id)["expect"]["duration_s"]


class TestWhatAShotIsAsked:
    def test_a_shot_of_3_s_asks_5_s_and_plans_to_use_the_middle_3(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        short = with_generator(shipped_catalog, SEEDANCE, clip_window=Band(2, 30))

        plan = plan_of(make_subject, {"shots[0].planned_s": 3}, catalog=short)

        assert problem_lines(plan) == []
        assert request(plan, "s01")["input"]["duration"] == "5"
        assert asked(plan, "s01") == 5
        assert window_of(plan, "s01") == {"in_s": 1, "out_s": 4}

    def test_the_handle_is_the_row_of_the_profile(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        wide = with_generator(shipped_catalog, SEEDANCE, handle_s=2)

        plan = plan_of(make_subject, catalog=wide)

        assert asked(plan, "s01") == 8
        assert window_of(plan, "s01") == {"in_s": 2, "out_s": 6}

    def test_a_profile_with_no_handle_asks_the_seconds_played_and_states_no_window(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        bare = with_generator(shipped_catalog, SEEDANCE, handle_s=0)

        plan = plan_of(make_subject, catalog=bare)

        assert (asked(plan, "s01"), window_of(plan, "s01")) == (4, None)

    @pytest.mark.parametrize(
        ("planned", "handle", "asked_s", "window"),
        [
            (30, 1, 30, None),
            (29, 1, 30, {"in_s": 0, "out_s": 29}),
            (28, 1, 30, {"in_s": 1, "out_s": 29}),
            (27, 2, 30, {"in_s": 1, "out_s": 28}),
        ],
    )
    def test_the_handles_shrink_to_the_clip_maximum_and_the_tail_is_kept_longer(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        planned: int,
        handle: int,
        asked_s: int,
        window: dict[str, int] | None,
    ) -> None:
        catalog = with_generator(shipped_catalog, SEEDANCE, handle_s=handle)

        plan = plan_of(make_subject, {"shots[0].planned_s": planned}, catalog=catalog)

        assert (asked(plan, "s01"), window_of(plan, "s01")) == (asked_s, window)


class TestWhatStaysPinned:
    @pytest.mark.parametrize(
        ("changes", "asked_s", "window"),
        [
            ({"take_s": 6}, 6, {"in_s": 0, "out_s": 4}),
            ({"in_s": 0}, 4, None),
            ({"out_s": 4}, 4, None),
        ],
    )
    def test_any_one_member_of_a_window_keeps_the_window_of_the_shot(
        self,
        make_subject: MakeSubject,
        changes: Json,
        asked_s: int,
        window: dict[str, int] | None,
    ) -> None:
        plan = plan_of(make_subject, {"shots": shots_made(changes, {})})

        assert problem_lines(plan) == []
        assert (asked(plan, "s01"), window_of(plan, "s01")) == (asked_s, window)

    def test_a_shot_of_part_seconds_is_asked_its_seconds_with_no_handle(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # The length is refused for its own sake; the handles must not hide that refusal.
        plan = plan_of(make_subject, {"shots[0].planned_s": 4.5})

        assert problem_lines(plan) == [
            "shots[0].planned_s: 4.5 s is not whole seconds, and a generator is asked for whole "
            "seconds"
        ]

    def test_a_package_whose_generator_cannot_be_read_gets_no_window_in_its_manifest(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(make_subject, {"brief.generator_profile": "nowhere@1"})

        assert all("in_s" not in each for each in section(manifest, "shots"))

    def test_a_shot_that_sets_a_window_keeps_it(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {"shots": shots_made(windowed(0, 4, take_s=8), {})})

        assert request(plan, "s01")["input"]["duration"] == "8"
        assert window_of(plan, "s01") == {"in_s": 0, "out_s": 4}

    def test_a_shot_that_continues_another_asks_no_head_and_the_one_it_continues_no_tail(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject)

        # s03 continues from s02 in the example package.
        assert (asked(plan, "s02"), window_of(plan, "s02")) == (5, {"in_s": 1, "out_s": 5})
        assert (asked(plan, "s03"), window_of(plan, "s03")) == (5, {"in_s": 0, "out_s": 4})

    def test_a_shot_that_opens_on_a_picture_asks_no_head(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**WITH_FRAME, "shots[0].first_frame": "frame-1"})

        assert (asked(plan, "s01"), window_of(plan, "s01")) == (5, {"in_s": 0, "out_s": 4})

    def test_a_shot_that_opens_and_ends_on_a_picture_asks_for_no_handle_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        frames = {
            "assets": lambda old: [*old, {**FRAME_ASSET}, {**LAST_FRAME_ASSET}],
            "shots[0].first_frame": "frame-1",
            "shots[0].last_frame": "frame-2",
        }

        plan = plan_of(make_subject, frames)

        assert problem_lines(plan) == []
        assert (asked(plan, "s01"), window_of(plan, "s01")) == (4, None)

    def test_a_lip_sync_shot_on_a_voice_file_asks_no_handle_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        talking = {
            **LIP_SYNC,
            **H3,
            "narration[0].shot_id": "s04",
            "shots[1].audio_content": "ambience",
            "shots[3].audio_content": "speech_lipsync",
        }

        plan = plan_of(make_subject, talking)

        assert problem_lines(plan) == []
        sent = request(plan, "s04")
        assert sent["input"]["target_audio_url"] == "@ref:narration_s01"
        assert (asked(plan, "s04"), window_of(plan, "s04")) == (4, None)

    def test_a_lip_sync_shot_that_speaks_in_its_prompt_asks_a_tail_but_no_head(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        speaking = with_generator(shipped_catalog, "h3-max", speech_audio=True)
        talking = {
            **LIP_SYNC,
            **H3,
            "narration[0].shot_id": "s04",
            "shots[1].audio_content": "ambience",
            "shots[3].audio_content": "speech_lipsync",
        }

        plan = plan_of(make_subject, talking, catalog=speaking)

        assert problem_lines(plan) == []
        assert (asked(plan, "s04"), window_of(plan, "s04")) == (5, {"in_s": 0, "out_s": 4})


class TestWhatASyncedTakeSends:
    def slice_of(self, make_subject: MakeSubject, *shots: Json) -> tuple[object, object, object]:
        plan = plan_of(make_subject, {**H3_SONG, "shots": shots_made(*shots)})
        sent = request(plan, "s02")
        return sent["input"]["target_audio_url"], asked(plan, "s02"), window_of(plan, "s02")

    def test_the_window_moves_the_slice_of_the_song_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        marker, length, window = self.slice_of(make_subject, {}, {"song_sync": True})

        assert marker.endswith(":3:9")  # type: ignore[attr-defined]
        assert (length, window) == (6, {"in_s": 1, "out_s": 5})

    def test_a_take_at_the_start_of_the_song_asks_no_head_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**H3_SONG, "shots": shots_made({"song_sync": True}, {})})

        sent = request(plan, "s01")
        assert sent["input"]["target_audio_url"].endswith(":0:5")
        assert (asked(plan, "s01"), window_of(plan, "s01")) == (5, {"in_s": 0, "out_s": 4})

    def test_a_take_that_ends_with_the_song_asks_no_tail_after_it(
        self, make_subject: MakeSubject
    ) -> None:
        marker, length, window = self.slice_of(make_subject, {"planned_s": 12}, {"song_sync": True})

        assert marker.endswith(":11:16")  # type: ignore[attr-defined]
        assert (length, window) == (5, {"in_s": 1, "out_s": 5})


class TestWhatCannotBeTold:
    def test_an_insert_with_no_anchor_is_still_asked_its_seconds_with_no_handle(
        self, make_subject: MakeSubject
    ) -> None:
        lost = insert_of("nowhere", 1, planned_s=4)

        plan = plan_of(make_subject, with_inserts(lost))

        assert (asked(plan, "i1"), window_of(plan, "i1")) == (4, None)


class TestWhatAnInsertFollows:
    def plan(self, make_subject: MakeSubject, **more: object) -> Export:
        insert = insert_of("s02", 1, base_sync=True, audio_content="none", **more)
        return plan_of(make_subject, {**LIP_SYNC, **H3, **with_inserts(insert)})

    def test_the_slice_of_the_sound_under_the_anchor_starts_a_head_before_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        plan = self.plan(make_subject)

        assert problem_lines(plan) == []
        sent = request(plan, "i1")
        assert sent["input"]["target_audio_url"] == "@part:narration_s01:0:4"
        assert (asked(plan, "i1"), window_of(plan, "i1")) == (4, {"in_s": 1, "out_s": 3})

    def test_an_insert_at_the_start_of_the_sound_asks_no_head_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        insert = insert_of("s02", 0, base_sync=True, audio_content="none")
        plan = plan_of(make_subject, {**LIP_SYNC, **H3, **with_inserts(insert)})

        assert request(plan, "i1")["input"]["target_audio_url"] == "@part:narration_s01:0:3"
        assert (asked(plan, "i1"), window_of(plan, "i1")) == (3, {"in_s": 0, "out_s": 2})

    def test_an_insert_that_ends_with_the_video_it_follows_asks_no_tail_after_it(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        sounding = with_generator(shipped_catalog, "h3-max", speech_audio=True)
        insert = insert_of("s02", 2, base_sync=True, audio_content="none")

        plan = plan_of(make_subject, {**H3, **with_inserts(insert)}, catalog=sounding)

        assert problem_lines(plan) == []
        assert request(plan, "i1")["input"]["target_audio_url"] == "@part:s02:2:5"
        assert (asked(plan, "i1"), window_of(plan, "i1")) == (3, {"in_s": 1, "out_s": 3})

    def test_an_insert_that_sets_its_window_keeps_it_and_its_slice(
        self, make_subject: MakeSubject
    ) -> None:
        plan = self.plan(make_subject, take_s=2, in_s=0, out_s=2)

        assert request(plan, "i1")["input"]["target_audio_url"] == "@part:narration_s01:1:3"
        assert (asked(plan, "i1"), window_of(plan, "i1")) == (2, None)


class TestTheLayoutAtTheEdges:
    def layout(self, make_subject: MakeSubject, edits: Json, shot_id: str) -> Handles:
        subject = make_subject(edits)
        shot = subject.package.shot(shot_id)
        assert shot is not None
        return HandleLayout(subject).of(shot)

    def test_a_take_that_runs_past_the_end_of_the_song_asks_no_tail_and_not_a_negative_one(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **music_video(song_of(15)),
            **H3,
            "shots": shots_made({"planned_s": 12}, {"song_sync": True}),
        }

        assert self.layout(make_subject, edits, "s02") == Handles(1, 0)

    def test_a_song_of_part_seconds_leaves_room_for_the_whole_seconds_only(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **music_video(song_of(17.5)),
            **H3,
            "shots": shots_made({"planned_s": 12}, {"song_sync": True}),
        }

        assert self.layout(make_subject, edits, "s02") == Handles(1, 1)

    def test_a_shot_made_against_a_sound_that_is_no_insert_asks_no_handle(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, "shots[1].base_sync": True, "shots[1].audio_content": "none"}

        assert self.layout(make_subject, edits, "s02") == Handles(0, 0)

    def test_a_shot_that_a_window_of_another_shot_shows_asks_no_handle(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_made({"planned_s": 8}, reuse_of("s01", 2, 6))

        assert self.layout(make_subject, {"shots": shots}, "s01") == Handles(0, 0)

    def test_a_shot_of_part_seconds_asks_no_handle(self, make_subject: MakeSubject) -> None:
        assert self.layout(make_subject, {"shots[0].planned_s": 4.5}, "s01") == Handles(0, 0)

    def test_a_shot_made_against_a_song_the_brief_lacks_asks_no_handle(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, "shots": shots_made({}, {"song_sync": True})}

        assert self.layout(make_subject, edits, "s02") == Handles(0, 0)
