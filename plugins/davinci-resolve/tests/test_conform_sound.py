"""A1 of a plan: the sound of the pictures cut where an insert plays instead, apart when muted."""

from __future__ import annotations

from itertools import product

import pytest
from conform_model_docs import (
    insert_file,
    insert_lane,
    insert_placement,
    make_plan,
    picture_file,
    shot_segment,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_sound import SoundPiece, picture_sound
from dvrkit.conform_values import AudioTrack, InsertPlacement, MediaFile, Segment

Cut = tuple[str, int, int, int, int]
MUTE = {"has_audio": False, "audio_codec": None, "audio_rate": None}
MUTED_SHOT = shot_segment(frames=96, muted=True)


def own(
    shot_id: str, start: int, frames: int, track: int = 2, *, silent: bool = False
) -> dict[str, object]:
    return {
        "shot_id": shot_id,
        "start_frame": start,
        "frames": frames,
        "source_out": frames,
        "track": track,
        "sound": "own",
        "sound_track": None if silent else 1,
    }


def with_inserts(
    *inserts: dict[str, object],
    segments: tuple[Segment, ...] = (shot_segment(frames=96),),
    files: tuple[MediaFile, ...] = (picture_file(),),
    lanes: tuple[AudioTrack, ...] = (),
) -> ConformPlan:
    """The plan of `segments` with the inserts over them, each with a file of its own."""
    named = [{"media_key": f"shot:{fields['shot_id']}", **fields} for fields in inserts]
    placed = sorted(
        (InsertPlacement(**{**vars(insert_placement()), **fields}) for fields in named),
        key=lambda insert: (insert.start_frame, insert.track),
    )
    owned = tuple(
        insert_file(
            key=insert.media_key,
            frames=insert.frames + 1,
            **({} if insert.sound_track or insert.sound == "under" else MUTE),
        )
        for insert in placed
    )
    return make_plan(
        segments=segments,
        media=(*files, *owned),
        inserts=tuple(placed),
        skipped=(),
        stems=(),
        audio_tracks=lanes,
        captions=(),
        markers=(),
    )


def muted(plan: ConformPlan) -> list[tuple[str, int, bool]]:
    """(owner, start, muted) of every piece, in start order."""
    return [(piece.owner, piece.start_frame, piece.muted) for piece in picture_sound(plan).pieces]


def cuts(plan: ConformPlan) -> list[Cut]:
    """(owner, start, end, source_in, source_out) of every piece, in start order."""
    return [
        (piece.owner, piece.start_frame, piece.end_frame, piece.source_in, piece.source_out)
        for piece in picture_sound(plan).pieces
    ]


class TestNothingIsCut:
    def test_a_plan_without_inserts_keeps_every_picture_whole(self) -> None:
        assert picture_sound(make_plan()) == picture_sound(with_inserts())

    @pytest.mark.parametrize(("sound", "lane"), [("under", None), ("add", 3)])
    def test_inserts_that_do_not_play_instead_cut_nothing(
        self, sound: str, lane: int | None
    ) -> None:
        added = {"shot_id": "i01", "start_frame": 10, "sound": sound, "sound_track": lane}

        plan = with_inserts(added, lanes=(insert_lane(),) if lane else ())

        result = picture_sound(plan)

        assert (result.split, result.pieces) == (frozenset(), ())

    def test_a_picture_with_no_sound_is_never_split(self) -> None:
        silent = picture_file(has_audio=False, audio_codec=None, audio_rate=None)

        plan = with_inserts(own("i01", 10, 12), files=(silent,))

        result = picture_sound(plan)

        assert result.split == frozenset()
        assert [piece.owner for piece in result.pieces] == ["i01"]

    def test_a_gap_has_no_sound_to_cut(self) -> None:
        gap = Segment(
            kind="gap",
            shot_id="g",
            scene_id="sc1",
            start_frame=96,
            frames=24,
            reason="status_missing",
            wanted_fallback="black",
        )

        plan = with_inserts(own("i01", 100, 12), segments=(shot_segment(), gap))

        assert [piece.owner for piece in picture_sound(plan).pieces] == ["i01"]


class TestOneInsert:
    def test_an_insert_inside_a_shot_leaves_the_shot_a_piece_each_side(self) -> None:
        plan = with_inserts(own("i01", 30, 12))

        assert cuts(plan) == [
            ("s01", 0, 30, 0, 30),
            ("i01", 30, 42, 0, 12),
            ("s01", 42, 96, 42, 96),
        ]
        assert picture_sound(plan).split == frozenset({"s01"})

    def test_the_insert_at_the_start_leaves_one_piece_after_it(self) -> None:
        assert cuts(with_inserts(own("i01", 0, 12))) == [
            ("i01", 0, 12, 0, 12),
            ("s01", 12, 96, 12, 96),
        ]

    def test_the_insert_that_ends_with_the_shot_leaves_one_piece_before_it(self) -> None:
        assert cuts(with_inserts(own("i01", 84, 12))) == [
            ("s01", 0, 84, 0, 84),
            ("i01", 84, 96, 0, 12),
        ]

    def test_the_insert_that_covers_the_shot_leaves_no_piece_of_it(self) -> None:
        plan = with_inserts(own("i01", 0, 96))

        assert cuts(plan) == [("i01", 0, 96, 0, 96)]
        assert picture_sound(plan).split == frozenset({"s01"})

    def test_the_pieces_of_a_shot_keep_the_offsets_of_its_file_for_lip_sync(self) -> None:
        shifted = shot_segment(source_in=10, source_out=106)
        plan = with_inserts(
            own("i01", 30, 12), segments=(shifted,), files=(picture_file(frames=107),)
        )

        assert cuts(plan) == [
            ("s01", 0, 30, 10, 40),
            ("i01", 30, 42, 0, 12),
            ("s01", 42, 96, 52, 106),
        ]

    def test_an_insert_that_has_no_sound_still_cuts_and_places_none(self) -> None:
        plan = with_inserts(own("i01", 30, 12, silent=True))

        assert cuts(plan) == [("s01", 0, 30, 0, 30), ("s01", 42, 96, 42, 96)]


class TestAcrossAndAmong:
    SECOND = shot_segment(shot_id="s02", media_key="shot:s02", start_frame=96)

    def two_shots(self, *inserts: dict[str, object]) -> ConformPlan:
        files = (picture_file(), picture_file(key="shot:s02", path="/work/media/s02.mov"))
        return with_inserts(*inserts, segments=(shot_segment(), self.SECOND), files=files)

    def test_an_insert_across_a_cut_splits_both_shots(self) -> None:
        plan = self.two_shots(own("i01", 90, 12))

        assert cuts(plan) == [
            ("s01", 0, 90, 0, 90),
            ("i01", 90, 102, 0, 12),
            ("s02", 102, 192, 6, 96),
        ]
        assert picture_sound(plan).split == frozenset({"s01", "s02"})

    def test_a_shot_the_insert_does_not_reach_is_placed_whole(self) -> None:
        plan = self.two_shots(own("i01", 10, 12))

        assert picture_sound(plan).split == frozenset({"s01"})

    def test_of_two_overlapping_inserts_the_one_on_the_higher_track_wins_the_overlap(self) -> None:
        plan = with_inserts(own("i01", 30, 24, 2), own("i02", 42, 24, 3))

        assert cuts(plan) == [
            ("s01", 0, 30, 0, 30),
            ("i01", 30, 42, 0, 12),
            ("i02", 42, 66, 0, 24),
            ("s01", 66, 96, 66, 96),
        ]

    def test_an_insert_on_a_higher_track_inside_another_splits_it_in_two(self) -> None:
        plan = with_inserts(own("i01", 30, 36, 2), own("i02", 42, 12, 3))

        assert cuts(plan) == [
            ("s01", 0, 30, 0, 30),
            ("i01", 30, 42, 0, 12),
            ("i02", 42, 54, 0, 12),
            ("i01", 54, 66, 24, 36),
            ("s01", 66, 96, 66, 96),
        ]

    def test_inserts_that_follow_each_other_leave_no_piece_between(self) -> None:
        plan = with_inserts(own("i01", 30, 12), own("i02", 42, 12))

        assert cuts(plan) == [
            ("s01", 0, 30, 0, 30),
            ("i01", 30, 42, 0, 12),
            ("i02", 42, 54, 0, 12),
            ("s01", 54, 96, 54, 96),
        ]

    def test_an_insert_that_adds_beside_one_that_plays_instead_cuts_nothing_more(self) -> None:
        added = {
            "shot_id": "i02",
            "start_frame": 10,
            "frames": 12,
            "source_out": 12,
            "sound": "add",
            "sound_track": 3,
        }

        plan = with_inserts(own("i01", 30, 12), added, lanes=(insert_lane(),))

        assert [piece.owner for piece in picture_sound(plan).pieces] == ["s01", "i01", "s01"]


class TestMutedTakes:
    def test_a_muted_shot_is_split_into_one_muted_piece_of_its_whole_sound(self) -> None:
        plan = with_inserts(segments=(MUTED_SHOT,))

        assert (cuts(plan), muted(plan)) == ([("s01", 0, 96, 0, 96)], [("s01", 0, True)])
        assert picture_sound(plan).split == frozenset({"s01"})

    @pytest.mark.parametrize("flag", [False, None])
    def test_a_shot_that_is_not_muted_keeps_its_sound_with_its_picture(
        self, flag: bool | None
    ) -> None:
        result = picture_sound(with_inserts(segments=(shot_segment(frames=96, muted=flag),)))

        assert (result.split, result.pieces) == (frozenset(), ())

    def test_around_an_insert_the_pieces_of_a_muted_shot_stay_muted_and_the_insert_plays(
        self,
    ) -> None:
        plan = with_inserts(own("i01", 30, 12), segments=(MUTED_SHOT,))

        assert muted(plan) == [("s01", 0, True), ("i01", 30, False), ("s01", 42, True)]

    def test_a_muted_shot_without_a_sound_file_has_no_piece(self) -> None:
        silent = picture_file(has_audio=False, audio_codec=None, audio_rate=None)

        result = picture_sound(with_inserts(segments=(MUTED_SHOT,), files=(silent,)))

        assert (result.split, result.pieces) == (frozenset(), ())

    def test_a_muted_shot_that_an_insert_covers_has_no_piece_left(self) -> None:
        assert muted(with_inserts(own("i01", 0, 96), segments=(MUTED_SHOT,))) == [("i01", 0, False)]

    def test_a_piece_plays_unless_it_is_made_muted(self) -> None:
        assert SoundPiece("s01", "shot:s01", 0, 0, 12).muted is False


class TestWhatTheTrackHolds:
    """With every sound present, A1 is whole: each frame has the sound of exactly one owner."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pair
            for pair in product(
                product(range(0, 60, 12), (12, 24, 36)), product(range(0, 60, 12), (12, 24, 36))
            )
        ],
    )
    def test_pieces_never_overlap_and_leave_no_hole_in_the_shot(
        self, first: tuple[int, int], second: tuple[int, int]
    ) -> None:
        plan = with_inserts(own("i01", *first, 2), own("i02", *second, 3))

        covered = [
            frame
            for piece in picture_sound(plan).pieces
            for frame in range(piece.start_frame, piece.end_frame)
        ]

        assert sorted(covered) == list(range(96))

    def test_the_pieces_are_listed_by_start(self) -> None:
        pieces = picture_sound(with_inserts(own("i02", 60, 12, 3), own("i01", 30, 12))).pieces

        assert [piece.start_frame for piece in pieces] == sorted(p.start_frame for p in pieces)

    def test_a_piece_knows_its_length_and_end(self) -> None:
        piece = SoundPiece("s01", "shot:s01", 30, 40, 52)

        assert (piece.frames, piece.end_frame) == (12, 42)
