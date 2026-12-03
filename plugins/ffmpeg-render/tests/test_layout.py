from __future__ import annotations

from fractions import Fraction

import pytest
from builders import Write, document, shot, stem
from ffkit.layout import (
    Span,
    bed_pieces,
    duck_windows,
    own_sound_muted,
    plan_layout,
    scene_runs,
    sounding,
)


class TestPlanLayout:
    def test_whole_animation_takes_keep_their_encoded_frames_at_ntsc_rate(
        self, write_manifest: Write
    ) -> None:
        rate = Fraction(24000, 1001)
        animation = {"provider": "animation", "model": "animkit/render"}
        manifest = write_manifest(
            document(
                [
                    shot("a", 1, planned_s=float(2877 / rate), generation=animation),
                    shot("b", 2, planned_s=float(24 / rate), generation=animation),
                    shot("c", 3, planned_s=120),
                ],
                timeline_fps=float(rate),
            )
        )

        layout = plan_layout(manifest, 24)

        assert layout.shots == {"a": Span(0, 2877), "b": Span(2877, 2901), "c": Span(2901, 5781)}

    def test_shots_follow_each_other_at_their_window_or_planned_length(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document([shot("a", 1, in_s=1, out_s=3), shot("b", 2, planned_s=0.5)])
        )
        layout = plan_layout(manifest, 24)
        assert layout.shots["a"] == Span(0, 48)
        assert layout.shots["b"] == Span(48, 60)
        assert layout.length == 60

    def test_a_skipped_shot_moves_the_next_ones_up(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1),
                    shot("gone", 2, status="missing", fallback="skip", file=None),
                    shot("b", 3),
                ]
            )
        )
        layout = plan_layout(manifest, 24)
        assert layout.skipped == {"gone"}
        assert layout.shots["b"].start == 24

    def test_a_shot_that_must_play_is_never_skipped(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document(
                [shot("a", 1, status="missing", fallback="skip", criticality="must", file=None)]
            )
        )
        assert "a" in plan_layout(manifest, 24).shots

    def test_an_insert_starts_after_its_anchor_and_stops_at_the_end_of_the_film(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1),
                    shot("i", 2, insert_over="a", at_s=0.5, planned_s=3),
                    shot("orphan", 3, insert_over="nowhere", at_s=0),
                ]
            )
        )
        layout = plan_layout(manifest, 24)
        assert layout.inserts == {"i": Span(12, 24)}


class TestOwnSound:
    @pytest.mark.parametrize(
        ("take_sound", "content", "muted"),
        [
            ("by_content", "none", True),
            ("by_content", "ambience", False),
            ("all", "none", False),
            ("none", "sync_sfx", True),
        ],
    )
    def test_take_sound_rule(
        self, write_manifest: Write, take_sound: str, content: str, muted: bool
    ) -> None:
        manifest = write_manifest(
            document([shot("a", 1, audio_content=content)], take_sound=take_sound)
        )
        assert own_sound_muted(manifest.shots[0], manifest.project.take_sound) is muted

    def test_a_shot_that_states_no_content_keeps_its_sound(self, write_manifest: Write) -> None:
        entry = shot("a", 1)
        del entry["audio_content"]
        manifest = write_manifest(document([entry]))
        assert not own_sound_muted(manifest.shots[0], "by_content")


class TestStemPlacement:
    def test_a_lead_before_frame_zero_is_cut_and_the_file_starts_later(self) -> None:
        found = sounding(place=6, asked=None, held=100, end=200, lead=24)
        assert (found.start, found.length, found.source_in) == (0, 82, 18)

    @pytest.mark.parametrize(
        ("place", "end", "length", "cut"),
        [(90, 120, 30, 70), (130, 120, 0, 100), (10, 120, 100, 0)],
        ids=["runs past the end", "starts past the end", "ends inside the film"],
    )
    def test_a_stem_is_cut_at_the_end_of_the_film_and_says_how_much(
        self, place: int, end: int, length: int, cut: int
    ) -> None:
        found = sounding(place=place, asked=None, held=100, end=end)
        assert (found.length, found.cut) == (length, cut)

    def test_a_bed_plays_once_per_run_of_its_scenes_and_reads_on_in_the_file(self) -> None:
        line = [("s1", 0, 24), ("s2", 24, 48), ("s1", 48, 72)]
        runs = scene_runs(line, {"s1"})
        assert runs == [(0, 24), (48, 72)]
        pieces = bed_pieces(runs, None, 200, 72, lead=0, tail=0)
        assert [(p.start, p.length, p.source_in) for p in pieces] == [(0, 24, 0), (48, 24, 24)]

    def test_a_stem_of_a_shot_starts_at_its_offset(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document(
                [shot("a", 1), shot("b", 2)],
                [stem("v", kind="voice", shot_id="b", offset_s=0.5, duration_s=0.25)],
            )
        )
        layout = plan_layout(manifest, 24)
        (piece,) = layout.stem_pieces(manifest.stems[0], 24)
        assert (piece.start, piece.length) == (36, 6)

    def test_a_lip_synced_stem_is_no_part_of_the_mix(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document([shot("a", 1)], [stem("v", kind="voice", shot_id="a", lip_sync=True)])
        )
        assert plan_layout(manifest, 24).stem_pieces(manifest.stems[0], 24) == ()


class TestDucking:
    def test_a_stem_dips_where_a_stem_of_a_higher_number_sounds_and_the_other_does_not(
        self,
    ) -> None:
        spans = {"music": [Span(0, 100)], "voice": [Span(20, 40)]}
        found = duck_windows({"music": 1, "voice": 3}, spans, ())
        assert found == {"music": (Span(20, 40),)}

    def test_it_dips_under_an_own_insert_but_a_stem_without_priority_never_dips(self) -> None:
        spans = {"music": [Span(0, 100)], "fx": [Span(0, 100)]}
        found = duck_windows({"music": 1, "fx": None}, spans, (Span(10, 20),))
        assert found == {"music": (Span(10, 20),)}
