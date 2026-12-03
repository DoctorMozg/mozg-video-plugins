from __future__ import annotations

import io
import json
from fractions import Fraction
from pathlib import Path

import pytest
from builders import (
    Document,
    FakeProber,
    Write,
    document,
    facts,
    make_clip,
    requires_ffmpeg,
    shot,
    stem,
)
from ffkit.cli import main
from ffkit.compose import GraphicOverlay
from ffkit.errors import FfkitError
from ffkit.manifest import LogoCue
from ffkit.plan import Loudness, Planner, RenderPlan
from ffkit.probe import FfprobeProber
from ffkit.sampling import FrameSampler
from ffkit.verify import (
    Level,
    Verifier,
    _freeze_findings,
    _voiceless_findings,
    card_windows,
    check_logo_sizes,
    check_loudness_target,
    check_stem_lengths,
    check_streams,
    check_voice_cut,
    has_errors,
    parse_loudness,
    parse_stretches,
    report_text,
    unplanned,
    voice_windows,
)

TAGS = {
    "color_space": "bt709",
    "color_primaries": "bt709",
    "color_transfer": "bt709",
    "color_range": "tv",
}


def plan_of(write_manifest: Write, *shots: Document) -> RenderPlan:
    known = FakeProber(*(facts(f"/media/{s['shot_id']}.mp4") for s in shots if s.get("file")))
    return Planner(known).plan(write_manifest(document(list(shots))))


def good(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "width": 64,
        "height": 36,
        "fps": Fraction(24),
        "duration_s": 1.0,
        "video_frames": 24,
        "sample_rate": 48000,
        **TAGS,
    }
    return {**base, **changes}


def codes(findings: list) -> set[str]:  # type: ignore[type-arg]
    return {each.code for each in findings}


class TestStreams:
    def test_a_file_that_matches_its_plan_has_no_finding(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        assert check_streams(facts("/o.mp4", **good()), plan) == []  # type: ignore[arg-type]

    def test_each_departure_from_the_plan_is_named(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        bad = facts(
            "/o.mp4",
            **good(
                width=32,
                fps=Fraction(25),
                duration_s=1.2,
                video_frames=25,
                sample_rate=44100,
                color_space=None,
                color_range="pc",
            ),  # type: ignore[arg-type]
            channels=1,
        )
        assert codes(check_streams(bad, plan)) == {
            "size",
            "frame_rate",
            "colour_tags",
            "sample_rate",
            "channels",
            "duration",
            "frame_count",
        }

    def test_a_duration_within_one_frame_passes(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        near = facts("/o.mp4", **good(duration_s=1.0 + 1 / 25, video_frames=None))  # type: ignore[arg-type]
        assert "duration" not in codes(check_streams(near, plan))

    def test_aac_sound_may_run_a_few_frames_past_the_picture_but_not_far(
        self, write_manifest: Write
    ) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        padded = facts("/o.mp4", **good(duration_s=1.0 + 0.072))  # type: ignore[arg-type]
        assert "duration" not in codes(check_streams(padded, plan))
        late = facts("/o.mp4", **good(duration_s=1.0 + 0.2))  # type: ignore[arg-type]
        assert "duration" in codes(check_streams(late, plan))

    def test_the_slack_is_for_aac_late_only(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        pcm = facts("/o.mov", audio_codec="pcm_s24le", **good(duration_s=1.0 + 0.072))  # type: ignore[arg-type]
        assert "duration" in codes(check_streams(pcm, plan))
        early = facts("/o.mp4", **good(duration_s=1.0 - 0.072))  # type: ignore[arg-type]
        assert "duration" in codes(check_streams(early, plan))

    def test_a_prores_file_may_leave_its_range_unstated(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        prores = facts("/o.mov", **good(color_range=None, video_codec="prores"))  # type: ignore[arg-type]
        assert "colour_tags" not in codes(check_streams(prores, plan))

    def test_a_file_without_sound_or_picture_is_named(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        silent = facts("/o.mp4", audio=False, **good())  # type: ignore[arg-type]
        assert codes(check_streams(silent, plan)) == {"no_audio"}


class TestGaps:
    def test_black_and_freeze_lines_are_read_from_the_ffmpeg_log(self) -> None:
        log = (
            "[blackdetect @ 0x1] black_start:1.5 black_end:2.0 black_duration:0.5\n"
            "[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 3\n"
            "[freezedetect @ 0x2] lavfi.freezedetect.freeze_duration: 1\n"
            "[freezedetect @ 0x2] lavfi.freezedetect.freeze_end: 4\n"
        )
        assert parse_stretches(log) == ([(1.5, 2.0)], [(3.0, 4.0)])

    def test_an_open_freeze_closes_at_the_measured_picture_end(self) -> None:
        log = (
            "lavfi.freezedetect.freeze_start: 1\n"
            "lavfi.freezedetect.freeze_end: 2\n"
            "lavfi.freezedetect.freeze_start: 3\n"
        )
        assert parse_stretches(log, picture_end_s=4.5) == ([], [(1.0, 2.0), (3.0, 4.5)])

    def test_a_stretch_inside_a_planned_one_is_not_unplanned(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1))
        planned = [(1.0, 2.0)]
        assert unplanned([(1.0, 2.0), (1.04, 1.9)], planned, plan) == []
        assert unplanned([(0.5, 1.5)], planned, plan) == [(0.5, 1.5)]


class TestFreezeFindings:
    def test_stretches_roll_up_into_one_finding_per_shot(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=2), shot("b", 2, planned_s=2))
        found = _freeze_findings(plan, [(0.2, 0.9), (1.0, 1.6), (2.5, 3.2)])
        assert [each.data["shot_id"] for each in found] == ["a", "b"]
        assert found[0].data["count"] == 2
        assert found[0].data["seconds"] == 1.3
        assert "2 time(s)" in found[0].message
        assert all(each.level is Level.WARN for each in found)

    def test_no_stretch_gives_no_finding(self, write_manifest: Write) -> None:
        assert _freeze_findings(plan_of(write_manifest, shot("a", 1)), []) == []


class TestCardWindows:
    def test_only_the_end_card_entries_make_a_window(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=4))
        entries = [
            {"page": "template:end_card", "start": 1.0, "duration": 2.0, "_where": "x"},
            {"page": "template:lower_third", "start": 0.0, "duration": 1.0, "_where": "y"},
        ]
        assert card_windows(plan, entries) == [(1.0, 3.0)]

    def test_render_verification_bounds_the_card_by_the_actual_clip(
        self, write_manifest: Write
    ) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=8))
        entries = [{"page": "template:end_card", "start": 1.0, "duration": 5.0, "_where": "x"}]
        card = GraphicOverlay(Path("/card.mov"), 1.0, 5.0)
        prober = FakeProber(facts(card.path, seconds=3, audio=False, video_frames=48))

        assert card_windows(plan, entries, overlays=(card,), prober=prober) == [(1.0, 3.0)]

    def test_standalone_verification_uses_the_end_card_template_duration(
        self, write_manifest: Write
    ) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=8))
        entries = [
            {"page": "template:end_card", "start": 1.0, "params": {"brand": "Test"}, "_where": "x"}
        ]

        assert card_windows(plan, entries) == [(1.0, 5.0)]


@requires_ffmpeg
class TestFinalFreeze:
    @pytest.fixture
    def frozen_clip(self, tmp_path: Path) -> Path:
        return make_clip(
            tmp_path / "frozen.mp4", frames=72, tone=None, pattern="color", pattern_args="c=green"
        )

    def test_closes_the_freeze_at_actual_picture_end_even_if_the_plan_runs_longer(
        self, frozen_clip: Path, write_manifest: Write
    ) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=4))

        findings = Verifier(FfprobeProber()).verify(frozen_clip, plan)

        [freeze] = [each for each in findings if each.code == "unplanned_freeze"]
        assert freeze.data["stretches"] == [[0.0, 3.0]]

    def test_an_intentional_still_does_not_warn(
        self, frozen_clip: Path, write_manifest: Write
    ) -> None:
        plan = plan_of(write_manifest, shot("a", 1, origin="still", planned_s=3))

        assert "unplanned_freeze" not in codes(Verifier(FfprobeProber()).verify(frozen_clip, plan))

    def test_a_generic_overlay_does_not_excuse_the_freeze(
        self, frozen_clip: Path, tmp_path: Path
    ) -> None:
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps(document([shot("a", 1, file=str(frozen_clip), planned_s=3)])),
            encoding="utf-8",
        )
        graphics = tmp_path / "graphics.json"
        graphics.write_text(
            json.dumps({"overlays": [{"file": "frozen.mp4", "start": 0}]}), encoding="utf-8"
        )
        out = io.StringIO()

        main(
            ["verify", str(manifest), str(frozen_clip), "--graphics", str(graphics), "--json"],
            out,
            io.StringIO(),
        )

        report = json.loads(out.getvalue())
        assert "unplanned_freeze" in {each["code"] for each in report["findings"]}


@requires_ffmpeg
class TestBlackUnderAnEndCard:
    def found(
        self, tmp_path: Path, write_manifest: Write, cards: list[tuple[float, float]]
    ) -> list[str]:
        clip = make_clip(
            tmp_path / "dark.mp4", frames=72, tone=None, pattern="color", pattern_args="c=0x0E0E10"
        )
        plan = plan_of(write_manifest, shot("a", 1, planned_s=3))
        return [each.code for each in Verifier(FakeProber())._gaps(clip, plan, plan.rate, cards)]

    def test_a_dark_card_is_black_to_the_detector_and_unplanned_without_its_window(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        assert "unplanned_black" in self.found(tmp_path, write_manifest, [])

    def test_black_and_freeze_inside_an_end_card_window_are_planned(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        found = self.found(tmp_path, write_manifest, [(0.0, 3.0)])
        assert "unplanned_black" not in found
        assert "unplanned_freeze" not in found


def voiced_plan(write_manifest: Write, seconds: float = 4, length: float = 1.5) -> RenderPlan:
    known = FakeProber(facts("/media/a.mp4"), facts("/media/v.wav", seconds=length))
    manifest = document(
        [shot("a", 1, planned_s=seconds)],
        [stem("v", kind="voice", shot_id="a", offset_s=0.5, duration_s=length)],
    )
    return Planner(known).plan(write_manifest(manifest))


class TestVoiceCut:
    def test_a_line_cut_by_the_end_of_the_film_fails(self, write_manifest: Write) -> None:
        found = check_voice_cut(voiced_plan(write_manifest, seconds=1.5, length=1.5))
        assert [each.code for each in found] == ["voice_cut"]
        assert found[0].level is Level.ERROR
        assert found[0].data == {"stem_id": "v", "seconds": 0.5}
        assert has_errors(found)

    def test_an_intact_line_passes(self, write_manifest: Write) -> None:
        assert check_voice_cut(voiced_plan(write_manifest, seconds=4, length=1.5)) == []

    def test_a_music_bed_past_the_end_is_not_a_cut_line(self, write_manifest: Write) -> None:
        known = FakeProber(facts("/media/a.mp4"), facts("/media/m.wav", seconds=3))
        manifest = document([shot("a", 1)], [stem("m", kind="music", duration_s=3)])
        assert check_voice_cut(Planner(known).plan(write_manifest(manifest))) == []


class TestStemLengths:
    def plan(self, write_manifest: Write, **fields: object) -> RenderPlan:
        known = FakeProber(facts("/media/a.mp4"), facts("/media/m.wav", seconds=3))
        manifest = document([shot("a", 1, planned_s=6)], [stem("m", kind="music", **fields)])
        return Planner(known).plan(write_manifest(manifest))

    def test_a_stem_asking_more_than_its_file_holds_warns_and_names_loop(
        self, write_manifest: Write
    ) -> None:
        found = check_stem_lengths(self.plan(write_manifest, duration_s=5))
        short = [each for each in found if each.code == "stem_short"]
        assert [each.level for each in short] == [Level.WARN]
        assert short[0].data == {"stem_id": "m", "asked_s": 5.0, "held_s": 3.0}
        assert "loop: true" in short[0].message

    def test_music_that_stops_early_is_information_with_the_gap(
        self, write_manifest: Write
    ) -> None:
        found = check_stem_lengths(self.plan(write_manifest))
        assert [(each.code, each.level) for each in found] == [("music_ends_early", Level.INFO)]
        assert found[0].data == {"stops_s": 3.0, "left_s": 3.0}

    def test_a_looped_bed_fills_the_film_and_says_nothing(self, write_manifest: Write) -> None:
        assert check_stem_lengths(self.plan(write_manifest, loop=True)) == []

    def test_a_gap_of_one_frame_is_not_reported(self, write_manifest: Write) -> None:
        known = FakeProber(facts("/media/a.mp4"), facts("/media/m.wav", seconds=1.0))
        manifest = document([shot("a", 1)], [stem("m", kind="music")])
        assert check_stem_lengths(Planner(known).plan(write_manifest(manifest))) == []


class StubSampler:
    def __init__(self, spread: int | None) -> None:
        self.spread = spread

    def first_frame_luma_range(self, path: Path) -> int:
        if self.spread is None:
            raise FfkitError("no luma")
        return self.spread


class TestPosterSolid:
    def verifier(self, spread: int | None) -> Verifier:
        verifier = Verifier(FakeProber())
        verifier._sampler = StubSampler(spread)  # type: ignore[assignment]
        return verifier

    def test_a_flat_first_frame_warns(self) -> None:
        found = self.verifier(0)._poster(Path("film.mp4"))
        assert [(each.code, each.level) for each in found] == [("poster_solid", Level.WARN)]
        assert found[0].data == {"luma_range": 0}

    def test_the_limit_itself_still_warns_and_one_step_above_does_not(self) -> None:
        assert len(self.verifier(8)._poster(Path("film.mp4"))) == 1
        assert self.verifier(9)._poster(Path("film.mp4")) == []

    def test_a_check_that_cannot_run_says_nothing_about_the_poster(self) -> None:
        assert self.verifier(None)._poster(Path("film.mp4")) == []


@requires_ffmpeg
class TestFirstFrameLumaRange:
    def test_a_flat_clip_has_no_range_and_a_picture_has_a_wide_one(self, tmp_path: Path) -> None:
        flat = make_clip(
            tmp_path / "flat.mp4", frames=6, tone=None, pattern="color", pattern_args="c=0x202020"
        )
        busy = make_clip(tmp_path / "busy.mp4", frames=6, tone=None)
        sampler = FrameSampler()
        assert sampler.first_frame_luma_range(flat) == 0
        assert sampler.first_frame_luma_range(busy) > 100

    def test_a_fade_in_from_black_starts_on_a_flat_frame(self, tmp_path: Path) -> None:
        clip = make_clip(
            tmp_path / "fade.mp4",
            frames=12,
            tone=None,
            extra=("-vf", "fade=in:st=0:d=0.5"),
        )
        assert FrameSampler().first_frame_luma_range(clip) <= 8


class TestVoicelessFreeze:
    def test_a_long_hold_beyond_the_voice_is_named_once(self, write_manifest: Write) -> None:
        plan = voiced_plan(write_manifest, seconds=6, length=1.0)
        assert voice_windows(plan) == [(0.5, 1.5)]
        found = _voiceless_findings(plan, [(1.0, 5.0)])
        assert [each.code for each in found] == ["frozen_without_voice"]
        assert found[0].data["seconds"] == 3.5

    @pytest.mark.parametrize(
        "frozen", [[(0.6, 1.4)], [(3.0, 4.0)]], ids=["under the voice", "shorter than the floor"]
    )
    def test_a_hold_under_the_voice_or_a_brief_one_is_not(
        self, write_manifest: Write, frozen: list[tuple[float, float]]
    ) -> None:
        assert _voiceless_findings(voiced_plan(write_manifest, 6, 1.0), frozen) == []

    def test_a_film_without_speech_has_no_such_finding(self, write_manifest: Write) -> None:
        plan = plan_of(write_manifest, shot("a", 1, planned_s=6))
        assert _voiceless_findings(plan, [(0.0, 5.0)]) == []


class TestLoudness:
    def test_the_summary_is_read_not_the_running_lines(self) -> None:
        log = (
            "  I:  -30.0 LUFS\n\nSummary:\n\n  Integrated loudness:\n    I:         -18.1 LUFS\n"
            "  True peak:\n    Peak:       -0.7 dBFS\n"
        )
        assert parse_loudness(log) == (-18.1, -0.7)

    def test_silence_has_no_loudness(self) -> None:
        assert parse_loudness(
            "Summary:\n    I:         -inf LUFS\n    Peak:       -inf dBFS\n"
        ) == (None, None)


class TestLoudnessTarget:
    goal = Loudness(-14.0, -1.5)

    def test_a_file_off_the_level_and_over_the_peak_is_warned_about_twice(self) -> None:
        found = check_loudness_target(-14.8, -0.8, self.goal)
        assert {each.code for each in found} == {"loudness_off_target", "true_peak_over_target"}
        assert all(each.level is Level.WARN for each in found)

    def test_a_file_on_target_is_quiet(self) -> None:
        assert check_loudness_target(-14.3, -1.6, self.goal) == []
        assert check_loudness_target(-14.0, None, self.goal) == []


class TestReport:
    def test_an_error_fails_the_verdict_and_a_warning_does_not(self) -> None:
        from ffkit.verify import Finding

        warn = [Finding(Level.WARN, "unplanned_black", "black at 1 s")]
        assert not has_errors(warn)
        assert report_text(warn).endswith("verdict: passed\n")
        assert report_text([Finding(Level.ERROR, "size", "x")]).endswith("verdict: FAILED\n")


def logo(size: float) -> LogoCue:
    return LogoCue("watermark", Path("logo.svg"), "top_left", size, 0.0, 0.0, None, 0.0, 10.0)


class TestLogoSize:
    def test_a_wordmark_a_little_over_a_tenth_of_a_vertical_frame_is_flagged(self) -> None:
        [found] = check_logo_sizes([logo(0.12)], 1080, 1920)

        assert (found.level, found.code) == (Level.WARN, "logo_small")
        assert found.message.startswith("logo watermark is drawn 130 px wide on a 1080x1920")
        assert found.message.endswith("raise its size in the package to 0.15 or more")

    def test_the_floor_follows_the_short_side_of_a_landscape_frame(self) -> None:
        assert check_logo_sizes([logo(0.09)], 1920, 1080) == []
        assert [f.code for f in check_logo_sizes([logo(0.08)], 1920, 1080)] == ["logo_small"]

    def test_a_logo_at_the_floor_or_wider_passes(self) -> None:
        assert check_logo_sizes([logo(0.15), logo(0.3)], 1080, 1920) == []
