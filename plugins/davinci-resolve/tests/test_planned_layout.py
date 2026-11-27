"""The planned layout: shots back to back, skips, inserts, stems and the windows stems dip in."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pytest
from dvrkit.conform_manifest import ManifestView, read_manifest
from dvrkit.planned_layout import (
    OwnSound,
    PlannedLayout,
    Span,
    duck_windows,
    lowering_inserts,
    own_sound,
    planned_layout,
)
from dvrkit.stem_span import Sounding
from manifest_docs import Doc, insert, manifest, shot, stem

FPS = 24


def view_of(shots: Sequence[Doc], stems: Sequence[Doc] = ()) -> ManifestView:
    return read_manifest(manifest(list(shots), list(stems)))


def laid(
    shots: Sequence[Doc], stems: Sequence[Doc] = (), usable: tuple[str, ...] = ("ok", "stale")
) -> PlannedLayout:
    return planned_layout(view_of(shots, stems), FPS, usable)


def ok(shot_id: str, order: int, **fields: object) -> Doc:
    return shot(shot_id, order, **{"status": "ok", **fields})


def sound(stem_id: str, **fields: object) -> Doc:
    return stem(stem_id, **{"status": "ok", **fields})


class TestShots:
    def test_shots_lie_back_to_back_at_their_planned_length(self) -> None:
        layout = laid([ok("a", 1), ok("b", 2, planned_s=2.5), ok("c", 3)])

        assert layout.shots == {"a": Span(0, 96), "b": Span(96, 156), "c": Span(156, 252)}
        assert layout.length == 252

    @pytest.mark.parametrize(
        ("fields", "frames"),
        [
            pytest.param(
                {"origin": "footage", "source_in_frame": 10, "source_out_frame": 40},
                30,
                id="footage-frames",
            ),
            pytest.param({"origin": "footage", "in_s": 1, "out_s": 2.5}, 36, id="footage-seconds"),
            pytest.param({"in_s": 0.5, "out_s": 1.5}, 24, id="generated-window"),
            pytest.param({"planned_s": 0.01}, 1, id="at-least-a-frame"),
        ],
    )
    def test_a_shot_that_names_a_range_plays_its_length(
        self, fields: dict[str, object], frames: int
    ) -> None:
        assert laid([ok("a", 1, **fields)]).shots["a"] == Span(0, frames)

    def test_a_shot_without_a_file_that_is_skipped_moves_the_next_up(self) -> None:
        layout = laid([ok("a", 1), shot("b", 2, status="missing", fallback="skip"), ok("c", 3)])

        assert (layout.skipped, layout.shots["c"]) == (frozenset({"b"}), Span(96, 192))

    @pytest.mark.parametrize(
        "entry",
        [
            pytest.param(
                shot("b", 2, status="missing", fallback="skip", criticality="must"), id="must"
            ),
            pytest.param(ok("b", 2, fallback="skip"), id="has-its-file"),
            pytest.param(shot("b", 2, status="missing", fallback="hold"), id="held"),
            pytest.param(shot("b", 2, status="missing"), id="black"),
        ],
    )
    def test_a_shot_that_keeps_its_time_is_not_skipped(self, entry: Doc) -> None:
        layout = laid([ok("a", 1), entry])

        assert (layout.skipped, layout.shots["b"]) == (frozenset(), Span(96, 192))

    def test_a_stale_shot_is_skipped_when_stale_files_are_not_used(self) -> None:
        stale = ok("b", 2, status="stale", fallback="skip")

        assert laid([ok("a", 1), stale], usable=("ok",)).skipped == {"b"}
        assert laid([ok("a", 1), stale]).skipped == frozenset()


class TestInserts:
    def test_an_insert_starts_at_its_anchor_and_at_s_after_it(self) -> None:
        layout = laid([ok("a", 1), ok("b", 2), insert("i", 3, "b", 0.5, status="ok")])

        assert layout.inserts == {"i": Span(108, 132)}
        assert layout.length == 192

    def test_an_insert_past_the_last_picture_is_cut_there(self) -> None:
        layout = laid([ok("a", 1), insert("i", 2, "a", 3.5, status="ok")])

        assert layout.inserts["i"] == Span(84, 96)

    @pytest.mark.parametrize(
        "entries",
        [
            pytest.param([shot("a", 1, status="missing", fallback="skip")], id="anchor-skipped"),
            pytest.param([ok("a", 1, planned_s=1)], id="starts-at-the-end"),
        ],
    )
    def test_an_insert_without_room_is_left_out(self, entries: list[Doc]) -> None:
        late = insert("i", 2, "a", 1, status="ok")

        assert laid([*entries, late]).inserts == {}

    def test_an_insert_without_a_usable_file_is_left_out(self) -> None:
        assert laid([ok("a", 1), insert("i", 2, "a", status="missing")]).inserts == {}


class TestStems:
    @pytest.mark.parametrize(
        ("fields", "file_frames", "span"),
        [
            pytest.param({"offset_s": 1}, 48, Span(24, 72), id="from-the-start"),
            pytest.param({"shot_id": "b", "offset_s": 0.5}, 48, Span(108, 156), id="from-its-shot"),
            pytest.param({"duration_s": 1}, 96, Span(0, 24), id="duration"),
            pytest.param({"duration_s": 4}, 30, Span(0, 30), id="cut-to-the-file"),
            pytest.param({"duration_s": 1}, None, Span(0, 24), id="file-unknown"),
            pytest.param({"offset_s": 7}, 96, Span(168, 192), id="cut-to-the-pictures"),
        ],
    )
    def test_a_stem_sounds_from_its_start_for_its_length(
        self, fields: dict[str, object], file_frames: int | None, span: Span
    ) -> None:
        view = view_of([ok("a", 1), ok("b", 2)], [sound("m", **fields)])

        layout = planned_layout(view, FPS)

        (piece,) = layout.stem_pieces(view.stems[0], file_frames)
        assert Span(piece.start, piece.end) == span

    @pytest.mark.parametrize(
        ("fields", "file_frames"),
        [
            pytest.param({"shot_id": "b"}, 48, id="shot-skipped"),
            pytest.param({"lip_sync": True, "shot_id": "a"}, 48, id="lip-sync"),
            pytest.param({"kind": "native"}, 48, id="native"),
            pytest.param({"status": "missing"}, 48, id="no-file"),
            pytest.param({"offset_s": 4}, 48, id="past-the-pictures"),
            pytest.param({}, None, id="no-length"),
        ],
    )
    def test_a_stem_the_conform_leaves_off_has_no_span(
        self, fields: dict[str, object], file_frames: int | None
    ) -> None:
        shots = [ok("a", 1), shot("b", 2, status="missing", fallback="skip")]
        view = view_of(shots, [sound("m", **fields)])

        assert planned_layout(view, FPS).stem_pieces(view.stems[0], file_frames) == ()

    def test_a_lead_starts_a_stem_early_and_frame_0_cuts_it(self) -> None:
        stems = [sound("m", shot_id="b", lead_s=0.5), sound("n", lead_s=0.5)]
        view = view_of([ok("a", 1), ok("b", 2)], stems)

        layout = planned_layout(view, FPS)

        assert layout.stem_pieces(view.stems[0], 48) == (Sounding(84, 48, 0),)
        assert layout.stem_pieces(view.stems[1], 48) == (Sounding(0, 36, 12),)

    def test_a_bed_of_scenes_is_laid_once_a_run_as_the_conform_lays_it(self) -> None:
        shots = [ok("a", 1), ok("b", 2, scene_id="sc2"), ok("c", 3)]
        view = view_of(shots, [sound("bed", bed_for=["sc1"], tail_s=0.25)])

        layout = planned_layout(view, FPS)

        assert layout.stem_pieces(view.stems[0], 480) == (
            Sounding(0, 102, 0),
            Sounding(192, 96, 102, cut_at_end=True),
        )


class TestDuckWindows:
    @staticmethod
    def windows(
        stems: Sequence[Doc],
        spans: Mapping[str, Span | tuple[Span, ...]],
        inserts: Sequence[Doc] = (),
    ) -> dict[str, tuple[Span, ...]]:
        view = view_of([ok("a", 1), ok("b", 2), *inserts], stems)
        lowering = lowering_inserts(view, planned_layout(view, FPS))
        pieces = {key: laid if isinstance(laid, tuple) else (laid,) for key, laid in spans.items()}
        return duck_windows(
            {each.stem_id: each.duck_priority for each in view.stems}, pieces, lowering
        )

    def test_a_bed_in_pieces_dips_only_under_what_sounds_over_a_piece(self) -> None:
        stems = [
            sound("bed", duck_priority=1),
            sound("hit", duck_priority=2),
            sound("between", duck_priority=3),
        ]
        spans: Mapping[str, Span | tuple[Span, ...]] = {
            "bed": (Span(0, 50), Span(100, 150)),
            "hit": Span(120, 130),
            "between": Span(60, 90),
        }

        assert self.windows(stems, spans) == {"bed": (Span(120, 130),)}

    def test_a_stem_dips_where_a_stem_of_a_higher_priority_sounds(self) -> None:
        stems = [sound("bed", duck_priority=1), sound("hit", duck_priority=2)]

        found = self.windows(stems, {"bed": Span(0, 192), "hit": Span(30, 40)})

        assert found == {"bed": (Span(30, 40),)}

    @pytest.mark.parametrize(
        ("hit", "spans"),
        [
            pytest.param({}, {"bed": Span(0, 192), "hit": Span(30, 40)}, id="no-priority"),
            pytest.param(
                {"duck_priority": 1}, {"bed": Span(0, 192), "hit": Span(30, 40)}, id="equal"
            ),
            pytest.param(
                {"duck_priority": 2}, {"bed": Span(0, 20), "hit": Span(30, 40)}, id="apart"
            ),
            pytest.param({"duck_priority": 2}, {"bed": Span(0, 192)}, id="not-placed"),
        ],
    )
    def test_a_stem_does_not_dip_without_one_above_it(
        self, hit: dict[str, object], spans: dict[str, Span]
    ) -> None:
        stems = [sound("bed", duck_priority=1), sound("hit", **hit)]

        assert self.windows(stems, spans) == {}

    @pytest.mark.parametrize(
        ("mode", "dips"), [("own", True), ("duck", True), ("add", False), ("under", False)]
    )
    def test_a_stem_dips_under_an_insert_that_lowers_the_stems(self, mode: str, dips: bool) -> None:
        over = insert("i", 3, "b", 0.5, status="ok", insert_sound=mode)

        found = self.windows([sound("bed", duck_priority=0)], {"bed": Span(0, 192)}, [over])

        assert found == ({"bed": (Span(108, 132),)} if dips else {})

    def test_an_insert_that_lowers_the_stems_but_is_not_placed_lowers_nothing(self) -> None:
        late = insert("i", 3, "b", 5, status="ok", insert_sound="own")

        assert self.windows([sound("bed", duck_priority=0)], {"bed": Span(0, 192)}, [late]) == {}

    def test_a_stem_without_a_priority_never_dips(self) -> None:
        over = insert("i", 3, "b", 0.5, status="ok", insert_sound="own")

        assert self.windows([sound("bed")], {"bed": Span(0, 192)}, [over]) == {}

    def test_the_windows_come_in_time_order_once_each(self) -> None:
        stems = [
            sound("bed", duck_priority=0),
            sound("late", duck_priority=3),
            sound("early", duck_priority=2),
            sound("twin", duck_priority=2),
        ]
        spans = {
            "bed": Span(0, 192),
            "late": Span(100, 110),
            "early": Span(10, 20),
            "twin": Span(10, 20),
        }

        assert self.windows(stems, spans)["bed"] == (Span(10, 20), Span(100, 110))

    def test_a_voice_one_above_the_cues_dips_only_under_an_insert(self) -> None:
        # Dramaturgy writes each voice stem one above the highest cue (the contract's order).
        stems = [
            sound("music", kind="music", duck_priority=1),
            sound("hit", kind="sfx", duck_priority=2),
            sound("v1", duck_priority=3),
            sound("v2", duck_priority=3),
        ]
        spans = {
            "music": Span(0, 192),
            "hit": Span(30, 40),
            "v1": Span(50, 80),
            "v2": Span(70, 120),
        }
        over = insert("i", 3, "b", 0.5, status="ok", insert_sound="own")

        found = self.windows(stems, spans, [over])

        assert found == {
            "music": (Span(30, 40), Span(50, 80), Span(70, 120), Span(108, 132)),
            "v2": (Span(108, 132),),
        }


class TestOwnSound:
    """The take-sound rule the conform and the reel share."""

    @pytest.mark.parametrize(
        ("take_sound", "fields", "found"),
        [
            pytest.param("by_content", {"audio_content": "none"}, OwnSound(muted=True), id="none"),
            pytest.param("by_content", {"audio_content": "ambience"}, OwnSound(), id="ambience"),
            pytest.param(
                "by_content", {"audio_content": "speech_lipsync"}, OwnSound(), id="lipsync"
            ),
            pytest.param("by_content", {}, OwnSound(unstated=True), id="unstated"),
            pytest.param("all", {"audio_content": "none"}, OwnSound(), id="all"),
            pytest.param("all", {}, OwnSound(), id="all-unstated"),
            pytest.param("none", {"audio_content": "ambience"}, OwnSound(muted=True), id="mute"),
            pytest.param("none", {}, OwnSound(muted=True), id="mute-unstated"),
            pytest.param("none", {"origin": "footage"}, OwnSound(), id="footage"),
            pytest.param("none", {"origin": "still"}, OwnSound(), id="still"),
            pytest.param(None, {"audio_content": "none"}, OwnSound(), id="plan-before-the-rule"),
        ],
    )
    def test_a_take_is_muted_kept_or_kept_unstated(
        self, take_sound: str | None, fields: dict[str, object], found: OwnSound
    ) -> None:
        taken = view_of([ok("a", 1, **fields)]).shots[0]

        assert own_sound(taken, take_sound) == found  # type: ignore[arg-type]


class TestSpan:
    @pytest.mark.parametrize(("start", "end"), [(-1, 4), (4, 4), (5, 4)])
    def test_a_span_runs_forward_from_frame_0(self, start: int, end: int) -> None:
        with pytest.raises(ValueError, match="a span runs forward from frame 0"):
            Span(start, end)
