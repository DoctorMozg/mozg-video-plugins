"""SHT-055: a take made against the sound of its anchor lies inside the anchor, keeps that sound in
time in every window, follows a sound the anchor plays, and goes out in a request that can carry it.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.package_base_sync import base_sync
from export_docs import LIP_SYNC, as_footage
from fixtures_package import MakeSubject
from frame_docs import WITH_FRAME
from insert_docs import insert_of, synced_of, with_inserts
from issue_docs import one, paths, skipped
from package_docs import music_video, song_of

# harbour-morning plays four shots of 4 s: s02 plays from 4 s to 8 s. At 24 fps a frame is 1/24 s.
FRAME = 1 / 24
H3: Mapping[str, object] = {"brief.generator_profile": "h3-max@1"}
# The fisherman speaks to the camera in s02 on H3 Max, which sends the voice as target audio; with
# no plate a take goes to text-to-video, which takes a target audio.
SPEAKS: Mapping[str, object] = {**H3, **LIP_SYNC, "assets": []}


def judged(
    make_subject: MakeSubject,
    *inserts: Mapping[str, object],
    edits: Mapping[str, object] = SPEAKS,
    catalog: Catalog | None = None,
) -> list[Issue]:
    return base_sync(make_subject({**edits, **with_inserts(*inserts)}, catalog=catalog))


@pytest.fixture
def sounding(shipped_catalog: Catalog) -> Catalog:
    """H3 Max as a generator that makes sound with the picture and still takes a target audio."""
    return with_generator(shipped_catalog, "h3-max", speech_audio=True)


class TestATakeThatHolds:
    def test_a_mouth_that_follows_the_voice_of_its_anchor_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced_of()) == []

    @pytest.mark.parametrize(
        "at_s",
        [
            pytest.param(0, id="from the very start of the anchor"),
            pytest.param(2, id="up to the very end of the anchor"),
            pytest.param(2 + FRAME, id="one frame past the end of the anchor"),
        ],
    )
    def test_a_take_may_touch_both_edges_of_its_anchor(
        self, make_subject: MakeSubject, at_s: float
    ) -> None:
        assert judged(make_subject, synced_of(at_s=at_s)) == []

    def test_a_take_may_be_as_long_as_the_anchor(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, synced_of(at_s=0, take_s=4, out_s=4, planned_s=4)) == []

    def test_a_window_that_plays_in_time_with_the_take_holds(
        self, make_subject: MakeSubject
    ) -> None:
        window = insert_of("s02", 2.5, take_from="i1", in_s=1.5, out_s=2, planned_s=0.5)

        assert judged(make_subject, synced_of(), window) == []

    def test_a_shot_on_a_first_frame_holds_with_its_plates_kept(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, **LIP_SYNC, **WITH_FRAME}

        assert judged(make_subject, synced_of(first_frame="frame-1"), edits=edits) == []

    def test_a_package_with_no_such_take_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: base_sync(make_subject(SPEAKS)))

        assert reason == "no shot of the package is made against the sound of its anchor"


class TestATakeThatLeavesItsAnchor:
    def test_a_take_that_runs_past_the_end_of_the_anchor_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced_of(at_s=3)))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "shots[2].base_sync",
            "The take of shot i1 would run from 7 s to 9 s, and its anchor s02 plays from 4 s to "
            "8 s; a take made against the sound of its anchor cannot leave it.",
            FixKind.CREATIVE,
        )
        assert (
            issue.suggested_fix
            == "Start the insert between 0 s and 2 s after the start of s02, with at_s."
        )

    def test_a_take_that_starts_before_the_anchor_because_of_its_window_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced_of(at_s=0, in_s=1, out_s=2.5)))

        assert issue.message.startswith("The take of shot i1 would run from 3 s to 5 s")
        assert (issue.suggested_fix or "").startswith("Start the insert between 1 s and 3 s")

    def test_a_take_longer_than_the_anchor_is_told_how_long_it_may_be(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced_of(at_s=0, take_s=6, out_s=4, planned_s=4)))

        assert issue.suggested_fix == (
            "Ask a take of 4 s or less with take_s, as long as s02 plays."
        )

    def test_two_frames_past_the_end_are_too_many(self, make_subject: MakeSubject) -> None:
        assert paths(judged(make_subject, synced_of(at_s=2 + 2 * FRAME))) == ["shots[2].base_sync"]


class TestTheWindowsOfATake:
    def test_a_window_that_plays_off_the_take_is_found_at_its_in_point(
        self, make_subject: MakeSubject
    ) -> None:
        window = insert_of("s02", 3, take_from="i1", in_s=1.5, out_s=2, planned_s=0.5)

        issue = one(judged(make_subject, synced_of(), window))

        assert (issue.path, issue.message) == (
            "shots[3].in_s",
            "Shot i2 shows the take of i1 from 1.5 s, so it must play at 6.5 s to keep the sound "
            "of its anchor in time, but it plays at 7 s.",
        )

    def test_every_window_is_held_to_the_take(self, make_subject: MakeSubject) -> None:
        early = insert_of("s02", 2.5, take_from="i1", in_s=1.5, out_s=2, planned_s=0.5)
        late = insert_of("s02", 3, take_from="i1", in_s=1.5, out_s=2, planned_s=0.5)

        assert paths(judged(make_subject, synced_of(), early, late)) == ["shots[4].in_s"]


class TestNoInsert:
    def test_a_shot_on_the_main_line_has_no_anchor_to_follow(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SPEAKS, "shots[3].base_sync": True}

        issue = one(base_sync(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "shots[3].base_sync",
            "Shot s04 is made against the sound of its anchor, and it has no anchor: only an "
            "insert has one.",
        )

    def test_an_insert_with_no_place_is_left_to_the_form_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced_of(anchor="s77")) == []


class TestTheSoundOfTheAnchor:
    def test_the_voice_a_take_was_made_against_is_followed(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, synced_of()) == []

    def test_the_sound_of_a_video_that_makes_its_own_is_followed(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        edits = {**H3, "assets": []}

        assert judged(make_subject, synced_of(), edits=edits, catalog=sounding) == []

    def test_a_video_written_without_sound_is_not(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        edits = {**H3, "assets": [], "shots[1].audio_content": "none"}

        issue = one(judged(make_subject, synced_of(), edits=edits, catalog=sounding))

        assert issue.message == (
            "Shot i1 is made against the sound of its anchor s02, which plays no sound of its "
            "own to follow: its video is written without sound, or the generator h3-max makes "
            "none."
        )

    def test_a_generator_that_makes_no_sound_leaves_an_ambience_shot_silent(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, "assets": []}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert issue.path == "shots[2].base_sync"
        assert (issue.suggested_fix or "").startswith("Anchor the insert to a shot that plays")

    def test_the_sound_of_a_footage_clip_is_followed(self, make_subject: MakeSubject) -> None:
        edits = {**H3, **as_footage(1), "assets": []}

        assert judged(make_subject, synced_of(), edits=edits) == []

    def test_a_clip_with_no_sound_is_not(self, make_subject: MakeSubject) -> None:
        edits = {
            **H3,
            **as_footage(1),
            "assets": [],
            "footage[0].has_audio": False,
        }

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert "is cut from the clip A001_C001, which has no sound" in issue.message

    @pytest.mark.parametrize("origin", ["still", "title"])
    def test_a_still_or_a_title_plays_no_sound(
        self, make_subject: MakeSubject, origin: str
    ) -> None:
        edits = {**H3, "assets": [], "shots[1].origin": origin}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert issue.message.endswith(f"which is a {origin} shot, which plays no sound.")

    def test_in_a_music_video_the_song_is_what_plays_and_the_fix_names_song_sync(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SPEAKS, **music_video(song_of(16))}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert issue.suggested_fix == (
            "Use song_sync on the insert, so that it follows the song and not the anchor."
        )

    def test_an_anchor_made_against_the_song_plays_the_song_whatever_the_family(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SPEAKS, "shots[1].song_sync": True}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert issue.message.endswith(
            "which plays the song, which a take is made against with song_sync."
        )

    def test_two_voice_lines_leave_nothing_single_to_follow(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **SPEAKS,
            "narration": lambda old: [*old, {**old[0], "id": "narration_s02"}],
        }

        assert paths(judged(make_subject, synced_of(), edits=edits)) == ["shots[2].base_sync"]

    def test_the_anchor_that_reuses_a_take_follows_the_sound_of_the_owner(
        self, make_subject: MakeSubject
    ) -> None:
        reused = {"shots[3].take_from": "s02", "shots[3].in_s": 0, "shots[3].out_s": 4}
        stripped = dict.fromkeys(
            f"shots[3].{field}" for field in ("camera", "action", "staging", "start_state")
        )

        assert (
            judged(make_subject, synced_of(anchor="s04"), edits={**SPEAKS, **reused, **stripped})
            == []
        )


class TestTheRequestThatCarriesTheSound:
    def test_a_generator_with_no_target_audio_is_told_it_takes_no_sound(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LIP_SYNC, "assets": []}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[2].base_sync",
            "Shot i1 is made against the sound of its anchor, and seedance-2.5 takes no sound in "
            "its text-to-video request.",
            "shots[2].base_sync is true; the request row of seedance-2.5 names no target audio "
            "field for bytedance/seedance-2.5/text-to-video",
        )
        assert "h3-max@1" in (issue.suggested_fix or "")

    def test_a_take_with_plates_goes_to_the_endpoint_that_takes_no_sound(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, **LIP_SYNC}

        issue = one(judged(make_subject, synced_of(), edits=edits))

        assert issue.message.endswith("takes no sound in its reference-to-video request.")

    def test_a_take_shorter_than_the_least_the_generator_takes_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced_of(take_s=1, out_s=1, planned_s=1)))

        assert (issue.message, issue.suggested_fix) == (
            "The take of shot i1 lasts 1 s, and h3-max takes a target audio of 2 s at least.",
            "Ask a take of 2 s or more with take_s, and show the part you need with in_s and "
            "out_s.",
        )

    def test_a_take_as_long_as_the_least_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, synced_of(take_s=2)) == []


class TestTheOrderOfTheRequests:
    def test_an_insert_that_follows_the_video_of_a_shot_made_after_it_is_found(
        self, make_subject: MakeSubject, sounding: Catalog
    ) -> None:
        def before_its_anchor(old: list[dict[str, object]]) -> list[dict[str, object]]:
            shots = with_inserts(synced_of())["shots"](old)  # type: ignore[operator]
            insert = next(each for each in shots if each["id"] == "i1")
            anchor = next(each for each in shots if each["id"] == "s02")
            insert["order"], anchor["order"] = anchor["order"], insert["order"]
            return list(shots)

        edits = {**H3, "assets": [], "shots": before_its_anchor}

        issue = one(base_sync(make_subject(edits, catalog=sounding)))

        assert (issue.path, issue.fix_kind) == ("shots[2].order", FixKind.CREATIVE)
        assert issue.suggested_fix == "Give the insert an order after s02."

    def test_a_voice_has_no_such_order_since_the_speech_is_made_first(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced_of()) == []
