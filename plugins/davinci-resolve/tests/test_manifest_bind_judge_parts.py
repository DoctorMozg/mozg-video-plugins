"""dvr-manifest bind, the judge's parts: specs, claims, verdicts, the qc list, the cache."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest
from bind_docs import (
    GENERATED,
    FakeProber,
    codes,
    entry_of,
    folder_claim,
    ledger_claim,
    skeleton_claim,
    stand_in,
)
from dvrkit.manifest_bind_io import StreamingHasher
from dvrkit.manifest_bind_judge import (
    CachedProber,
    Evidence,
    FileClaim,
    JudgeTools,
    Outcome,
    ShotJudge,
    ShotSpec,
    Source,
    Timeline,
    Verdict,
    VerdictKind,
    merge_claims,
)
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError
from probe_docs import healthy_media, healthy_video

TIMELINE = Timeline(24, (1920, 1080))


@pytest.fixture
def clips(tmp_path: Path) -> Path:
    folder = tmp_path / "clips"
    folder.mkdir()
    return folder


@pytest.fixture
def judge() -> ShotJudge:
    return ShotJudge(JudgeTools(FakeProber(), StreamingHasher()))


def exactly(message: str) -> str:
    """A `match` pattern that takes the whole message and nothing else."""
    return f"^{re.escape(message)}$"


class FlakyProber(FakeProber):
    """Finds ffprobe missing on the first call and works after that."""

    def __init__(self) -> None:
        super().__init__()
        self._down = True

    def probe(self, path: Path) -> MediaFacts:
        if self._down:
            self._down = False
            raise FfprobeUnavailableError("ffprobe is not installed")
        return super().probe(path)


class TestShotSpec:
    def test_the_defaults_say_no_sound_and_no_plan(self) -> None:
        spec = ShotSpec("s1", "still")

        assert (spec.audio_content, spec.planned_s, spec.clip_range) == ("none", None, None)

    @pytest.mark.parametrize("shot_id", ["", "   ", None, 5])
    def test_a_shot_needs_a_name(self, shot_id: object) -> None:
        with pytest.raises(ValueError, match="shot_id must be a non-empty text"):
            ShotSpec(shot_id, "generated")  # type: ignore[arg-type]

    @pytest.mark.parametrize("origin", ["", "movie", None, 3, "Generated"])
    def test_an_origin_must_be_one_the_contract_knows(self, origin: object) -> None:
        message = f"origin must be one of generated, footage, title, still, got {origin!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            ShotSpec("s1", origin)  # type: ignore[arg-type]

    @pytest.mark.parametrize("content", ["", "music", None, 1])
    def test_an_audio_content_must_be_one_the_contract_knows(self, content: object) -> None:
        allowed = "none, ambience, speech_lipsync, sync_sfx"
        message = f"audio_content must be one of {allowed}, got {content!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            ShotSpec("s1", "generated", audio_content=content)  # type: ignore[arg-type]

    @pytest.mark.parametrize("planned", [0, -1, 0.0, math.nan, math.inf, True, "5"])
    def test_a_plan_is_a_positive_number(self, planned: object) -> None:
        with pytest.raises(ValueError, match="planned_s must be a positive number"):
            ShotSpec("s1", "generated", planned_s=planned)  # type: ignore[arg-type]

    @pytest.mark.parametrize("origin", ["title", "still"])
    def test_a_window_belongs_to_footage_and_generated_shots_only(self, origin: str) -> None:
        message = f"clip_range belongs to footage and generated shots, and this one is {origin!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            ShotSpec("s1", origin, clip_range=(0.0, 1.0))  # type: ignore[arg-type]

    @pytest.mark.parametrize("clip_range", [(1.0,), (1.0, 2.0, 3.0), [1.0, 2.0], "ab", 5, ()])
    def test_a_range_is_a_pair(self, clip_range: object) -> None:
        message = f"clip_range must be (in_s, out_s), got {clip_range!r}"

        with pytest.raises(ValueError, match=exactly(message)):
            ShotSpec("f1", "footage", clip_range=clip_range)  # type: ignore[arg-type]

    @pytest.mark.parametrize("start", [-0.001, -1, math.nan, math.inf, True, None, "0"])
    def test_a_range_cannot_start_before_the_clip(self, start: object) -> None:
        with pytest.raises(ValueError, match="in_s must be a number, 0 or more"):
            ShotSpec("f1", "footage", clip_range=(start, 2.0))  # type: ignore[arg-type]

    @pytest.mark.parametrize("end", [0, 0.0, -1, math.nan, math.inf, True, None, "2"])
    def test_a_range_cannot_end_at_or_before_the_start_of_the_clip(self, end: object) -> None:
        with pytest.raises(ValueError, match="out_s must be a positive number"):
            ShotSpec("f1", "footage", clip_range=(0.0, end))  # type: ignore[arg-type]

    @pytest.mark.parametrize("clip_range", [(0, 1), (0.0, 0.001), (5.0, 1.0), (2.0, 2.0)])
    def test_a_range_that_runs_backwards_is_still_a_spec_and_is_judged_later(
        self, clip_range: tuple[float, float]
    ) -> None:
        assert ShotSpec("f1", "footage", clip_range=clip_range).clip_range == clip_range


class TestSpecOfAShot:
    def test_a_generated_shot_gives_its_origin_sound_and_plan(self) -> None:
        shot = {"shot_id": "s1", "origin": "generated", "audio_content": "ambience", "planned_s": 4}

        assert ShotSpec.from_shot(shot) == ShotSpec("s1", "generated", "ambience", 4.0)

    def test_a_shot_without_sound_or_plan_expects_neither(self) -> None:
        assert ShotSpec.from_shot({"shot_id": "s1", "origin": "still"}) == ShotSpec("s1", "still")

    def test_a_footage_shot_brings_the_range_of_its_clip(self) -> None:
        shot = {"shot_id": "f1", "origin": "footage", "in_s": 1, "out_s": 2.5, "planned_s": 1.5}

        assert ShotSpec.from_shot(shot).clip_range == (1.0, 2.5)

    @pytest.mark.parametrize(
        "extra",
        [{}, {"in_s": 1}, {"out_s": 2}, {"in_s": "1", "out_s": "2"}, {"in_s": None, "out_s": 2}],
    )
    def test_a_footage_shot_with_half_a_range_has_none(self, extra: dict[str, object]) -> None:
        shot = {"shot_id": "f1", "origin": "footage", "planned_s": 1.0, **extra}

        assert ShotSpec.from_shot(shot).clip_range is None

    @pytest.mark.parametrize("origin", ["title", "still"])
    def test_a_range_on_an_origin_without_windows_is_not_taken(self, origin: str) -> None:
        shot = {"shot_id": "s1", "origin": origin, "in_s": 1, "out_s": 2}

        assert ShotSpec.from_shot(shot).clip_range is None

    @pytest.mark.parametrize("planned", [None, "5", True, math.nan])
    def test_a_plan_that_is_no_number_is_left_out(self, planned: object) -> None:
        shot = {"shot_id": "s1", "origin": "generated", "planned_s": planned}

        assert ShotSpec.from_shot(shot).planned_s is None

    @pytest.mark.parametrize(
        ("shot", "message"),
        [
            ("s1", "shot must be an object, got 's1'"),
            ({"shot_id": "s1"}, "origin must be one of generated, footage, title, still, got None"),
            (
                {"shot_id": "s1", "origin": "generated", "audio_content": "loud"},
                "audio_content must be one of none, ambience, speech_lipsync, sync_sfx, got 'loud'",
            ),
            ({"origin": "generated"}, "shot_id must be a non-empty text, got None"),
        ],
    )
    def test_a_shot_the_schema_would_refuse_is_refused_by_name(
        self, shot: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            ShotSpec.from_shot(shot)  # type: ignore[arg-type]


class TestTimeline:
    def test_a_rate_and_a_size(self) -> None:
        timeline = Timeline(29.97, (1080, 1920))

        assert (timeline.fps, timeline.size) == (29.97, (1080, 1920))

    @pytest.mark.parametrize("fps", [0, -24, math.nan, math.inf, True, None, "24"])
    def test_a_rate_is_positive(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a positive number"):
            Timeline(fps, (1920, 1080))  # type: ignore[arg-type]

    @pytest.mark.parametrize("size", [(0, 1080), (1920,), (1.5, 2), "ab", None, (1920, 1080, 1)])
    def test_a_size_is_two_whole_numbers(self, size: object) -> None:
        with pytest.raises(ValueError, match="size must be"):
            Timeline(24, size)  # type: ignore[arg-type]


class TestFileClaim:
    PATH = Path("/media/s1.mp4")
    LEDGER_RULE = "a claim is the ledger's exactly when it carries a ledger entry"

    def test_a_claim_of_the_folder_needs_nothing_more(self) -> None:
        claim = FileClaim(self.PATH, "s1.mp4", 2, Source.FOLDER)

        assert (claim.entry, claim.ledger_sha256) == (None, None)

    @pytest.mark.parametrize("path", ["/media/s1.mp4", None, 5])
    def test_a_path_is_a_path(self, path: object) -> None:
        with pytest.raises(ValueError, match=exactly(f"path must be a Path, got {path!r}")):
            FileClaim(path, "s1.mp4", 1, Source.FOLDER)  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["", None, 5])
    def test_a_name_is_a_text_that_is_there(self, name: object) -> None:
        with pytest.raises(
            ValueError, match=exactly(f"name must be a non-empty text, got {name!r}")
        ):
            FileClaim(self.PATH, name, 1, Source.FOLDER)  # type: ignore[arg-type]

    def test_a_file_may_be_called_a_blank(self) -> None:
        assert FileClaim(self.PATH, " ", 1, Source.FOLDER).name == " "

    @pytest.mark.parametrize("attempt", [0, -1, True, 1.5, "1", None])
    def test_an_attempt_counts_from_one(self, attempt: object) -> None:
        with pytest.raises(ValueError, match="attempt must be a whole number, 1 or more"):
            FileClaim(self.PATH, "s1.mp4", attempt, Source.FOLDER)  # type: ignore[arg-type]

    def test_a_ledger_claim_needs_its_entry(self) -> None:
        with pytest.raises(ValueError, match=exactly(self.LEDGER_RULE)):
            FileClaim(self.PATH, "s1.mp4", 1, Source.LEDGER)

    @pytest.mark.parametrize("source", [Source.FOLDER, Source.SKELETON])
    def test_an_entry_belongs_to_a_claim_of_the_ledger_only(self, source: Source) -> None:
        with pytest.raises(ValueError, match=exactly(self.LEDGER_RULE)):
            FileClaim(self.PATH, "s1.mp4", 1, source, entry_of())

    @pytest.mark.parametrize("source", [Source.FOLDER, Source.SKELETON])
    def test_a_recorded_hash_belongs_to_a_claim_of_the_ledger_only(self, source: Source) -> None:
        message = "only a claim of the ledger has a hash the ledger recorded"
        with pytest.raises(ValueError, match=exactly(message)):
            FileClaim(self.PATH, "s1.mp4", 1, source, None, "a" * 64)

    def test_the_sources_weigh_in_this_order(self) -> None:
        assert Source.FOLDER < Source.SKELETON < Source.LEDGER

    def test_the_rank_goes_by_source_then_attempt_then_state_then_entry(self) -> None:
        fetched = entry_of("fetched", index=3)
        verified = entry_of("verified", index=4)
        ranks = [
            FileClaim(self.PATH, "a", 9, Source.FOLDER).rank,
            FileClaim(self.PATH, "a", 1, Source.SKELETON).rank,
            FileClaim(self.PATH, "a", 1, Source.LEDGER, fetched).rank,
            FileClaim(self.PATH, "a", 1, Source.LEDGER, verified).rank,
            FileClaim(self.PATH, "a", 2, Source.LEDGER, entry_of("failed", attempt=2)).rank,
        ]

        assert ranks[:4] == sorted(ranks[:4])
        assert ranks[3] > ranks[2] > ranks[1] > ranks[0]
        assert ranks[4] > ranks[3]


class TestMergingClaims:
    PATH = Path("/media/s1.mp4")

    def test_a_file_named_by_three_sources_stays_as_the_ledger_has_it(self) -> None:
        entry = entry_of("verified", attempt=3)
        folder = FileClaim(self.PATH, "s1.mp4", 1, Source.FOLDER)
        skeleton = FileClaim(self.PATH, "s1.mp4", 2, Source.SKELETON)
        ledger = FileClaim(self.PATH, "s1.mp4", 3, Source.LEDGER, entry)

        assert merge_claims([folder, skeleton, ledger]) == [ledger]
        assert merge_claims([ledger, skeleton, folder]) == [ledger]

    def test_of_two_claims_of_one_source_the_later_attempt_stays(self) -> None:
        early = FileClaim(self.PATH, "s1.mp4", 1, Source.FOLDER)
        late = FileClaim(self.PATH, "s1.mp4", 2, Source.FOLDER)

        assert merge_claims([early, late]) == [late]
        assert merge_claims([late, early]) == [late]

    def test_of_two_entries_of_one_attempt_the_better_state_stays(self) -> None:
        fetched = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("fetched", index=5))
        verified = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("verified", index=2))

        assert merge_claims([fetched, verified]) == [verified]
        assert merge_claims([verified, fetched]) == [verified]

    def test_of_two_entries_of_one_state_the_later_stays(self) -> None:
        early = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("verified", index=2))
        late = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("verified", index=7))

        assert merge_claims([early, late]) == [late]
        assert merge_claims([late, early]) == [late]

    def test_a_delivery_stays_over_a_later_entry_that_delivered_nothing(self) -> None:
        delivered = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("fetched", index=2))
        failed = FileClaim(self.PATH, "a", 1, Source.LEDGER, entry_of("failed", index=5))

        assert merge_claims([delivered, failed]) == [delivered]
        assert merge_claims([failed, delivered]) == [delivered]

    def test_of_two_claims_that_weigh_the_same_the_first_stays(self) -> None:
        first = FileClaim(self.PATH, "s1.mp4", 1, Source.FOLDER)
        alias = FileClaim(self.PATH, "link.mp4", 1, Source.FOLDER)

        assert merge_claims([first, alias]) == [first]
        assert merge_claims([alias, first]) == [alias]

    def test_different_files_all_stay_in_the_order_they_first_came(self) -> None:
        claims = [FileClaim(Path(f"/media/{name}"), name, 1, Source.FOLDER) for name in "bca"]

        assert merge_claims(claims) == claims

    def test_a_stream_of_claims_works_as_well_as_a_list(self) -> None:
        claim = FileClaim(self.PATH, "s1.mp4", 1, Source.FOLDER)

        assert merge_claims(iter([claim, claim])) == [claim]

    def test_nothing_gives_nothing(self) -> None:
        assert merge_claims([]) == []


class TestVerdicts:
    @pytest.mark.parametrize(
        ("kind", "status"),
        [
            (VerdictKind.USABLE, "ok"),
            (VerdictKind.REDO, "refused"),
            (VerdictKind.BLOCKED, "refused"),
            (VerdictKind.PROBE_FAILED, "refused"),
            (VerdictKind.UNREADABLE, "refused"),
            (VerdictKind.RANGE_INVALID, "refused"),
            (VerdictKind.AMBIGUOUS, "refused"),
            (VerdictKind.PROVIDER_REFUSED, "refused"),
            (VerdictKind.NOT_FOUND, "missing"),
            (VerdictKind.ENDED, "missing"),
            (VerdictKind.NOT_FETCHED, "missing"),
        ],
    )
    def test_every_kind_has_a_status(self, kind: VerdictKind, status: str) -> None:
        verdict = Verdict(1, kind, "why")

        assert verdict.status == status
        assert verdict.usable is (kind is VerdictKind.USABLE)

    def test_there_is_no_kind_without_a_status(self) -> None:
        assert len(VerdictKind) == 11


class TestSentences:
    def test_a_shot_that_plays_and_beat_nothing_has_nothing_to_say(self) -> None:
        assert Outcome(Verdict(1, VerdictKind.USABLE, "")).sentences == ()

    def test_a_shot_that_plays_names_the_attempts_it_was_chosen_over(self) -> None:
        outcome = Outcome(
            Verdict(1, VerdictKind.USABLE, ""),
            (
                Verdict(3, VerdictKind.ENDED, "the ledger says failed"),
                Verdict(2, VerdictKind.NOT_FETCHED, "the ledger says pending, not fetched yet"),
            ),
        )

        assert outcome.sentences == (
            "Attempt 3 was passed over: the ledger says failed.",
            "Attempt 2 was passed over: the ledger says pending, not fetched yet.",
        )

    def test_a_shot_that_does_not_play_says_why_first(self) -> None:
        outcome = Outcome(
            Verdict(2, VerdictKind.ENDED, "the ledger says failed"),
            (Verdict(1, VerdictKind.ENDED, "the ledger says cancelled"),),
        )

        assert outcome.sentences == (
            "The ledger says failed.",
            "Attempt 1 was passed over: the ledger says cancelled.",
        )

    @pytest.mark.parametrize(
        ("reason", "sentence"),
        [
            ("a b", "A b."),
            ("'s1.mp4' is gone", "'s1.mp4' is gone."),
            ("Ünder", "Ünder."),
            ("é…", "É…."),
        ],
    )
    def test_a_reason_becomes_a_sentence(self, reason: str, sentence: str) -> None:
        assert Outcome(Verdict(1, VerdictKind.ENDED, reason)).sentences == (sentence,)


class TestTheQcList:
    def judged(
        self, judge: ShotJudge, spec: ShotSpec, clips: Path, name: str = "s1.mp4"
    ) -> Verdict:
        outcome = judge.judge(spec, Evidence((folder_claim(stand_in(clips, name)),)))
        assert outcome is not None
        return outcome.chosen

    def test_a_clean_clip_at_the_rate_and_size_of_the_project_has_no_findings(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        verdict = self.judged(judge, GENERATED, clips)

        assert judge.qc(GENERATED, verdict, TIMELINE) == ()

    def test_the_rate_of_the_project_decides_whether_the_clip_needs_a_retime(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        verdict = self.judged(judge, GENERATED, clips)

        at_30 = judge.qc(GENERATED, verdict, Timeline(30, (1920, 1080)))
        at_24 = judge.qc(GENERATED, verdict, Timeline(24, (1920, 1080)))

        assert codes(at_30) == [("warn", "frame_rate_not_timeline")]
        assert at_24 == ()

    def test_the_size_of_the_project_decides_whether_the_shape_differs(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        verdict = self.judged(judge, GENERATED, clips)

        findings = judge.qc(GENERATED, verdict, Timeline(24, (1080, 1920)))

        assert ("warn", "aspect_differs") in codes(findings)

    def test_fails_come_first_and_each_group_keeps_its_order(self, clips: Path) -> None:
        facts = healthy_media(video=healthy_video(frames=60, frames_claimed=60))
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": facts}), StreamingHasher()))
        spec = ShotSpec("s1", "generated", planned_s=5.0)
        entry = entry_of("verified")
        path = stand_in(clips, "s1.mp4")
        outcome = judge.judge(spec, Evidence((ledger_claim(path, entry, "d" * 64),), (entry,)))
        assert outcome is not None

        findings = judge.qc(spec, outcome.chosen, Timeline(30, (1920, 1080)))

        assert codes(findings) == [
            ("fail", "frames_off_plan"),
            ("warn", "ledger_hash_mismatch"),
            ("warn", "frame_rate_not_timeline"),
        ]

    def test_a_fail_of_bind_leads_the_warnings_of_the_probe(self, clips: Path) -> None:
        judge = ShotJudge(JudgeTools(FakeProber(), StreamingHasher()))
        spec = ShotSpec("f1", "footage", clip_range=(0.0, 60.0))
        outcome = judge.judge(spec, Evidence((folder_claim(stand_in(clips, "cam.mov")),)))
        assert outcome is not None

        findings = judge.qc(spec, outcome.chosen, Timeline(30, (1920, 1080)))

        assert codes(findings) == [
            ("fail", "source_range_invalid"),
            ("warn", "frame_rate_not_timeline"),
        ]

    def test_a_verdict_without_facts_has_only_what_bind_found(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        outcome = judge.judge(GENERATED, Evidence((folder_claim(clips / "gone.mp4"),)))
        assert outcome is not None

        findings = judge.qc(GENERATED, outcome.chosen, TIMELINE)

        assert findings == outcome.chosen.findings
        assert codes(findings) == [("fail", "file_not_found")]

    def test_an_unreadable_file_has_its_one_finding(self, clips: Path) -> None:
        broken = ProbeError("'s1.mp4' is empty (0 bytes)")
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": broken}), StreamingHasher()))
        verdict = self.judged(judge, GENERATED, clips)

        assert codes(judge.qc(GENERATED, verdict, TIMELINE)) == [("fail", "unreadable")]

    def test_the_findings_of_the_probe_are_not_in_the_verdict(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        verdict = self.judged(judge, GENERATED, clips)

        assert verdict.findings == ()
        assert judge.qc(GENERATED, verdict, Timeline(30, (1920, 1080))) != ()

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (("s1", "verdict", "timeline"), "spec must be a ShotSpec, got 's1'"),
            ((GENERATED, "verdict", "timeline"), "verdict must be a Verdict, got 'verdict'"),
            (
                (GENERATED, Verdict(1, VerdictKind.ENDED, "x"), None),
                "timeline must be a Timeline, got None",
            ),
        ],
    )
    def test_wrong_arguments_are_refused_by_name(
        self, judge: ShotJudge, args: tuple[object, ...], message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            judge.qc(*args)  # type: ignore[arg-type]


class TestTheCallsOfTheJudge:
    @pytest.mark.parametrize(
        ("spec", "evidence", "message"),
        [
            ("s1", Evidence(), "spec must be a ShotSpec or a StemSpec, got 's1'"),
            (None, Evidence(), "spec must be a ShotSpec or a StemSpec, got None"),
            (GENERATED, None, "evidence must be an Evidence, got None"),
            (GENERATED, (), "evidence must be an Evidence, got a tuple"),
        ],
    )
    def test_wrong_arguments_are_refused_by_name(
        self, judge: ShotJudge, spec: object, evidence: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            judge.judge(spec, evidence)  # type: ignore[arg-type]

    def test_a_skeleton_claim_alone_is_a_claim_like_any_other(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        outcome = judge.judge(GENERATED, Evidence((skeleton_claim(stand_in(clips, "s1.mp4"), 2),)))

        assert outcome is not None
        assert outcome.chosen.attempt == 2


class TestTheProbeCache:
    @pytest.fixture
    def inner(self) -> FakeProber:
        return FakeProber({"bad.mov": ProbeError("'bad.mov' is empty (0 bytes)")})

    def test_a_path_is_probed_once_and_the_answer_is_shared(
        self, inner: FakeProber, tmp_path: Path
    ) -> None:
        cache = CachedProber(inner)

        first, second = cache.probe(tmp_path / "a.mov"), cache.probe(tmp_path / "a.mov")

        assert first is second
        assert inner.calls == [tmp_path / "a.mov"]

    def test_each_path_is_probed_on_its_own(self, inner: FakeProber, tmp_path: Path) -> None:
        cache = CachedProber(inner)

        paths = [cache.probe(tmp_path / name).path for name in ("a.mov", "b.mov", "a.mov")]

        assert [path.name for path in paths] == ["a.mov", "b.mov", "a.mov"]
        assert inner.names == ["a.mov", "b.mov"]

    def test_a_failure_is_remembered_and_raised_again_each_time(
        self, inner: FakeProber, tmp_path: Path
    ) -> None:
        cache = CachedProber(inner)

        with pytest.raises(ProbeError) as first:
            cache.probe(tmp_path / "bad.mov")
        with pytest.raises(ProbeError) as second:
            cache.probe(tmp_path / "bad.mov")

        assert str(first.value) == str(second.value) == "'bad.mov' is empty (0 bytes)"
        assert inner.names == ["bad.mov"]

    def test_a_missing_ffprobe_is_not_remembered_as_the_answer_for_a_file(
        self, tmp_path: Path
    ) -> None:
        cache = CachedProber(FlakyProber())

        with pytest.raises(FfprobeUnavailableError):
            cache.probe(tmp_path / "a.mov")

        assert cache.probe(tmp_path / "a.mov").path == tmp_path / "a.mov"
