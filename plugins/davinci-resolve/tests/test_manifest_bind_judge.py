"""dvr-manifest bind, the judge: one file, one attempt, and what the ledger alone can say."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import pytest
from bind_docs import (
    GENERATED,
    FakeProber,
    codes,
    entry_of,
    folder_claim,
    ledger_claim,
    outcome_of,
    skeleton_claim,
    sound_only,
    stand_in,
)
from dvrkit.manifest_bind_io import StreamingHasher
from dvrkit.manifest_bind_judge import (
    Evidence,
    JudgeTools,
    ShotJudge,
    ShotSpec,
    StemSpec,
    VerdictKind,
)
from dvrkit.manifest_bind_ledger import (
    DELIVERED_STATES,
    ENDED_STATES,
    WAITING_STATES,
)
from dvrkit.probe import FfprobeUnavailableError, MediaFacts, ProbeError
from dvrkit.probe_rules import Expectation, ProbeRules, QcFinding
from probe_docs import healthy_media, healthy_video

VOICE = StemSpec("narration_s01")
PROBE_PREFIX = "the probe fails the file (no_video): "


class WordyRules(ProbeRules):
    """A rule set whose one finding is far longer than a line."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        return (QcFinding("fail", "no_video", "word " * 200),)


@pytest.fixture
def clips(tmp_path: Path) -> Path:
    folder = tmp_path / "clips"
    folder.mkdir()
    return folder


@pytest.fixture
def prober() -> FakeProber:
    return FakeProber()


@pytest.fixture
def judge(prober: FakeProber) -> ShotJudge:
    return ShotJudge(JudgeTools(prober, StreamingHasher()))


class TestAFileThatPlays:
    def test_a_healthy_file_is_ok_and_carries_what_was_found(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        path = stand_in(clips, "s1.mp4")

        outcome = outcome_of(judge, claims=(folder_claim(path),))

        verdict = outcome.chosen
        assert (verdict.kind, verdict.status, verdict.usable) == (VerdictKind.USABLE, "ok", True)
        assert verdict.attempt == 1
        assert verdict.claim == folder_claim(path)
        assert verdict.sha256 == hashlib.sha256(b"s1.mp4").hexdigest()
        assert verdict.facts == healthy_media(path=path.resolve())
        assert (verdict.findings, verdict.producer, verdict.frames) == ((), None, None)
        assert (verdict.reason, outcome.passed_over, outcome.sentences) == ("", (), ())

    def test_the_hash_is_that_of_the_bytes(self, judge: ShotJudge, clips: Path) -> None:
        path = stand_in(clips, "s1.mp4", b"\x00\x01 some bytes \xff")

        verdict = outcome_of(judge, claims=(folder_claim(path),)).chosen

        assert verdict.sha256 == hashlib.sha256(b"\x00\x01 some bytes \xff").hexdigest()

    def test_the_prober_gets_the_path_of_the_claim_and_nothing_else(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        path = stand_in(clips, "s1.mp4")
        stand_in(clips, "s2.mp4")

        outcome_of(judge, claims=(folder_claim(path),))

        assert prober.calls == [path.resolve()]

    def test_warnings_of_the_probe_do_not_refuse_a_file(self, clips: Path) -> None:
        odd = healthy_media(video=healthy_video(width=853, height=481, frames=121))
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": odd}), StreamingHasher()))

        verdict = outcome_of(judge, claims=(folder_claim(stand_in(clips, "s1.mp4")),)).chosen

        assert verdict.status == "ok"

    @pytest.mark.parametrize("name", ["кадр 1.mp4", "a b  c.mov", "x'y.mkv", "ü.webm", "-s.m4v"])
    def test_unicode_spaces_and_quotes_in_a_name_do_no_harm(
        self, judge: ShotJudge, clips: Path, name: str
    ) -> None:
        path = stand_in(clips, name)

        verdict = outcome_of(judge, claims=(folder_claim(path),)).chosen

        assert verdict.status == "ok"
        assert verdict.claim is not None
        assert verdict.claim.name == name

    def test_a_planned_length_that_the_clip_meets_passes(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        spec = ShotSpec("s1", "generated", planned_s=5.0)

        verdict = outcome_of(judge, spec, (folder_claim(stand_in(clips, "s1.mp4")),)).chosen

        assert verdict.status == "ok"


class TestAFileTheProbeFails:
    @pytest.mark.parametrize(
        ("facts", "spec", "code", "part"),
        [
            (
                healthy_media(kind="audio", video=None, video_streams=0),
                GENERATED,
                "no_video",
                "sound and no picture",
            ),
            (
                healthy_media(kind="image"),
                GENERATED,
                "no_video",
                "the file is a picture",
            ),
            (
                healthy_media(video=healthy_video(frames=60)),
                ShotSpec("s1", "generated", planned_s=5.0),
                "frames_off_plan",
                "60 frames",
            ),
            (
                healthy_media(video=healthy_video(frames=0)),
                GENERATED,
                "no_frames",
                "0 frames",
            ),
            (
                healthy_media(audio=None, audio_streams=0),
                ShotSpec("s1", "generated", audio_content="speech_lipsync"),
                "audio_missing",
                "no sound stream",
            ),
        ],
        ids=[
            "no picture",
            "a picture for a generated shot",
            "off the plan",
            "no frames",
            "no sound",
        ],
    )
    def test_a_fail_of_the_probe_refuses_the_file_and_keeps_it(
        self, clips: Path, facts: MediaFacts, spec: ShotSpec, code: str, part: str
    ) -> None:
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": facts}), StreamingHasher()))
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(judge, spec, (folder_claim(path),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.PROBE_FAILED, "refused")
        assert verdict.reason.startswith(f"the probe fails the file ({code}): ")
        assert part in verdict.reason
        assert verdict.claim == folder_claim(path)
        assert verdict.sha256 == hashlib.sha256(b"s1.mp4").hexdigest()
        assert verdict.facts is not None

    def test_the_message_of_the_probe_is_cut_to_what_a_line_holds(self, clips: Path) -> None:
        judge = ShotJudge(JudgeTools(FakeProber(), StreamingHasher(), WordyRules()))

        reason = outcome_of(judge, claims=(folder_claim(stand_in(clips, "s1.mp4")),)).chosen.reason

        assert reason.startswith(PROBE_PREFIX + "word word")
        assert reason.endswith("…")
        assert len(reason) == len(PROBE_PREFIX) + 120

    def test_the_first_fail_is_the_reason_when_there_are_two(self, clips: Path) -> None:
        both = healthy_media(video=healthy_video(frames=60), audio=None, audio_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": both}), StreamingHasher()))
        spec = ShotSpec("s1", "generated", audio_content="ambience", planned_s=5.0)

        reason = outcome_of(judge, spec, (folder_claim(stand_in(clips, "s1.mp4")),)).chosen.reason

        assert reason.startswith("the probe fails the file (frames_off_plan)")

    def test_a_fail_that_is_a_footage_matter_is_not_one_for_a_generated_shot(
        self, clips: Path
    ) -> None:
        # frames_off_plan is skipped for footage, which plans a range of a longer file.
        short = healthy_media(video=healthy_video(frames=60))
        judge = ShotJudge(JudgeTools(FakeProber({"c.mov": short}), StreamingHasher()))
        spec = ShotSpec("f1", "footage", planned_s=5.0)

        verdict = outcome_of(judge, spec, (folder_claim(stand_in(clips, "c.mov")),)).chosen

        assert verdict.status == "ok"

    def test_a_still_is_fine_for_a_still_shot_and_a_fail_for_a_generated_one(
        self, clips: Path
    ) -> None:
        picture = healthy_media(kind="image", video=healthy_video(frames=1, duration_s=None))
        judge = ShotJudge(JudgeTools(FakeProber({"p.png": picture}), StreamingHasher()))
        path = stand_in(clips, "p.png")

        as_still = outcome_of(judge, ShotSpec("s1", "still"), (folder_claim(path),)).chosen
        as_clip = outcome_of(judge, ShotSpec("s1", "generated"), (folder_claim(path),)).chosen

        assert (as_still.status, as_clip.status) == ("ok", "refused")


class TestAFileThatCannotBeRead:
    def test_a_file_the_probe_cannot_make_anything_of_is_refused_with_its_hash(
        self, clips: Path
    ) -> None:
        broken = ProbeError("ffprobe could not read 's1.mp4': moov atom not found")
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": broken}), StreamingHasher()))
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(judge, claims=(folder_claim(path),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.UNREADABLE, "refused")
        assert verdict.reason == "ffprobe could not read 's1.mp4': moov atom not found"
        assert codes(verdict.findings) == [("fail", "unreadable")]
        assert verdict.findings[0].message == verdict.reason
        assert verdict.claim == folder_claim(path)
        assert verdict.sha256 == hashlib.sha256(b"s1.mp4").hexdigest()
        assert verdict.facts is None

    def test_a_reason_that_is_endless_is_cut_to_what_a_line_holds(self, clips: Path) -> None:
        broken = ProbeError("x" * 500)
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": broken}), StreamingHasher()))

        verdict = outcome_of(judge, claims=(folder_claim(stand_in(clips, "s1.mp4")),)).chosen

        assert verdict.reason == "x" * 199 + "…"
        assert verdict.findings[0].message == verdict.reason

    def test_a_missing_ffprobe_stops_the_run_and_is_not_a_verdict(self, clips: Path) -> None:
        down = FfprobeUnavailableError("ffprobe is not installed")
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": down}), StreamingHasher()))

        with pytest.raises(FfprobeUnavailableError, match="not installed"):
            judge.judge(GENERATED, Evidence((folder_claim(stand_in(clips, "s1.mp4")),)))

    def test_a_file_that_cannot_be_hashed_is_refused_without_a_file_to_name(
        self, prober: FakeProber, clips: Path
    ) -> None:
        folder_as_file = clips / "s1.mp4"
        folder_as_file.mkdir()
        judge = ShotJudge(JudgeTools(prober, StreamingHasher()))

        verdict = outcome_of(judge, claims=(folder_claim(folder_as_file),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.UNREADABLE, "refused")
        assert verdict.reason == "'s1.mp4' cannot be read: Is a directory"
        assert codes(verdict.findings) == [("fail", "unreadable")]
        assert (verdict.claim, verdict.sha256, verdict.facts) == (None, None, None)
        assert prober.calls == []

    def test_the_ledger_state_is_added_to_why_a_file_cannot_be_read(self, clips: Path) -> None:
        broken = ProbeError("'s1.mp4' is empty (0 bytes)")
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": broken}), StreamingHasher()))
        path = stand_in(clips, "s1.mp4", b"")

        verdict = outcome_of(
            judge, claims=(folder_claim(path),), entries=(entry_of("failed"),)
        ).chosen

        assert verdict.reason == "'s1.mp4' is empty (0 bytes); the ledger says failed"


class TestAFileThatIsNotThere:
    def test_a_listed_file_that_is_absent_is_missing_and_says_so(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        verdict = outcome_of(judge, claims=(skeleton_claim(clips / "s1.mp4"),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.NOT_FOUND, "missing")
        assert verdict.reason == "'s1.mp4' is listed but not there"
        assert codes(verdict.findings) == [("fail", "file_not_found")]
        assert verdict.findings[0].message == verdict.reason
        assert (verdict.claim, verdict.sha256, verdict.facts) == (None, None, None)
        assert prober.calls == []

    def test_several_absent_files_are_counted_and_the_first_in_natural_order_is_named(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims = tuple(folder_claim(clips / name) for name in ("s10.mp4", "s2.mp4", "s3.mp4"))

        verdict = outcome_of(judge, claims=claims).chosen

        assert verdict.reason == "'s2.mp4' and 2 more are listed but not there"

    def test_a_link_to_nothing_is_a_file_that_is_not_there(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        (clips / "s1.mp4").symlink_to(clips / "gone.mp4")

        verdict = outcome_of(judge, claims=(folder_claim(clips / "s1.mp4"),)).chosen

        assert verdict.kind is VerdictKind.NOT_FOUND

    def test_a_link_that_loops_is_a_file_that_is_not_there(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        (clips / "s1.mp4").symlink_to(clips / "s1.mp4")

        verdict = outcome_of(judge, claims=(folder_claim(clips / "s1.mp4"),)).chosen

        assert verdict.kind is VerdictKind.NOT_FOUND

    def test_the_ledger_state_is_added_to_why_the_file_is_not_there(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        verdict = outcome_of(
            judge, claims=(folder_claim(clips / "s1.mp4"),), entries=(entry_of("pending"),)
        ).chosen

        assert verdict.reason == "'s1.mp4' is listed but not there; the ledger says pending"

    def test_the_last_entry_of_the_attempt_gives_the_ledger_state(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entries = (entry_of("pending", index=0), entry_of("failed", index=1))

        verdict = outcome_of(
            judge, claims=(folder_claim(clips / "s1.mp4"),), entries=entries
        ).chosen

        assert verdict.reason == "'s1.mp4' is listed but not there; the ledger says failed"

    def test_a_name_that_is_hostile_stays_on_one_line(self, judge: ShotJudge, clips: Path) -> None:
        verdict = outcome_of(judge, claims=(folder_claim(clips / "a\nb\x1b[31m.mp4"),)).chosen

        assert "\n" not in verdict.reason
        assert "\x1b" not in verdict.reason

    def test_one_absent_claim_does_not_hide_a_present_one(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims = (folder_claim(clips / "gone.mp4"), folder_claim(stand_in(clips, "s1.mp4")))

        verdict = outcome_of(judge, claims=claims).chosen

        assert verdict.status == "ok"
        assert verdict.claim is not None
        assert verdict.claim.name == "s1.mp4"


class TestTwoFilesForOneAttempt:
    def test_two_files_refuse_the_shot_and_both_are_named(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        claims = (
            folder_claim(stand_in(clips, "s1.mp4")),
            folder_claim(stand_in(clips, "s1_a1.mov")),
        )

        verdict = outcome_of(judge, claims=claims).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.AMBIGUOUS, "refused")
        assert verdict.reason == "two files bind to attempt 1: 's1.mp4' and 's1_a1.mov'"
        assert codes(verdict.findings) == [("fail", "ambiguous_files")]
        assert verdict.findings[0].message == verdict.reason
        assert (verdict.claim, verdict.sha256, verdict.facts) == (None, None, None)
        assert prober.calls == []

    def test_the_names_come_in_natural_order_whatever_the_order_of_the_claims(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims = (folder_claim(stand_in(clips, "x10.mp4")), folder_claim(stand_in(clips, "x2.mp4")))

        verdict = outcome_of(judge, claims=claims).chosen

        assert verdict.reason == "two files bind to attempt 1: 'x2.mp4' and 'x10.mp4'"

    def test_three_files_are_counted(self, judge: ShotJudge, clips: Path) -> None:
        names = ("c.mp4", "a.mp4", "b.mp4")
        claims = tuple(folder_claim(stand_in(clips, name)) for name in names)

        verdict = outcome_of(judge, claims=claims).chosen

        assert verdict.reason == "3 files bind to attempt 1: 'a.mp4', 'b.mp4' and 1 more"

    def test_the_attempt_is_the_one_the_files_share(self, judge: ShotJudge, clips: Path) -> None:
        claims = tuple(folder_claim(stand_in(clips, name), 4) for name in ("a.mp4", "b.mp4"))

        verdict = outcome_of(judge, claims=claims).chosen

        assert verdict.attempt == 4
        assert verdict.reason.startswith("two files bind to attempt 4: ")

    def test_one_file_named_by_two_sources_is_one_file(self, judge: ShotJudge, clips: Path) -> None:
        path = stand_in(clips, "s1.mp4")
        entry = entry_of("verified")

        verdict = outcome_of(
            judge, claims=(folder_claim(path), ledger_claim(path, entry)), entries=(entry,)
        ).chosen

        assert verdict.status == "ok"

    def test_two_names_of_one_file_through_a_link_are_one_file(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        real = stand_in(clips, "real.mp4")
        (clips / "s1.mp4").symlink_to(real)

        verdict = outcome_of(
            judge, claims=(folder_claim(real), folder_claim(clips / "s1.mp4"))
        ).chosen

        assert verdict.status == "ok"

    def test_each_refusal_is_logged(
        self, judge: ShotJudge, clips: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        claims = (folder_claim(stand_in(clips, "a.mp4")), folder_claim(stand_in(clips, "b.mp4")))

        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_judge"):
            outcome_of(judge, claims=claims)

        assert [r.getMessage() for r in caplog.records] == [
            "shot 's1': two files bind to attempt 1: 'a.mp4' and 'b.mp4'"
        ]


class TestSeveralAttempts:
    def test_the_highest_attempt_that_plays_wins_and_the_others_are_not_probed(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        claims = tuple(
            folder_claim(stand_in(clips, f"s1_a{number}.mp4"), number) for number in (1, 3, 2)
        )

        outcome = outcome_of(judge, claims=claims)

        assert outcome.chosen.attempt == 3
        assert outcome.passed_over == ()
        assert prober.names == ["s1_a3.mp4"]

    def test_a_later_attempt_that_failed_yields_to_an_earlier_one_that_plays(
        self, clips: Path
    ) -> None:
        silent = healthy_media(kind="audio", video=None, video_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"s1_a2.mp4": silent}), StreamingHasher()))
        claims = (
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
        )

        outcome = outcome_of(judge, claims=claims)

        assert outcome.chosen.attempt == 1
        assert outcome.chosen.status == "ok"
        assert [verdict.attempt for verdict in outcome.passed_over] == [2]
        assert outcome.sentences == (
            "Attempt 2 was passed over: the probe fails the file (no_video): "
            "the file holds sound and no picture.",
        )

    def test_a_later_attempt_the_ledger_calls_failed_yields_to_a_verified_earlier_one(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        first = entry_of("verified", attempt=1, index=0)
        second = entry_of("failed", attempt=2, index=1)
        path = stand_in(clips, "s1.mp4")

        outcome = outcome_of(judge, claims=(ledger_claim(path, first),), entries=(first, second))

        assert outcome.chosen.attempt == 1
        assert outcome.chosen.producer == first
        assert outcome.sentences == ("Attempt 2 was passed over: the ledger says failed.",)

    def test_a_later_attempt_not_fetched_yet_is_passed_over_and_says_so(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        pending = entry_of("pending", attempt=2, index=1)
        claims = (folder_claim(stand_in(clips, "s1.mp4"), 1),)

        outcome = outcome_of(judge, claims=claims, entries=(pending,))

        assert outcome.sentences == (
            "Attempt 2 was passed over: the ledger says pending, not fetched yet.",
        )

    def test_nothing_that_plays_leaves_the_newest_attempt_as_the_shot(self, clips: Path) -> None:
        silent = healthy_media(kind="audio", video=None, video_streams=0)
        answers = {"s1_a1.mp4": silent, "s1_a2.mp4": silent}
        judge = ShotJudge(JudgeTools(FakeProber(answers), StreamingHasher()))
        claims = (
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
        )

        outcome = outcome_of(judge, claims=claims)

        assert outcome.chosen.attempt == 2
        assert outcome.chosen.status == "refused"
        assert [verdict.attempt for verdict in outcome.passed_over] == [1]
        assert [sentence[:34] for sentence in outcome.sentences] == [
            "The probe fails the file (no_video",
            "Attempt 1 was passed over: the pro",
        ]

    def test_an_unclear_newest_attempt_is_the_shots_problem_and_older_ones_stay_unread(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        claims = (
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
            folder_claim(stand_in(clips, "s1_a2.mov"), 2),
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
        )

        outcome = outcome_of(judge, claims=claims)

        assert outcome.chosen.kind is VerdictKind.AMBIGUOUS
        assert outcome.passed_over == ()
        assert prober.calls == []

    def test_an_unclear_older_attempt_does_not_matter_when_a_newer_one_plays(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims = (
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
            folder_claim(stand_in(clips, "s1_a1.mov"), 1),
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
        )

        outcome = outcome_of(judge, claims=claims)

        assert (outcome.chosen.attempt, outcome.chosen.status) == (2, "ok")

    def test_an_unclear_attempt_between_two_is_passed_over_when_the_oldest_plays(
        self, clips: Path
    ) -> None:
        silent = healthy_media(kind="audio", video=None, video_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"s1_a3.mp4": silent}), StreamingHasher()))
        claims = (
            folder_claim(stand_in(clips, "s1_a3.mp4"), 3),
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
            folder_claim(stand_in(clips, "s1_a2.mov"), 2),
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
        )

        outcome = outcome_of(judge, claims=claims)

        assert outcome.chosen.attempt == 1
        assert [verdict.attempt for verdict in outcome.passed_over] == [3, 2]
        assert outcome.sentences[1] == (
            "Attempt 2 was passed over: two files bind to attempt 2: 's1_a2.mov' and 's1_a2.mp4'."
        )

    def test_attempt_numbers_may_have_gaps(self, judge: ShotJudge, clips: Path) -> None:
        claims = (
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
            folder_claim(stand_in(clips, "s1_a7.mp4"), 7),
        )

        assert outcome_of(judge, claims=claims).chosen.attempt == 7

    def test_a_pass_over_is_logged(self, clips: Path, caplog: pytest.LogCaptureFixture) -> None:
        silent = healthy_media(kind="audio", video=None, video_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"s1_a2.mp4": silent}), StreamingHasher()))
        claims = (
            folder_claim(stand_in(clips, "s1_a1.mp4"), 1),
            folder_claim(stand_in(clips, "s1_a2.mp4"), 2),
        )

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_judge"):
            outcome_of(judge, claims=claims)

        assert "shot 's1': attempt 1 counts, over [2]" in [r.getMessage() for r in caplog.records]


class TestWhatTheLedgerSaysAlone:
    @pytest.mark.parametrize("state", DELIVERED_STATES)
    def test_a_delivery_without_a_file_is_missing_and_says_so(
        self, judge: ShotJudge, state: str
    ) -> None:
        entry = entry_of(state)

        verdict = outcome_of(judge, entries=(entry,)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.NOT_FOUND, "missing")
        assert verdict.reason == f"the ledger says {state} but lists no file"
        assert codes(verdict.findings) == [("fail", "file_not_found")]
        assert verdict.producer == entry

    def test_a_refusal_names_the_kind_of_error_and_nothing_else(self, judge: ShotJudge) -> None:
        verdict = outcome_of(
            judge, entries=(entry_of("refused", error_kind="content_policy"),)
        ).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.PROVIDER_REFUSED, "refused")
        assert verdict.reason == (
            "the provider refused the request, with error kind 'content_policy' in the ledger"
        )
        assert codes(verdict.findings) == [("fail", "provider_refused")]
        assert verdict.findings[0].message == verdict.reason
        assert (verdict.claim, verdict.sha256, verdict.facts) == (None, None, None)

    def test_a_refusal_without_a_kind_says_that(self, judge: ShotJudge) -> None:
        verdict = outcome_of(judge, entries=(entry_of("refused"),)).chosen

        assert (
            verdict.reason == "the provider refused the request, with no error kind in the ledger"
        )

    def test_a_hostile_error_kind_stays_on_one_line(self, judge: ShotJudge) -> None:
        verdict = outcome_of(judge, entries=(entry_of("refused", error_kind="a\nb\x1b[0m"),)).chosen

        assert "\n" not in verdict.reason
        assert "\x1b" not in verdict.reason

    @pytest.mark.parametrize("state", ENDED_STATES)
    def test_a_submission_that_ended_without_a_file_is_missing(
        self, judge: ShotJudge, state: str
    ) -> None:
        verdict = outcome_of(judge, entries=(entry_of(state),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.ENDED, "missing")
        assert verdict.reason == f"the ledger says {state}"
        assert verdict.findings == ()

    @pytest.mark.parametrize("state", WAITING_STATES)
    def test_a_submission_still_on_its_way_is_missing_and_not_fetched_yet(
        self, judge: ShotJudge, state: str
    ) -> None:
        verdict = outcome_of(judge, entries=(entry_of(state),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.NOT_FETCHED, "missing")
        assert verdict.reason == f"the ledger says {state}, not fetched yet"
        assert verdict.findings == ()

    @pytest.mark.parametrize(
        ("states", "reason"),
        [
            (("pending", "failed"), "the ledger says failed"),
            (("failed", "pending"), "the ledger says pending, not fetched yet"),
            (("verified", "failed"), "the ledger says failed"),
            (("failed", "verified"), "the ledger says verified but lists no file"),
        ],
    )
    def test_the_last_entry_of_an_attempt_has_the_say(
        self, judge: ShotJudge, states: tuple[str, str], reason: str
    ) -> None:
        entries = tuple(entry_of(state, index=index) for index, state in enumerate(states))

        assert outcome_of(judge, entries=entries).chosen.reason == reason

    def test_the_sentence_for_a_shot_that_is_not_fetched_yet(self, judge: ShotJudge) -> None:
        outcome = outcome_of(judge, entries=(entry_of("pending"),))

        assert outcome.sentences == ("The ledger says pending, not fetched yet.",)

    def test_nothing_at_all_gives_no_outcome(self, judge: ShotJudge) -> None:
        assert judge.judge(GENERATED, Evidence()) is None


class TestAStemOfSound:
    def test_a_file_that_holds_sound_and_no_picture_counts(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        path = stand_in(clips, "voice.wav")
        prober.answer("voice.wav", sound_only())

        verdict = outcome_of(judge, VOICE, claims=(folder_claim(path),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.USABLE, "ok")
        assert verdict.sha256 == hashlib.sha256(b"voice.wav").hexdigest()

    def test_a_file_with_a_picture_and_no_sound_is_refused_for_that_alone(
        self, judge: ShotJudge, prober: FakeProber, clips: Path
    ) -> None:
        path = stand_in(clips, "voice.mp4")
        prober.answer("voice.mp4", healthy_media(audio=None, audio_streams=0))

        verdict = outcome_of(judge, VOICE, claims=(folder_claim(path),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.PROBE_FAILED, "refused")
        assert verdict.reason == (
            "the probe fails the file (audio_missing): the file has no sound stream"
        )

    def test_an_older_take_with_sound_beats_a_newer_one_without_and_the_log_names_the_stem(
        self,
        judge: ShotJudge,
        prober: FakeProber,
        clips: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        old, new = stand_in(clips, "voice_a1.wav"), stand_in(clips, "voice_a2.mp4")
        prober.answer("voice_a1.wav", sound_only())
        prober.answer("voice_a2.mp4", healthy_media(audio=None, audio_streams=0))
        claims = (folder_claim(old, 1), folder_claim(new, 2))

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_judge"):
            outcome = outcome_of(judge, VOICE, claims=claims)

        assert outcome.chosen.attempt == 1
        assert "stem 'narration_s01': attempt 1 counts, over [2]" in [
            record.getMessage() for record in caplog.records
        ]

    def test_a_stem_with_nothing_to_go_by_has_no_outcome(self, judge: ShotJudge) -> None:
        assert judge.judge(VOICE, Evidence()) is None

    def test_a_stem_needs_an_id(self) -> None:
        with pytest.raises(ValueError, match="stem_id"):
            StemSpec("")
