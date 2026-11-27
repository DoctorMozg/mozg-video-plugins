"""Arguments and refusals of a run, its bookkeeping, the small helpers, and real files."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from conform_docs import (
    CREATED_AT,
    NOW,
    Rig,
    clip_of,
    film,
    finding_codes,
    finding_of,
    make_wav,
    run_context,
    segment_of,
    sound_of,
    with_picture,
)
from dvrkit.conform_files import Candidate, Unusable, sha256_of_file, status_reason
from dvrkit.conform_manifest import read_manifest
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions, PlanRefused
from dvrkit.conform_run import MAX_PLAN_SECONDS, StaleMode, merge_markers, shown_path
from dvrkit.conform_values import Marker
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import ProbeRules
from manifest_docs import Doc, cue, manifest, shot, stem
from media_files import ClipSpec, make_clip, requires_ffmpeg


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestOptions:
    def test_the_defaults_ask_for_nothing_unusual(self) -> None:
        assert PlanOptions() == PlanOptions(None, "gap", False)

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"prepared": "report.json"}, "prepared must be a Path or None"),
            ({"stale": "maybe"}, "stale must be one of gap, use, got 'maybe'"),
            ({"shot_markers": 1}, "shot_markers must be true or false"),
        ],
    )
    def test_a_wrong_option_is_refused_by_name(self, fields: dict[str, Any], message: str) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            PlanOptions(**fields)


class TestPlannerArguments:
    @pytest.mark.parametrize(
        ("field", "wrong", "message"),
        [
            ("prober", object(), "prober must have a probe(path) method"),
            ("hasher", "sha256", "hasher must be a function of a path"),
            ("clock", 5, "clock must be a function giving seconds"),
            ("rules", object(), "rules must be ProbeRules"),
        ],
    )
    def test_a_collaborator_that_cannot_do_its_job_is_refused_at_once(
        self, rig: Rig, field: str, wrong: object, message: str
    ) -> None:
        parts: dict[str, Any] = {
            "prober": rig.prober,
            "hasher": rig.hasher,
            "clock": lambda: NOW,
            "rules": ProbeRules(),
        }
        parts[field] = wrong
        with pytest.raises(ValueError, match=re.escape(message)):
            ConformPlanner(**parts)

    def test_a_manifest_path_that_is_not_a_path_is_refused(self, rig: Rig) -> None:
        text: Any = "manifest.json"
        with pytest.raises(ValueError, match="manifest_path must be a Path"):
            rig.planner.plan(text, PlanOptions())

    def test_options_that_are_not_plan_options_are_refused(self, rig: Rig) -> None:
        loose: Any = {"stale": "use"}
        with pytest.raises(ValueError, match="options must be PlanOptions"):
            rig.planner.plan(rig.path("manifest.json"), loose)


class TestRefusedManifests:
    def test_a_manifest_that_is_not_there_is_refused(self, rig: Rig) -> None:
        with pytest.raises(PlanRefused, match=r"the manifest '.*nowhere\.json' does not exist"):
            rig.planner.plan(rig.path("nowhere.json"), PlanOptions())

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"{", "is not valid JSON"),
            (b'{"project": 1, "project": 2}', "is not valid JSON"),
            (b"\xff\xfe\x00", "is not UTF-8 text"),
        ],
    )
    def test_a_manifest_that_is_no_json_is_refused(
        self, rig: Rig, content: bytes, message: str
    ) -> None:
        target = rig.path("manifest.json")
        target.write_bytes(content)
        with pytest.raises(PlanRefused, match=message):
            rig.planner.plan(target, PlanOptions())

    def test_a_manifest_that_breaks_a_rule_is_refused_with_the_rule(self, rig: Rig) -> None:
        document = manifest([shot("a", 1), shot("a", 2)])
        with pytest.raises(PlanRefused) as caught:
            rig.plan(document)
        assert "fails its checks, so there is nothing to plan (1 problem(s)): " in str(caught.value)
        assert "duplicate_id at /shots/1/shot_id: shot_id 'a' already appears" in str(caught.value)

    @staticmethod
    def refusal_for(rig: Rig, problems: int) -> str:
        document = manifest([shot(f"s{n}", n, planned_s=-1) for n in range(1, problems + 1)])
        with pytest.raises(PlanRefused) as caught:
            rig.plan(document)
        return str(caught.value)

    def test_a_manifest_with_many_problems_names_three_and_counts_the_rest(self, rig: Rig) -> None:
        message = self.refusal_for(rig, 5)
        assert "(5 problem(s))" in message
        assert message.count("schema.exclusiveMinimum at /shots/") == 3
        assert message.endswith("; and 2 more")

    def test_one_problem_more_than_the_three_shown_is_counted(self, rig: Rig) -> None:
        assert self.refusal_for(rig, 4).endswith("; and 1 more")

    def test_three_problems_are_all_shown_and_nothing_is_counted(self, rig: Rig) -> None:
        message = self.refusal_for(rig, 3)
        assert message.count("schema.exclusiveMinimum at /shots/") == 3
        assert " more" not in message

    def test_nothing_is_hashed_or_probed_for_a_manifest_that_is_refused(self, rig: Rig) -> None:
        with pytest.raises(PlanRefused):
            rig.plan(manifest([shot("a", 1), shot("a", 2)]))
        assert (rig.hasher.asked, rig.prober.asked) == ([], [])

    def test_a_refusal_leaves_a_warning_in_the_log(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.conform_run")
        with pytest.raises(PlanRefused):
            rig.planner.plan(rig.path("nowhere.json"), PlanOptions())
        assert [r.getMessage() for r in caplog.records if "plan refused" in r.getMessage()]


class TestBookkeeping:
    @pytest.mark.parametrize(
        ("seconds", "stamp"),
        [(NOW, CREATED_AT), (NOW + 0.9, CREATED_AT), (0.0, "1970-01-01T00:00:00Z")],
    )
    def test_the_plan_is_stamped_by_the_clock_in_utc_to_the_second(
        self, rig: Rig, seconds: float, stamp: str
    ) -> None:
        planner = ConformPlanner(rig.prober, rig.hasher, lambda: seconds, ProbeRules())
        target = rig.write_manifest(manifest([rig.ok_shot("a")]))
        assert planner.plan(target, PlanOptions()).created_at == stamp

    @pytest.mark.parametrize("seconds", [1e30, float("nan"), float("inf")])
    def test_a_clock_that_is_no_time_of_day_is_refused(self, rig: Rig, seconds: float) -> None:
        planner = ConformPlanner(rig.prober, rig.hasher, lambda: seconds, ProbeRules())
        target = rig.write_manifest(manifest([rig.ok_shot("a")]))
        with pytest.raises(ValueError, match="which is no time of day"):
            planner.plan(target, PlanOptions())

    def test_the_manifest_is_recorded_by_the_hash_of_the_bytes_that_were_read(
        self, rig: Rig
    ) -> None:
        target = rig.path("manifest.json")
        text = json.dumps(manifest([rig.ok_shot("a")]), indent=2).replace("\n", "\r\n")
        target.write_bytes(text.encode())
        plan = rig.planner.plan(target, PlanOptions())
        assert plan.manifest.sha256 == hashlib.sha256(target.read_bytes()).hexdigest()

    def test_planning_twice_gives_the_same_plan_to_the_byte(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("a", 1), rig.ok_shot("b", 2)], [rig.ok_stem("v")])
        first, second = rig.plan(document), rig.plan(document)
        assert first == second
        assert first.to_json() == second.to_json()

    def test_a_run_writes_nothing(self, rig: Rig) -> None:
        document = manifest([rig.ok_shot("a")], [rig.ok_stem("v")], [cue("c1")])
        target = rig.write_manifest(document)

        def listing() -> list[tuple[str, int, int]]:
            found = sorted(rig.folder.rglob("*"))
            return [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in found]

        before = listing()
        rig.planner.plan(target, PlanOptions())
        assert listing() == before

    def test_the_warnings_of_the_manifest_checker_are_carried_into_the_plan(self, rig: Rig) -> None:
        plan = film(rig, disclosure={"ai_generated": False})
        warning = finding_of(plan, "disclosure_mismatch")
        assert (warning.level, warning.path) == ("warn", "/project/disclosure/ai_generated")
        assert not plan.blocked

    def test_the_totals_are_logged_and_a_blocked_plan_is_warned_about(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.conform_plan")
        film(rig, shots=[shot("a", 1, status="refused", criticality="must")])
        records = [(r.levelno, r.getMessage()) for r in caplog.records]
        assert (
            logging.INFO,
            "planned 96 frame(s): 0 shot(s) placed, 1 gap(s), 0 skipped, 0 insert(s), 0 stem(s), "
            "0 caption(s), 1 marker(s)",
        ) in records
        assert (logging.WARNING, "the plan is blocked by 1 problem(s)") in records


class TestManyShots:
    def test_two_thousand_shots_with_stems_and_cues_plan_in_seconds(self, rig: Rig) -> None:
        shots = [rig.ok_shot(f"s{n}", n, frames=25, planned_s=1) for n in range(1, 2001)]
        stems = [rig.ok_stem(f"v{n}", seconds=1, offset_s=n * 2) for n in range(300)]
        cues = [cue(f"c{n}", start_s=n * 2, end_s=n * 2 + 1) for n in range(300)]
        document = manifest(shots, stems, cues)
        started = time.perf_counter()
        plan = rig.plan(document)
        assert time.perf_counter() - started < 30
        assert (plan.totals.placed, plan.totals.frames) == (2000, 48000)
        assert (len(plan.stems), len(plan.captions)) == (300, 300)


class TestHelpers:
    def test_markers_on_one_frame_become_one_in_the_strongest_colour(self) -> None:
        merged = merge_markers(
            [
                Marker(5, "Blue", "shot", "scene a", 10),
                Marker(5, "Red", "GAP x", "", 20),
                Marker(5, "Yellow", "TEXT t", "hello", 5),
                Marker(1, "Blue", "first", "", 1),
            ]
        )
        assert merged == (
            Marker(1, "Blue", "first", "", 1),
            Marker(5, "Red", "GAP x / TEXT t / shot", "hello\nscene a", 20),
        )

    def test_no_markers_stay_none_and_a_lone_marker_stays_as_it_is(self) -> None:
        lone = Marker(3, "Yellow", "TEXT t", "", 2)
        assert (merge_markers([]), merge_markers([lone])) == ((), (lone,))

    @pytest.mark.parametrize(("name_length", "last"), [(197, "'"), (198, "\u2026")])
    def test_a_path_in_a_message_is_cut_only_beyond_two_hundred_characters(
        self, name_length: int, last: str
    ) -> None:
        shown = shown_path(Path("/" + "d" * name_length))
        assert (len(shown), shown[-1]) == (200, last)

    @pytest.mark.parametrize(
        ("status", "stale", "reason"),
        [
            ("ok", "gap", None),
            ("ok", "use", None),
            ("stale", "use", None),
            ("stale", "gap", "status_stale"),
            ("planned", "use", "status_planned"),
            ("missing", "gap", "status_missing"),
            ("refused", "use", "status_refused"),
        ],
    )
    def test_a_status_is_usable_or_names_its_reason(
        self, status: str, stale: StaleMode, reason: str | None
    ) -> None:
        assert status_reason(status, stale) == reason

    def test_an_unusable_file_must_name_a_reason_of_the_vocabulary(self) -> None:
        assert Unusable("no_file", "no file").reason == "no_file"
        with pytest.raises(ValueError, match="reason must be one of the gap reasons"):
            Unusable("because", "no")

    def test_a_sound_file_cannot_be_recorded_as_a_video(self) -> None:
        candidate = Candidate(Path("v.wav"), "0" * 64, sound_of())
        with pytest.raises(ValueError, match="'shot:v' has no picture to record"):
            candidate.media_file("shot:v")

    def test_a_video_is_recorded_at_its_average_rate_when_it_has_no_nominal_one(self) -> None:
        bare = with_picture(clip_of(), r_frame_rate=None)
        assert Candidate(Path("/m/s.mov"), "0" * 64, bare).media_file("shot:s").fps == "24/1"

    def test_the_file_digest_is_the_sha256_of_its_bytes(self, rig: Rig) -> None:
        target = rig.path("blob.bin")
        target.write_bytes(b"conform" * 100_000)
        assert sha256_of_file(target) == hashlib.sha256(b"conform" * 100_000).hexdigest()

    def test_a_manifest_view_fills_in_the_defaults_of_the_contract(self) -> None:
        view = read_manifest(manifest([shot("a", 1, status="missing")], [stem("v")]))
        entry, voice = view.shots[0], view.stems[0]
        assert (entry.transition_in, entry.criticality, entry.audio_content) == (
            "cut",
            "should",
            "none",
        )
        assert (entry.fallback, view.project.gap_policy, view.project.audio_rate) == (
            "black",
            "black",
            48000,
        )
        assert (voice.offset_s, voice.shot_id, voice.duration_s) == (0.0, None, None)

    def test_a_manifest_view_keeps_what_the_manifest_states(self) -> None:
        stated = shot(
            "a",
            1,
            transition_in="continuous",
            criticality="must",
            audio_content="ambience",
            fallback="skip",
        )
        view = read_manifest(manifest([stated, shot("b", 2)], gap_policy="title"))
        first, second = view.shots
        assert (first.transition_in, first.criticality, first.audio_content, first.fallback) == (
            "continuous",
            "must",
            "ambience",
            "skip",
        )
        assert (second.fallback, view.project.gap_policy) == ("title", "title")

    def test_a_source_range_is_whole_or_none_at_all(self) -> None:
        document = manifest(
            [
                shot("a", 1, source_in_frame=2, source_out_frame=9, in_s=0.5, out_s=1.5),
                shot("b", 2, source_in_frame=2, in_s=0.5),
                shot("c", 3, source_out_frame=9, out_s=1.5),
                shot("d", 4),
            ]
        )
        ranges = [(s.source_frames, s.source_seconds) for s in read_manifest(document).shots]
        assert ranges == [((2, 9), (0.5, 1.5)), (None, None), (None, None), (None, None)]

    @pytest.mark.parametrize("document", [[], "text", None])
    def test_a_manifest_view_wants_a_mapping(self, document: object) -> None:
        with pytest.raises(ValueError, match="document must be a mapping"):
            read_manifest(cast("Mapping[str, object]", document))

    def test_a_document_the_checks_would_have_refused_is_not_read(self) -> None:
        with pytest.raises(ValueError, match="the manifest lacks what the checks guarantee"):
            read_manifest({"manifest_id": "x"})


class TestRunContext:
    @pytest.mark.parametrize(("seconds", "frames"), [(0, 0), (0.5, 12), (1.0208333333333333, 24)])
    def test_seconds_become_frames_at_the_whole_rate(self, seconds: float, frames: int) -> None:
        assert run_context().frames(seconds, "x") == frames

    def test_a_day_is_the_longest_a_plan_can_count(self) -> None:
        assert run_context().frames(MAX_PLAN_SECONDS, "x") == MAX_PLAN_SECONDS * 24
        with pytest.raises(PlanRefused, match=r"x is 86400\.1 s, longer than the 86400 s"):
            run_context().frames(MAX_PLAN_SECONDS + 0.1, "x")

    def test_a_position_is_checked_against_the_same_day_in_frames(self) -> None:
        context = run_context(30)
        context.check_position(MAX_PLAN_SECONDS * 30, "the end")
        with pytest.raises(PlanRefused, match="the end lies at frame 2592001"):
            context.check_position(MAX_PLAN_SECONDS * 30 + 1, "the end")


@requires_ffmpeg
class TestRealFiles:
    @pytest.fixture
    def planner(self) -> ConformPlanner:
        return ConformPlanner(MediaProber(), sha256_of_file, lambda: NOW, ProbeRules())

    @staticmethod
    def entry(path: Path, **fields: Any) -> Doc:  # noqa: ANN401
        return shot(
            path.stem, 1, status="ok", file=path.name, sha256=sha256_of_file(path), **fields
        )

    @staticmethod
    def plan(
        planner: ConformPlanner, folder: Path, shots: list[Doc], stems: list[Doc] | None = None
    ) -> ConformPlan:
        document = manifest(shots, stems or [], width=512, height=288)
        target = folder / "manifest.json"
        target.write_text(json.dumps(document), encoding="utf-8")
        return planner.plan(target, PlanOptions())

    def test_a_clip_of_a_frame_more_than_planned_is_placed_by_the_plan(
        self, planner: ConformPlanner, tmp_path: Path
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=97))
        plan = self.plan(planner, tmp_path, [self.entry(clip)])
        segment = segment_of(plan, "a")
        assert (segment.start_frame, segment.frames, segment.source_out) == (0, 96, 96)
        record = plan.media[0]
        assert (record.frames, record.fps, record.width, record.height) == (97, "24/1", 64, 36)
        assert (record.has_audio, record.kind, record.bytes) == (
            False,
            "video",
            clip.stat().st_size,
        )
        assert finding_codes(plan, "fail") == []

    @pytest.mark.parametrize(("frames", "placed"), [(95, 95), (98, 0), (94, 0)])
    def test_the_gate_lets_a_clip_be_a_frame_off_the_plan_and_no_more(
        self, planner: ConformPlanner, tmp_path: Path, frames: int, placed: int
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=frames))
        segment = segment_of(self.plan(planner, tmp_path, [self.entry(clip)]), "a")
        assert (segment.kind == "shot", segment.frames if placed else 0) == (bool(placed), placed)

    def test_aac_sound_in_a_placed_clip_blocks_the_plan(
        self, planner: ConformPlanner, tmp_path: Path
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=97, audio_codec="aac"))
        plan = self.plan(planner, tmp_path, [self.entry(clip)])
        assert [(f.code, f.path) for f in plan.blockers] == [("aac_audio", "/shots/0")]

    def test_a_clip_at_another_rate_than_the_timeline_blocks_the_plan(
        self, planner: ConformPlanner, tmp_path: Path
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=121, rate="30"))
        plan = self.plan(planner, tmp_path, [self.entry(clip)])
        assert [f.code for f in plan.blockers] == ["frame_rate_not_timeline"]

    def test_a_picture_file_is_not_a_shot_of_v1(
        self, planner: ConformPlanner, tmp_path: Path
    ) -> None:
        still = make_clip(
            tmp_path, ClipSpec(name="a.png", frames=1, video_codec="png", pix_fmt="rgb24")
        )
        plan = self.plan(planner, tmp_path, [self.entry(still, origin="still")])
        assert segment_of(plan, "a").reason == "image_not_supported"

    @pytest.mark.parametrize("share", [0.5, 0.0])
    def test_a_truncated_or_empty_file_is_unreadable_and_not_a_crash(
        self, planner: ConformPlanner, tmp_path: Path, share: float
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=97))
        clip.write_bytes(clip.read_bytes()[: int(clip.stat().st_size * share)])
        plan = self.plan(planner, tmp_path, [self.entry(clip)])
        assert segment_of(plan, "a").reason == "file_unreadable"
        assert not plan.blocked

    def test_a_sound_file_is_placed_as_a_stem_with_its_own_length(
        self, planner: ConformPlanner, tmp_path: Path
    ) -> None:
        clip = make_clip(tmp_path, ClipSpec(name="a.mp4", frames=97))
        wav = make_wav(tmp_path, "v.wav", 2.0)
        voice = stem("v", status="ok", file=wav.name, sha256=sha256_of_file(wav))
        plan = self.plan(planner, tmp_path, [self.entry(clip)], [voice])
        placed = plan.stems[0]
        assert (placed.track, placed.start_frame, placed.frames) == (2, 0, 48)
        record = plan.media[-1]
        assert (record.kind, record.has_audio, record.audio_rate) == ("audio", True, 48000)
