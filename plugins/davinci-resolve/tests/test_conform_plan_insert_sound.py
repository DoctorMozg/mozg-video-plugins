"""Planning the sound of inserts: under, add and duck on lanes after the stems, own on A1."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, film, finding_codes, finding_of, video_facts
from dvrkit.conform_describe import describe_plan
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import InsertPlacement
from dvrkit.probe import MediaFacts


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def sound_inserts(
    rig: Rig, *inserts: dict[str, object], stems: list[dict[str, object]] | None = None
) -> ConformPlan:
    """Shots a and b of 4 s each with the inserts over them, and stems if given."""
    shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2), *inserts]
    return film(rig, stems or [], shots=shots)


def insert_of(plan: ConformPlan, shot_id: str) -> InsertPlacement:
    return next(insert for insert in plan.inserts if insert.shot_id == shot_id)


def lanes(plan: ConformPlan) -> list[tuple[int, str, int]]:
    return [(track.index, track.kind, track.lane) for track in plan.audio_tracks]


def silent_clip(rig: Rig, name: str, frames: int = 25) -> MediaFacts:
    return video_facts(rig.path(f"{name}.mov"), frames, sound=False)


class TestUnder:
    def test_the_sound_of_an_insert_that_is_under_is_not_placed(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound="under"))

        assert (insert_of(plan, "i").sound, insert_of(plan, "i").sound_track) == ("under", None)
        assert lanes(plan) == []


class TestAdd:
    def test_an_insert_that_adds_its_sound_takes_a_lane_after_the_stems(self, rig: Rig) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="add"),
            stems=[rig.ok_stem("v"), rig.ok_stem("m", kind="music")],
        )

        assert lanes(plan) == [(2, "voice", 0), (3, "music", 0), (4, "insert", 0)]
        assert insert_of(plan, "i").sound_track == 4

    def test_without_stems_the_first_lane_is_a2(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound="add"))

        assert lanes(plan) == [(2, "insert", 0)]
        assert insert_of(plan, "i").sound_track == 2

    def test_adding_inserts_that_overlap_take_a_lane_each_the_lowest_free_first(
        self, rig: Rig
    ) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="add"),
            rig.ok_insert("j", 4, "a", 0.5, insert_sound="add"),
            rig.ok_insert("k", 5, "a", 1, insert_sound="add"),
        )

        assert [insert_of(plan, name).sound_track for name in "ijk"] == [2, 3, 2]
        assert lanes(plan) == [(2, "insert", 0), (3, "insert", 1)]

    def test_adding_inserts_that_do_not_overlap_share_a_lane(self, rig: Rig) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="add"),
            rig.ok_insert("j", 4, "b", 0, insert_sound="add"),
        )

        assert lanes(plan) == [(2, "insert", 0)]

    def test_an_insert_that_is_under_does_not_take_the_lane_of_one_that_adds(
        self, rig: Rig
    ) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="under"),
            rig.ok_insert("j", 4, "a", 0.5, insert_sound="add"),
        )

        assert lanes(plan) == [(2, "insert", 0)]

    def test_an_adding_insert_whose_file_has_no_sound_places_none_and_warns(self, rig: Rig) -> None:
        mute = rig.ok_insert("i", 3, "a", 0, insert_sound="add", clip=silent_clip(rig, "i"))

        plan = sound_inserts(rig, mute)

        assert insert_of(plan, "i").sound_track is None
        assert lanes(plan) == []
        assert finding_of(plan, "insert_no_sound").level == "warn"
        assert not plan.blocked


class TestAddOverSound:
    def test_an_adding_insert_over_a_take_that_plays_its_sound_warns(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound="add"))

        found = finding_of(plan, "add_over_sound")

        assert (found.level, found.path, found.message) == (
            "warn",
            "/shots/2",
            "insert i adds its sound over the sound of a, which plays on: both are heard "
            "(own plays the insert instead)",
        )

    def test_every_sounding_take_under_it_is_named_in_order(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 3.5, insert_sound="add"))

        assert "over the sound of a, b, which" in finding_of(plan, "add_over_sound").message

    @pytest.mark.parametrize(
        ("sound", "take_sound"), [(False, "all"), (True, "none")], ids=["no-sound", "muted"]
    )
    def test_a_take_whose_sound_is_absent_or_muted_leaves_it_alone(
        self, rig: Rig, sound: bool, take_sound: str
    ) -> None:
        clip = video_facts(rig.path("a.mov"), 97, sound=sound)
        shots = [rig.ok_shot("a", 1, clip=clip), rig.ok_insert("i", 2, "a", 0, insert_sound="add")]

        plan = film(rig, shots=shots, take_sound=take_sound)

        assert "add_over_sound" not in finding_codes(plan)

    @pytest.mark.parametrize("mode", ["under", "own", "duck"])
    def test_other_modes_never_warn_of_it(self, rig: Rig, mode: str) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound=mode))

        assert "add_over_sound" not in finding_codes(plan)

    def test_an_adding_insert_without_sound_only_says_it_adds_none(self, rig: Rig) -> None:
        mute = rig.ok_insert("i", 3, "a", 0, insert_sound="add", clip=silent_clip(rig, "i"))

        codes = finding_codes(sound_inserts(rig, mute))

        assert ("insert_no_sound" in codes, "add_over_sound" in codes) == (True, False)


class TestOwn:
    def test_an_insert_that_plays_instead_puts_its_sound_on_a1(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound="own"))

        assert (insert_of(plan, "i").sound, insert_of(plan, "i").sound_track) == ("own", 1)
        assert lanes(plan) == []

    def test_an_own_insert_whose_file_has_no_sound_leaves_a_silent_gap_and_warns(
        self, rig: Rig
    ) -> None:
        mute = rig.ok_insert("i", 3, "a", 0, insert_sound="own", clip=silent_clip(rig, "i"))

        plan = sound_inserts(rig, mute)

        assert (insert_of(plan, "i").sound, insert_of(plan, "i").sound_track) == ("own", None)
        assert "the gap stays silent" in finding_of(plan, "insert_no_sound").message

    def test_own_inserts_that_overlap_are_both_kept(self, rig: Rig) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="own"),
            rig.ok_insert("j", 4, "a", 0.5, insert_sound="own"),
        )

        assert [insert_of(plan, name).sound_track for name in "ij"] == [1, 1]


class TestDuck:
    def test_a_ducking_insert_adds_its_sound_on_a_lane_after_the_stems(self, rig: Rig) -> None:
        plan = sound_inserts(
            rig, rig.ok_insert("i", 3, "a", 0, insert_sound="duck"), stems=[rig.ok_stem("m")]
        )

        assert (insert_of(plan, "i").sound, insert_of(plan, "i").sound_track) == ("duck", 3)
        assert lanes(plan) == [(2, "voice", 0), (3, "insert", 0)]

    def test_ducking_and_adding_inserts_that_overlap_take_a_lane_each(self, rig: Rig) -> None:
        plan = sound_inserts(
            rig,
            rig.ok_insert("i", 3, "a", 0, insert_sound="duck"),
            rig.ok_insert("j", 4, "a", 0.5, insert_sound="add"),
        )

        assert [insert_of(plan, name).sound_track for name in "ij"] == [2, 3]

    def test_a_ducking_insert_without_sound_adds_none_and_still_lowers_the_stems(
        self, rig: Rig
    ) -> None:
        mute = rig.ok_insert("i", 3, "a", 0, insert_sound="duck", clip=silent_clip(rig, "i"))

        plan = sound_inserts(rig, mute)

        assert (insert_of(plan, "i").sound_track, lanes(plan)) == (None, [])
        message = finding_of(plan, "insert_no_sound").message
        assert "the stems under it are to be lowered for its span all the same" in message
        assert insert_of(plan, "i").ducks_stems

    @pytest.mark.parametrize(
        ("mode", "ducks", "on_lane"),
        [("under", False, False), ("add", False, True), ("own", True, False), ("duck", True, True)],
    )
    def test_own_and_duck_lower_the_stems_and_add_and_duck_play_on_a_lane(
        self, rig: Rig, mode: str, ducks: bool, on_lane: bool
    ) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound=mode))

        assert (insert_of(plan, "i").ducks_stems, insert_of(plan, "i").on_lane) == (ducks, on_lane)

    @pytest.mark.parametrize(
        ("mode", "note"),
        [
            ("add", "its sound is added on A2\n"),
            ("duck", "on A2, stems under it to be lowered (carried, not applied)\n"),
            ("own", "instead of the sound under it, stems under it to be lowered (carried, not"),
        ],
    )
    def test_the_plan_page_says_where_the_stems_are_lowered(
        self, rig: Rig, mode: str, note: str
    ) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound=mode))

        assert note in describe_plan(plan)

    def test_the_lane_of_a_ducking_insert_lists_its_sound(self, rig: Rig) -> None:
        plan = sound_inserts(rig, rig.ok_insert("i", 3, "a", 0, insert_sound="duck"))

        assert "  A2  insert 1\n      i  00:00:00:00-" in describe_plan(plan)


class TestLipSync:
    """A voice may not run over a clip whose own speech is heard."""

    @staticmethod
    def talking(rig: Rig, mode: str) -> dict[str, object]:
        return rig.ok_insert("i", 3, "b", 0, insert_sound=mode, audio_content="speech_lipsync")

    @pytest.mark.parametrize("mode", ["add", "own", "duck"])
    def test_a_voice_over_a_lipsync_insert_that_plays_its_sound_blocks_the_plan(
        self, rig: Rig, mode: str
    ) -> None:
        voice = rig.ok_stem("v", offset_s=4, duration_s=0.5)

        plan = sound_inserts(rig, self.talking(rig, mode), stems=[voice])

        assert finding_of(plan, "voice_over_lipsync").path == "/stems/0"
        assert plan.blocked

    @pytest.mark.parametrize("mode", ["add", "own", "duck"])
    def test_a_voice_on_the_lipsync_insert_itself_blocks_the_plan(
        self, rig: Rig, mode: str
    ) -> None:
        voice = rig.ok_stem("v", shot_id="i", offset_s=0, duration_s=0.5)

        plan = sound_inserts(rig, self.talking(rig, mode), stems=[voice])

        assert "voice_over_lipsync" in finding_codes(plan, "fail")

    def test_a_voice_over_a_lipsync_insert_that_is_under_is_fine_as_its_speech_is_silent(
        self, rig: Rig
    ) -> None:
        voice = rig.ok_stem("v", offset_s=4, duration_s=0.5)

        plan = sound_inserts(rig, self.talking(rig, "under"), stems=[voice])

        assert "voice_over_lipsync" not in finding_codes(plan)

    def test_a_voice_after_the_lipsync_insert_ends_is_fine(self, rig: Rig) -> None:
        voice = rig.ok_stem("v", offset_s=5, duration_s=0.5)

        plan = sound_inserts(rig, self.talking(rig, "add"), stems=[voice])

        assert "voice_over_lipsync" not in finding_codes(plan)
