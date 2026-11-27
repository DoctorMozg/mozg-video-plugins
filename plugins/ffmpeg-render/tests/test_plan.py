from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot, stem
from ffkit.errors import PlanError
from ffkit.grade import Grade
from ffkit.layout import Span
from ffkit.manifest import Manifest
from ffkit.plan import AudioPart, Planner
from ffkit.voice import STEM_FILTERS


def prober(*ids: str, **fields: object) -> FakeProber:
    return FakeProber(*(facts(f"/media/{each}.mp4", **fields) for each in ids))  # type: ignore[arg-type]


class TestMainLine:
    def test_a_take_is_read_from_the_start_of_its_window(self, write_manifest: Write) -> None:
        plan = Planner(prober("a")).plan(write_manifest(document([shot("a", 1, in_s=1, out_s=2)])))
        (piece,) = plan.pieces
        assert (piece.kind, piece.seek_s, piece.frames) == ("take", 1.0, 24)

    def test_footage_frames_count_at_the_rate_of_the_clip_not_of_the_timeline(
        self, write_manifest: Write
    ) -> None:
        # a 25 fps camera clip on a 24 fps timeline: frames 25 to 75 are seconds 1 to 3
        manifest = write_manifest(
            document(
                [shot("a", 1, origin="footage", source_in_frame=25, source_out_frame=75)],
            )
        )
        known = FakeProber(facts("/media/a.mp4", seconds=10, fps=Fraction(25)))
        (piece,) = Planner(known).plan(manifest).pieces
        assert (piece.seek_s, piece.frames) == (1.0, 48)

    def test_footage_without_a_stated_rate_in_the_file_reads_frames_at_the_timeline_rate(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document([shot("a", 1, origin="footage", source_in_frame=24, source_out_frame=72)])
        )
        known = FakeProber(facts("/media/a.mp4", seconds=10, fps=None))
        (piece,) = Planner(known).plan(manifest).pieces
        assert (piece.seek_s, piece.frames) == (1.0, 48)

    def test_a_window_past_the_end_of_its_file_is_an_error_that_names_both(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(document([shot("a", 1, in_s=5, out_s=6)]))
        with pytest.raises(PlanError, match=r"shot a.*5\.000 s.*4\.000 s"):
            Planner(prober("a")).plan(manifest)

    def test_a_missing_file_stops_the_plan_with_the_shot_named(self, write_manifest: Write) -> None:
        with pytest.raises(PlanError, match="shot a"):
            Planner(FakeProber()).plan(write_manifest(document([shot("a", 1)])))

    def test_a_shot_that_must_play_but_has_no_picture_is_an_error(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document([shot("a", 1, status="missing", file=None, criticality="must")])
        )
        with pytest.raises(PlanError, match="must be in the film"):
            Planner(FakeProber()).plan(manifest)

    def test_black_stands_in_for_a_missing_take(self, write_manifest: Write) -> None:
        manifest = write_manifest(document([shot("a", 1, status="missing", file=None)]))
        (piece,) = Planner(FakeProber()).plan(manifest).pieces
        assert (piece.kind, piece.frames) == ("black", 24)

    def test_a_hold_shows_the_last_frame_the_shot_before_it_showed(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1, in_s=1, out_s=3),
                    shot("h", 2, status="missing", file=None, fallback="hold"),
                ]
            )
        )
        _, held = Planner(prober("a")).plan(manifest).pieces
        assert held.freeze
        assert held.seek_s == pytest.approx(3 - 1 / 24)
        assert held.sound == "none"

    def test_a_title_shot_draws_its_cue(self, write_manifest: Write) -> None:
        doc = document([shot("t", 1, origin="title", status="planned", file=None)])
        doc["cues"] = [
            {
                "cue_id": "c",
                "kind": "title",
                "text": "Hello",
                "shot_id": "t",
                "start_s": 0,
                "end_s": 1,
            }
        ]
        plan = Planner(FakeProber()).plan(write_manifest(doc))
        (piece,) = plan.pieces
        assert piece.kind == "title"
        assert [line.text for line in piece.lines] == ["Hello"]
        assert plan.undrawn_text == 0

    def test_a_title_without_a_cue_is_an_error(self, write_manifest: Write) -> None:
        doc = document([shot("t", 1, origin="title", status="planned", file=None)])
        with pytest.raises(PlanError, match="title cue"):
            Planner(FakeProber()).plan(write_manifest(doc))

    def test_an_end_card_cue_is_the_picture_of_a_title_shot(self, write_manifest: Write) -> None:
        doc = document([shot("t", 1, origin="title", status="planned", file=None)])
        doc["cues"] = [
            {
                "cue_id": "c",
                "kind": "end_card",
                "text": "Buy now",
                "shot_id": "t",
                "start_s": 0,
                "end_s": 1,
            }
        ]
        (piece,) = Planner(FakeProber()).plan(write_manifest(doc)).pieces
        assert (piece.kind, piece.lines) == ("title", ())

    def test_an_end_card_on_another_shot_does_not_stand_in(self, write_manifest: Write) -> None:
        doc = document(
            [
                shot("t", 1, origin="title", status="planned", file=None),
                shot("u", 1, origin="title", status="planned", file=None),
            ]
        )
        doc["cues"] = [
            {
                "cue_id": "c",
                "kind": "end_card",
                "text": "x",
                "shot_id": "u",
                "start_s": 0,
                "end_s": 1,
            }
        ]
        with pytest.raises(PlanError, match=r"shot t.*title cue"):
            Planner(FakeProber()).plan(write_manifest(doc))

    @pytest.mark.parametrize(("content", "sound"), [("none", "muted"), ("sync_sfx", "own")])
    def test_take_sound_by_content(self, write_manifest: Write, content: str, sound: str) -> None:
        manifest = write_manifest(document([shot("a", 1, audio_content=content)]))
        assert Planner(prober("a")).plan(manifest).pieces[0].sound == sound

    def test_a_take_without_sound_has_none_to_mute(self, write_manifest: Write) -> None:
        manifest = write_manifest(document([shot("a", 1, audio_content="none")]))
        assert Planner(prober("a", audio=False)).plan(manifest).pieces[0].sound == "none"


class TestInserts:
    def build(self, write_manifest: Write, sound: str) -> tuple[Planner, Manifest]:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1, planned_s=2),
                    shot("i", 2, insert_over="a", at_s=0.5, planned_s=1, insert_sound=sound),
                ]
            )
        )
        return Planner(prober("a", "i")), manifest

    def test_an_own_insert_cuts_the_sound_under_it_and_plays_its_own(
        self, write_manifest: Write
    ) -> None:
        planner, manifest = self.build(write_manifest, "own")
        plan = planner.plan(manifest)
        assert plan.cut_sound == (Span(12, 36),)
        assert plan.overlays[0].audible == (Span(12, 36),)

    def test_an_add_insert_plays_its_own_beside_the_sound_under_it(
        self, write_manifest: Write
    ) -> None:
        planner, manifest = self.build(write_manifest, "add")
        plan = planner.plan(manifest)
        assert plan.cut_sound == ()
        assert plan.overlays[0].audible == (Span(12, 36),)

    def test_an_under_insert_is_silent(self, write_manifest: Write) -> None:
        planner, manifest = self.build(write_manifest, "under")
        assert planner.plan(manifest).overlays[0].audible == ()

    def test_of_two_own_inserts_the_one_on_top_takes_the_overlap(
        self, write_manifest: Write
    ) -> None:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1, planned_s=3),
                    shot("i1", 2, insert_over="a", at_s=0, planned_s=1, insert_sound="own"),
                    shot("i2", 3, insert_over="a", at_s=0.5, planned_s=1, insert_sound="own"),
                ]
            )
        )
        plan = Planner(prober("a", "i1", "i2")).plan(manifest)
        assert plan.overlays[0].audible == (Span(0, 12),)
        assert plan.overlays[1].audible == (Span(12, 36),)


class TestGradesAndStems:
    def test_a_shot_grade_beats_the_default_and_the_default_beats_the_series_look(
        self, write_manifest: Write
    ) -> None:
        own, default = (
            Grade(cubes=(Path("/g/own.cube"),)),
            Grade(cubes=(Path("/g/all.cube"),)),
        )
        manifest = write_manifest(document([shot("a", 1), shot("b", 2)]))
        plan = Planner(prober("a", "b"), {"a": own, "*": default}).plan(manifest)
        assert [p.grade for p in plan.pieces] == [own, default]

    def test_the_series_look_skips_a_clip_that_is_already_graded(
        self, write_manifest: Write
    ) -> None:
        doc = document([shot("a", 1), shot("b", 2, graded=True)])
        doc["project"]["series"] = {
            "series_id": "s",
            "episode": 1,
            "look": {"file": "/g/look.cube", "sha256": "0" * 64, "kind": "lut"},
        }
        plan = Planner(prober("a", "b")).plan(write_manifest(doc))
        assert [p.grade is not None for p in plan.pieces] == [True, False]

    def test_a_stem_without_sound_is_left_out(self, write_manifest: Write) -> None:
        manifest = write_manifest(document([shot("a", 1)], [stem("m")]))
        known = FakeProber(facts("/media/a.mp4"), facts("/media/m.wav", audio=False))
        assert Planner(known).plan(manifest).parts == ()

    @pytest.mark.parametrize(
        ("kind", "warned"), [("voice", True), ("music", False)], ids=["a voice", "a music bed"]
    )
    def test_a_voice_cut_by_the_end_of_the_film_is_warned_about(
        self, write_manifest: Write, caplog: pytest.LogCaptureFixture, kind: str, warned: bool
    ) -> None:
        manifest = write_manifest(
            document(
                [shot("a", 1, planned_s=2)],
                [stem("v", kind=kind, shot_id="a", offset_s=1, duration_s=1.5)],
            )
        )
        known = FakeProber(facts("/media/a.mp4"), facts("/media/v.wav", seconds=1.5))

        with caplog.at_level("WARNING", logger="ffkit.plan"):
            Planner(known).plan(manifest)

        cut = "voice stem v runs 0.50 s past the end of the pictures and is cut there"
        assert (cut in caplog.text) is warned

    @pytest.mark.parametrize(
        ("take_sound", "mixed"),
        [(False, True), (True, False)],
        ids=["silent take", "speaking take"],
    )
    def test_a_lip_sync_voice_is_mixed_only_when_the_take_carries_no_sound(
        self, write_manifest: Write, caplog: pytest.LogCaptureFixture, take_sound: bool, mixed: bool
    ) -> None:
        voice = stem("v", kind="voice", shot_id="a", duration_s=1, lip_sync=True)
        manifest = write_manifest(document([shot("a", 1, planned_s=2)], [voice]))
        known = FakeProber(
            facts("/media/a.mp4", audio=take_sound), facts("/media/v.wav", seconds=1)
        )

        with caplog.at_level("WARNING", logger="ffkit.plan"):
            parts = Planner(known).plan(manifest).parts

        assert [part.part_id for part in parts] == (["v#1"] if mixed else [])
        warning = "stem v is lip_sync but the take of shot a has no sound, so it is mixed"
        assert (warning in caplog.text) is mixed

    def test_the_music_dips_under_the_voice(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document(
                [shot("a", 1, planned_s=3)],
                [
                    stem("m", duck_priority=1, gain_db=-6),
                    stem("v", kind="voice", shot_id="a", offset_s=1, duration_s=1, duck_priority=3),
                ],
            )
        )
        known = FakeProber(
            facts("/media/a.mp4"),
            facts("/media/m.wav", seconds=10),
            facts("/media/v.wav", seconds=1),
        )
        parts = {part.part_id: part for part in Planner(known).plan(manifest).parts}
        assert parts["m#1"].dips == (Span(24, 48),)
        assert parts["m#1"].gain_db == -6
        assert parts["v#1"].dips == ()


class TestStemProcessing:
    def parts(
        self, write_manifest: Write, seconds: float, film_s: float = 4, **fields: object
    ) -> tuple[AudioPart, ...]:
        manifest = write_manifest(document([shot("a", 1, planned_s=film_s)], [stem("m", **fields)]))
        known = FakeProber(
            facts("/media/a.mp4"), facts("/media/m.wav", seconds=seconds, video_codec=None)
        )
        return Planner(known).plan(manifest).parts

    def test_a_trim_reads_the_file_from_that_point_and_ends_with_what_is_left(
        self, write_manifest: Write
    ) -> None:
        (part,) = self.parts(write_manifest, 3, trim_from_s=1)
        assert (part.seek_s, part.frames, part.trim_s) == (1.0, 48, 1.0)

    def test_a_trimmed_run_of_a_bed_reads_on_after_the_trim(self, write_manifest: Write) -> None:
        manifest = write_manifest(
            document(
                [
                    shot("a", 1, scene_id="x"),
                    shot("b", 2, scene_id="y"),
                    shot("c", 3, scene_id="x"),
                ],
                [stem("m", bed_for=["x"], trim_from_s=2)],
            )
        )
        known = FakeProber(
            *(facts(f"/media/{each}.mp4") for each in "abc"),
            facts("/media/m.wav", seconds=10, video_codec=None),
        )
        starts = [part.seek_s for part in Planner(known).plan(manifest).parts]
        assert starts == [2.0, 3.0]

    def test_a_trim_past_the_end_of_the_file_leaves_the_stem_out(
        self, write_manifest: Write, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING", logger="ffkit.plan"):
            assert self.parts(write_manifest, 2, trim_from_s=2) == ()

        assert "stem m trims from 2.00 s but /media/m.wav is 2.00 s long" in caplog.text

    def test_a_loop_fills_the_film_when_the_stem_gives_no_length(
        self, write_manifest: Write
    ) -> None:
        (part,) = self.parts(write_manifest, 1.5, film_s=4, loop=True, trim_from_s=0.5)
        assert (part.frames, part.loop_s, part.seek_s, part.span_s) == (96, 1.0, 0.5, None)

    def test_a_loop_stops_at_the_length_the_stem_asks_for(self, write_manifest: Write) -> None:
        (part,) = self.parts(write_manifest, 1, film_s=4, loop=True, duration_s=2.5)
        assert part.frames == 60

    def test_a_stem_that_is_not_looped_ends_with_its_file(self, write_manifest: Write) -> None:
        (part,) = self.parts(write_manifest, 1, film_s=4)
        assert (part.frames, part.loop_s) == (24, 0.0)

    def test_the_filter_the_fades_and_the_target_reach_the_part(
        self, write_manifest: Write
    ) -> None:
        (part,) = self.parts(
            write_manifest, 3, filter="phone", fade_in_s=0.5, fade_out_s=1, target_lufs=-20
        )
        assert part.filters == STEM_FILTERS["phone"]
        assert (part.fade_in_s, part.fade_out_s, part.target_lufs) == (0.5, 1.0, -20.0)
