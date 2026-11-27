"""dvr-manifest bind, the judge: a file against what the ledger says, and ranges of footage."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from bind_docs import (
    FakeProber,
    codes,
    entry_of,
    folder_claim,
    ledger_claim,
    outcome_of,
    skeleton_claim,
    stand_in,
)
from dvrkit.manifest_bind_io import StreamingHasher
from dvrkit.manifest_bind_judge import (
    FileClaim,
    JudgeTools,
    Outcome,
    ShotJudge,
    ShotSpec,
    Source,
    VerdictKind,
)
from dvrkit.manifest_bind_ledger import (
    ENDED_STATES,
    WAITING_STATES,
    FileReview,
    LedgerEntry,
    LedgerFile,
    QcMark,
)
from dvrkit.probe import Rate
from probe_docs import healthy_audio, healthy_media, healthy_video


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


class TestAFileAgainstTheLedger:
    @pytest.mark.parametrize("state", [*ENDED_STATES, *WAITING_STATES, "refused"])
    def test_a_file_that_plays_counts_whatever_the_ledger_says_of_the_call(
        self, judge: ShotJudge, clips: Path, state: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        claims = (folder_claim(stand_in(clips, "s1.mp4")),)

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_judge"):
            verdict = outcome_of(judge, claims=claims, entries=(entry_of(state),)).chosen

        assert verdict.status == "ok"
        assert verdict.producer is None
        assert f"shot 's1' attempt 1: the file counts although the ledger says {state}" in [
            record.getMessage() for record in caplog.records
        ]

    def test_a_file_that_fails_names_the_ledger_state_in_its_reason(self, clips: Path) -> None:
        silent = healthy_media(kind="audio", video=None, video_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"s1.mp4": silent}), StreamingHasher()))
        claims = (folder_claim(stand_in(clips, "s1.mp4")),)

        verdict = outcome_of(judge, claims=claims, entries=(entry_of("failed"),)).chosen

        assert verdict.reason.endswith(
            "the file holds sound and no picture; the ledger says failed"
        )

    def test_a_fetched_file_is_ok_with_a_warning_that_nobody_verified_it(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entry = entry_of("fetched")
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(judge, claims=(ledger_claim(path, entry),), entries=(entry,)).chosen

        assert verdict.status == "ok"
        assert codes(verdict.findings) == [("warn", "not_verified_upstream")]
        assert verdict.findings[0].message == (
            "the ledger says fetched, not verified: the generator's own check has not run"
        )
        assert verdict.producer == entry

    def test_a_verified_file_has_no_warning(self, judge: ShotJudge, clips: Path) -> None:
        entry = entry_of("verified")
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(judge, claims=(ledger_claim(path, entry),), entries=(entry,)).chosen

        assert verdict.findings == ()
        assert verdict.producer == entry

    def test_a_file_from_the_folder_is_credited_to_the_best_delivery_of_its_attempt(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        fetched, verified = entry_of("fetched", index=0), entry_of("verified", index=1)
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(
            judge, claims=(folder_claim(path),), entries=(fetched, verified)
        ).chosen

        assert verdict.producer == verified
        assert verdict.findings == ()

    def test_with_two_deliveries_of_one_state_the_later_entry_is_the_producer(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        early, late = entry_of("verified", index=0), entry_of("verified", index=5)

        verdict = outcome_of(
            judge, claims=(folder_claim(stand_in(clips, "s1.mp4")),), entries=(late, early)
        ).chosen

        assert verdict.producer == late

    def test_a_delivery_of_another_attempt_is_not_the_producer(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        other = entry_of("verified", attempt=2)

        verdict = outcome_of(
            judge, claims=(folder_claim(stand_in(clips, "s1.mp4")),), entries=(other,)
        ).chosen

        assert verdict.attempt == 1
        assert verdict.producer is None

    def test_a_hash_the_ledger_recorded_wrongly_is_a_warning_with_both_hashes(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entry = entry_of("verified")
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(
            judge, claims=(ledger_claim(path, entry, "b" * 64),), entries=(entry,)
        ).chosen

        mine = hashlib.sha256(b"s1.mp4").hexdigest()
        assert verdict.status == "ok"
        assert verdict.sha256 == mine
        assert codes(verdict.findings) == [("warn", "ledger_hash_mismatch")]
        assert verdict.findings[0].message == (
            f"the ledger records {'b' * 12}… and the file hashes to {mine[:12]}…; "
            "the hash written here is the file's"
        )

    def test_a_hash_the_ledger_recorded_rightly_is_silent(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entry = entry_of("verified")
        path = stand_in(clips, "s1.mp4")
        right = hashlib.sha256(b"s1.mp4").hexdigest()

        verdict = outcome_of(
            judge, claims=(ledger_claim(path, entry, right),), entries=(entry,)
        ).chosen

        assert verdict.findings == ()

    def test_both_warnings_come_for_a_fetched_file_with_a_wrong_hash(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entry = entry_of("fetched")
        path = stand_in(clips, "s1.mp4")

        verdict = outcome_of(
            judge, claims=(ledger_claim(path, entry, "c" * 64),), entries=(entry,)
        ).chosen

        assert codes(verdict.findings) == [
            ("warn", "not_verified_upstream"),
            ("warn", "ledger_hash_mismatch"),
        ]

    def test_the_ledger_claim_decides_the_attempt_of_a_file_the_folder_names_otherwise(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        entry = entry_of("verified", attempt=1)
        path = stand_in(clips, "s1_a2.mp4")

        outcome = outcome_of(
            judge,
            claims=(folder_claim(path, 2), ledger_claim(path, entry)),
            entries=(entry,),
        )

        assert outcome.chosen.attempt == 1

    def test_the_skeleton_claim_outweighs_the_folder_name(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        path = stand_in(clips, "s1_a2.mp4")

        outcome = outcome_of(judge, claims=(folder_claim(path, 2), skeleton_claim(path, 3)))

        assert outcome.chosen.attempt == 3


Record = tuple[FileReview | None, tuple[QcMark, ...]]


def judged(path: Path, attempt: int = 1, record: Record = (None, ())) -> LedgerEntry:
    """A verified delivery of `path` whose ledger record of those bytes has this review and QC."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    file = LedgerFile(path, digest, *record)
    return entry_of(attempt=attempt, index=attempt, files=(file,))


REDO = FileReview("redo", "the hands melt")
OPEN_BLOCKER = QcMark("support", "blocker", "open")


class TestTheReviewAndTheQcOfAFile:
    @pytest.mark.parametrize(
        ("record", "code", "reason"),
        [
            pytest.param((REDO, ()), "review_redo", "the review says redo: the hands melt"),
            pytest.param((FileReview("redo"), ()), "review_redo", "the review says redo"),
            pytest.param(
                (None, (OPEN_BLOCKER, QcMark("drift", "blocker", "will_fix"))),
                "qc_blocker",
                "QC holds the take back with a blocker: support (open), drift (will_fix)",
                id="blockers",
            ),
        ],
    )
    def test_a_take_sent_back_or_held_by_a_blocker_is_refused_unprobed(
        self,
        judge: ShotJudge,
        prober: FakeProber,
        clips: Path,
        record: Record,
        code: str,
        reason: str,
    ) -> None:
        entry = judged(stand_in(clips, "s1.mp4"), record=record)
        claim = ledger_claim(stand_in(clips, "s1.mp4"), entry)

        verdict = outcome_of(judge, claims=(claim,), entries=(entry,)).chosen

        assert (verdict.status, verdict.reason) == ("refused", reason)
        assert codes(verdict.findings) == [("fail", code)]
        assert prober.calls == []

    @pytest.mark.parametrize(
        "record",
        [
            pytest.param((FileReview("pass"), ()), id="passed"),
            pytest.param((None, (QcMark("support", "blocker", "best_possible"),)), id="accepted"),
            pytest.param((None, (QcMark("support", "issue", "open"),)), id="an open issue"),
        ],
    )
    def test_a_passed_take_and_one_whose_blockers_are_accepted_count(
        self, judge: ShotJudge, clips: Path, record: Record
    ) -> None:
        entry = judged(stand_in(clips, "s1.mp4"), record=record)
        claim = ledger_claim(stand_in(clips, "s1.mp4"), entry)

        assert outcome_of(judge, claims=(claim,), entries=(entry,)).chosen.status == "ok"

    def test_a_record_of_other_bytes_says_nothing_of_this_file(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        path = stand_in(clips, "s1.mp4")
        entry = entry_of(files=(LedgerFile(path, "b" * 64, REDO),))

        verdict = outcome_of(judge, claims=(ledger_claim(path, entry, "b" * 64),), entries=(entry,))

        assert verdict.chosen.status == "ok"

    def test_a_file_from_the_folder_meets_the_record_of_its_bytes(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        path = stand_in(clips, "s1.mp4")
        entry = judged(path, record=(REDO, ()))
        moved = replace(entry, files=(replace(entry.files[0], path=clips / "elsewhere.mp4"),))

        verdict = outcome_of(judge, claims=(folder_claim(path),), entries=(moved,)).chosen

        assert verdict.kind is VerdictKind.REDO

    def test_an_older_take_counts_over_a_newer_one_sent_back(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        first = judged(stand_in(clips, "s1_a1.mp4"), 1)
        second = judged(stand_in(clips, "s1_a2.mp4"), 2, (REDO, ()))
        claims = tuple(ledger_claim(entry.files[0].path, entry) for entry in (first, second))

        outcome = outcome_of(judge, claims=claims, entries=(first, second))

        assert (outcome.chosen.attempt, outcome.chosen.status) == (1, "ok")
        assert outcome.sentences == (
            "Attempt 2 was passed over: the review says redo: the hands melt.",
        )


PASS = FileReview("pass")


def takes(clips: Path, *records: Record) -> tuple[tuple[FileClaim, ...], tuple[LedgerEntry, ...]]:
    """Attempts 1, 2, ... of shot s1, each delivered with its review and QC, as the ledger says."""
    entries = tuple(
        judged(stand_in(clips, f"s1_a{number}.mp4"), number, record)
        for number, record in enumerate(records, start=1)
    )
    return tuple(ledger_claim(entry.files[0].path, entry) for entry in entries), entries


class TestAPassedReviewOutweighsRecency:
    @pytest.mark.parametrize(
        ("records", "chosen"),
        [
            pytest.param(((None, ()), (None, ())), 2, id="nobody reviewed: the newest"),
            pytest.param(((PASS, ()), (None, ())), 1, id="the passed one over a newer unreviewed"),
            pytest.param(((PASS, ()), (PASS, ())), 2, id="the newest of two passed"),
            pytest.param(((PASS, ()), (None, ()), (REDO, ())), 1, id="past a redo and a newer"),
            pytest.param(((None, ()), (PASS, ()), (None, ())), 2, id="the passed one in between"),
        ],
    )
    def test_the_newest_passed_take_counts_and_recency_decides_the_rest(
        self, judge: ShotJudge, clips: Path, records: tuple[Record, ...], chosen: int
    ) -> None:
        claims, entries = takes(clips, *records)

        assert outcome_of(judge, claims=claims, entries=entries).chosen.attempt == chosen

    def test_a_newer_take_nobody_reviewed_says_why_it_lost(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims, entries = takes(clips, (PASS, ()), (None, ()))

        assert outcome_of(judge, claims=claims, entries=entries).sentences == (
            "Attempt 2 was passed over: nobody reviewed it, and attempt 1 passed its review.",
        )

    def test_a_passed_take_the_probe_fails_does_not_count(
        self, prober: FakeProber, judge: ShotJudge, clips: Path
    ) -> None:
        prober.answer("s1_a1.mp4", healthy_media(kind="audio", video=None, video_streams=0))
        claims, entries = takes(clips, (PASS, ()), (None, ()))

        assert outcome_of(judge, claims=claims, entries=entries).chosen.attempt == 2

    def test_older_takes_are_not_read_when_no_review_passed_one(
        self, prober: FakeProber, judge: ShotJudge, clips: Path
    ) -> None:
        claims, entries = takes(clips, (None, ()), (None, ()), (None, ()))

        outcome_of(judge, claims=claims, entries=entries)

        assert prober.names == ["s1_a3.mp4"]


def keeping(claims: tuple[FileClaim, ...], attempt: int) -> tuple[FileClaim, ...]:
    """The claims, with the skeleton keeping the file of this attempt."""
    path = next(claim.path for claim in claims if claim.attempt == attempt)
    return (*claims, replace(skeleton_claim(path, attempt), kept=True))


class TestAKeptAttempt:
    @pytest.mark.parametrize(
        ("records", "kept", "chosen"),
        [
            pytest.param(((None, ()), (None, ())), 1, 1, id="over a newer unreviewed"),
            pytest.param(((None, ()), (PASS, ())), 1, 2, id="a newer passed one wins"),
            pytest.param(((None, ()), (PASS, ()), (PASS, ())), 1, 3, id="the newest passed one"),
            pytest.param(((PASS, ()), (None, ())), 2, 2, id="over an older passed one"),
            pytest.param(((None, ()), (None, ()), (None, ())), 2, 2, id="between two others"),
        ],
    )
    def test_only_a_newer_take_whose_review_passed_beats_it(
        self, judge: ShotJudge, clips: Path, records: tuple[Record, ...], kept: int, chosen: int
    ) -> None:
        claims, entries = takes(clips, *records)

        outcome = outcome_of(judge, claims=keeping(claims, kept), entries=entries)

        assert outcome.chosen.attempt == chosen

    def test_a_newer_take_nobody_passed_says_why_it_lost(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims, entries = takes(clips, (None, ()), (None, ()))

        outcome = outcome_of(judge, claims=keeping(claims, 1), entries=entries)

        assert outcome.sentences == (
            "Attempt 2 was passed over: nobody passed its review, "
            "and the skeleton keeps attempt 1.",
        )

    def test_a_newer_passed_take_the_probe_fails_does_not_beat_it(
        self, prober: FakeProber, judge: ShotJudge, clips: Path
    ) -> None:
        prober.answer("s1_a2.mp4", healthy_media(kind="audio", video=None, video_streams=0))
        claims, entries = takes(clips, (None, ()), (PASS, ()))

        assert outcome_of(judge, claims=keeping(claims, 1), entries=entries).chosen.attempt == 1

    @pytest.mark.parametrize(
        ("record", "why"),
        [
            pytest.param((REDO, ()), "the review says redo: the hands melt", id="sent back"),
            pytest.param(
                (None, (OPEN_BLOCKER,)),
                "QC holds the take back with a blocker: support (open)",
                id="blocked",
            ),
        ],
    )
    def test_one_that_no_longer_plays_is_refused_with_its_reason_and_not_moved(
        self, judge: ShotJudge, clips: Path, record: Record, why: str
    ) -> None:
        claims, entries = takes(clips, record, (None, ()))

        outcome = outcome_of(judge, claims=keeping(claims, 1), entries=entries)

        assert (outcome.chosen.attempt, outcome.chosen.status) == (1, "refused")
        assert outcome.chosen.reason == f"attempt 1, which the skeleton keeps, is no use: {why}"

    def test_one_whose_file_is_gone_is_not_moved_either(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims, entries = takes(clips, (None, ()), (None, ()))
        gone = replace(skeleton_claim(clips / "kept.mp4", 1), kept=True)

        outcome = outcome_of(judge, claims=(*claims[1:], gone), entries=entries[1:])

        assert (outcome.chosen.attempt, outcome.chosen.usable) == (1, False)

    def test_it_follows_its_file_when_the_ledger_numbers_that_file_otherwise(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        older = judged(stand_in(clips, "s1_a1.mp4"), 2)
        kept = judged(stand_in(clips, "s1_kept.mp4"), 3)
        claims = tuple(ledger_claim(entry.files[0].path, entry) for entry in (older, kept))
        skeleton = replace(skeleton_claim(clips / "s1_kept.mp4", 1), kept=True)

        outcome = outcome_of(judge, claims=(*claims, skeleton), entries=(older, kept))

        assert (outcome.chosen.attempt, outcome.chosen.sha256) == (3, kept.files[0].sha256)

    @pytest.mark.parametrize(
        ("source", "kept"),
        [
            pytest.param(Source.FOLDER, True, id="the folder"),
            pytest.param(Source.SKELETON, "yes", id="not a flag"),
        ],
    )
    def test_only_the_skeleton_keeps_an_attempt(
        self, clips: Path, source: Source, kept: object
    ) -> None:
        path = stand_in(clips, "s1.mp4")

        with pytest.raises(ValueError, match="only a claim of the skeleton keeps an attempt"):
            FileClaim(path, path.name, 1, source, kept=kept)  # type: ignore[arg-type]


def kept_by_the_ledger(
    clips: Path, kept: Sequence[int], *records: Record
) -> tuple[tuple[FileClaim, ...], tuple[LedgerEntry, ...]]:
    """`takes`, with the ledger keeping the file of each attempt in `kept`."""
    _, entries = takes(clips, *records)
    marked = tuple(
        replace(entry, files=tuple(replace(file, kept=True) for file in entry.files))
        if entry.attempt in kept
        else entry
        for entry in entries
    )
    return tuple(ledger_claim(entry.files[0].path, entry) for entry in marked), marked


class TestATakeTheLedgerKeeps:
    @pytest.mark.parametrize(
        ("records", "kept", "chosen"),
        [
            pytest.param(((PASS, ()),), (1,), 1, id="the only take, kept over nothing"),
            pytest.param(((PASS, ()), (PASS, ())), (1,), 1, id="the older of two passed"),
            pytest.param(((PASS, ()), (PASS, ()), (PASS, ())), (2,), 2, id="the middle one"),
            pytest.param(((PASS, ()), (None, ()), (PASS, ())), (1,), 1, id="past both kinds"),
            pytest.param(((PASS, ()), (PASS, ()), (PASS, ())), (1, 2), 2, id="of two the newer"),
            pytest.param(((None, ()), (PASS, ())), (1,), 2, id="unreviewed: the passed one"),
            pytest.param(((None, ()), (None, ())), (1,), 2, id="none passed: the newest"),
            pytest.param(((REDO, ()), (None, ())), (1,), 2, id="sent back: the newest"),
        ],
    )
    def test_of_the_passed_takes_the_kept_one_counts_and_otherwise_nothing_changes(
        self,
        judge: ShotJudge,
        clips: Path,
        records: tuple[Record, ...],
        kept: tuple[int, ...],
        chosen: int,
    ) -> None:
        claims, entries = kept_by_the_ledger(clips, kept, *records)

        assert outcome_of(judge, claims=claims, entries=entries).chosen.attempt == chosen

    def test_a_kept_take_over_newer_passed_ones_is_warned_about(
        self, judge: ShotJudge, clips: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        claims, entries = kept_by_the_ledger(clips, (1,), (PASS, ()), (None, ()), (PASS, ()))

        with caplog.at_level("WARNING", logger="dvrkit.manifest_bind_judge"):
            outcome_of(judge, claims=claims, entries=entries)

        assert "attempt 1 counts because the ledger keeps it" in caplog.text
        assert "over the newer passed attempt(s) [3]" in caplog.text

    def test_a_kept_take_that_is_the_newest_passed_is_not_warned_about(
        self, judge: ShotJudge, clips: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        claims, entries = kept_by_the_ledger(clips, (2,), (PASS, ()), (PASS, ()))

        with caplog.at_level("WARNING", logger="dvrkit.manifest_bind_judge"):
            outcome_of(judge, claims=claims, entries=entries)

        assert "ledger keeps it" not in caplog.text

    def test_the_newer_takes_say_why_they_lost(self, judge: ShotJudge, clips: Path) -> None:
        claims, entries = kept_by_the_ledger(clips, (1,), (PASS, ()), (None, ()), (PASS, ()))

        assert outcome_of(judge, claims=claims, entries=entries).sentences == (
            "Attempt 3 was passed over: its review passed too, and the ledger keeps attempt 1.",
            "Attempt 2 was passed over: nobody reviewed it, and attempt 1 passed its review.",
        )

    @pytest.mark.parametrize(
        ("records", "kept", "read"),
        [
            pytest.param(
                ((PASS, ()), (PASS, ()), (PASS, ())), (2,), ["s1_a3.mp4", "s1_a2.mp4"], id="kept"
            ),
            pytest.param(((None, ()), (PASS, ()), (PASS, ())), (1,), ["s1_a3.mp4"], id="unpassed"),
            pytest.param(((REDO, ()), (PASS, ()), (PASS, ())), (1,), ["s1_a3.mp4"], id="sent back"),
            pytest.param(
                ((PASS, ()), (PASS, ()), (PASS, ())),
                (1, 2),
                ["s1_a3.mp4", "s1_a2.mp4"],
                id="the newer of two kept",
            ),
        ],
    )
    def test_no_take_older_than_the_one_that_counts_is_read(
        self,
        prober: FakeProber,
        judge: ShotJudge,
        clips: Path,
        records: tuple[Record, ...],
        kept: tuple[int, ...],
        read: list[str],
    ) -> None:
        claims, entries = kept_by_the_ledger(clips, kept, *records)

        outcome_of(judge, claims=claims, entries=entries)

        assert prober.names == read

    def test_a_kept_take_the_probe_fails_gives_way_to_the_newest_passed(
        self, prober: FakeProber, judge: ShotJudge, clips: Path
    ) -> None:
        prober.answer("s1_a1.mp4", healthy_media(kind="audio", video=None, video_streams=0))
        claims, entries = kept_by_the_ledger(clips, (1,), (PASS, ()), (PASS, ()), (PASS, ()))

        assert outcome_of(judge, claims=claims, entries=entries).chosen.attempt == 3

    def test_a_kept_record_of_other_bytes_says_nothing_of_the_file(
        self, judge: ShotJudge, clips: Path
    ) -> None:
        claims, entries = kept_by_the_ledger(clips, (), (PASS, ()), (PASS, ()))
        other = LedgerFile(clips / "s1_a1.mp4", "b" * 64, PASS, kept=True)
        older = replace(entries[0], files=(*entries[0].files, other))
        entries = (older, entries[1])
        claims = tuple(ledger_claim(entry.files[0].path, entry) for entry in entries)

        assert outcome_of(judge, claims=claims, entries=entries).chosen.attempt == 2

    def test_the_skeletons_kept_attempt_still_wins(self, judge: ShotJudge, clips: Path) -> None:
        claims, entries = kept_by_the_ledger(clips, (1,), (PASS, ()), (None, ()))

        outcome = outcome_of(judge, claims=keeping(claims, 2), entries=entries)

        assert outcome.chosen.attempt == 2


class TestFootageRanges:
    FOOTAGE = ShotSpec("f1", "footage", clip_range=(1.0, 3.0))

    def footage(self, clips: Path, spec: ShotSpec, **video: object) -> Outcome:
        facts = healthy_media(video=healthy_video(**video))
        judge = ShotJudge(JudgeTools(FakeProber({"cam.mov": facts}), StreamingHasher()))
        return outcome_of(judge, spec, (folder_claim(stand_in(clips, "cam.mov")),))

    def test_a_range_inside_the_clip_is_placed_in_frames_at_its_own_rate(self, clips: Path) -> None:
        verdict = self.footage(clips, self.FOOTAGE).chosen

        assert verdict.status == "ok"
        assert verdict.frames == (24, 72)

    def test_the_rate_of_the_clip_is_used_not_the_timeline(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(1.0, 2.0))

        verdict = self.footage(clips, spec, r_frame_rate=Rate(30000, 1001), frames=300).chosen

        assert verdict.frames == (30, 60)

    @pytest.mark.parametrize(
        ("in_s", "out_s", "frames"),
        [(1.25, 3.25, (3, 7)), (0.75, 2.75, (2, 6)), (0.25, 1.25, (1, 3)), (0.0, 0.5, (0, 1))],
    )
    def test_a_frame_that_falls_half_way_is_rounded_up_as_the_conform_counts(
        self, clips: Path, in_s: float, out_s: float, frames: tuple[int, int]
    ) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(in_s, out_s))

        verdict = self.footage(clips, spec, r_frame_rate=Rate(2, 1), frames=100).chosen

        assert verdict.frames == frames

    def test_a_range_that_ends_on_the_last_frame_is_inside(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(0.0, 5.0))

        verdict = self.footage(clips, spec, frames=120).chosen

        assert (verdict.status, verdict.frames) == ("ok", (0, 120))

    def test_a_range_one_frame_past_the_end_is_refused(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(0.0, 5.0))

        verdict = self.footage(clips, spec, frames=119).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.RANGE_INVALID, "refused")
        assert verdict.reason == "the range ends at frame 120 and the clip has 119 frames"
        assert codes(verdict.findings) == [("fail", "source_range_invalid")]
        assert verdict.findings[0].message == verdict.reason
        assert verdict.frames is None

    def test_a_range_far_past_the_end_keeps_the_file_in_the_verdict(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(0.0, 60.0))

        verdict = self.footage(clips, spec).chosen

        assert verdict.status == "refused"
        assert verdict.reason == "the range ends at frame 1440 and the clip has 121 frames"
        assert verdict.claim is not None
        assert verdict.sha256 == hashlib.sha256(b"cam.mov").hexdigest()

    @pytest.mark.parametrize(("in_s", "out_s"), [(2.0, 1.0), (2.0, 2.0), (0.5, 0.25)])
    def test_an_end_that_is_not_after_the_start_refuses_the_shot_before_any_file_is_read(
        self, clips: Path, in_s: float, out_s: float
    ) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(in_s, out_s))
        prober = FakeProber()
        judge = ShotJudge(JudgeTools(prober, StreamingHasher()))

        verdict = outcome_of(judge, spec, (folder_claim(stand_in(clips, "cam.mov")),)).chosen

        assert (verdict.kind, verdict.status) == (VerdictKind.RANGE_INVALID, "refused")
        assert verdict.reason == (
            f"the range runs backwards: out_s {out_s:g} is not after in_s {in_s:g}"
        )
        assert codes(verdict.findings) == [("fail", "source_range_invalid")]
        assert verdict.findings[0].message == verdict.reason
        assert (verdict.attempt, verdict.claim, verdict.sha256, verdict.frames) == (
            1,
            None,
            None,
            None,
        )
        assert prober.calls == []

    def test_an_end_that_is_not_after_the_start_refuses_the_shot_with_nothing_found(
        self, judge: ShotJudge
    ) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(3.0, 1.0))

        verdict = outcome_of(judge, spec).chosen

        assert verdict.kind is VerdictKind.RANGE_INVALID

    def test_a_range_shorter_than_a_frame_is_refused(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", clip_range=(1.0, 1.01))

        verdict = self.footage(clips, spec).chosen

        assert verdict.reason == "1 to 1.01 s holds no whole frame at 24 fps"

    def test_a_clip_without_a_frame_rate_cannot_place_a_range(self, clips: Path) -> None:
        verdict = self.footage(clips, self.FOOTAGE, r_frame_rate=None).chosen

        assert verdict.kind is VerdictKind.RANGE_INVALID
        assert verdict.reason == (
            "the clip states no frame rate or frame count, so the range cannot be placed"
        )

    def test_the_probe_still_fails_a_footage_clip_that_cannot_play(self, clips: Path) -> None:
        verdict = self.footage(clips, self.FOOTAGE, frames=None).chosen

        assert verdict.kind is VerdictKind.PROBE_FAILED
        assert "no_frames" in verdict.reason

    def test_a_clip_that_the_plan_calls_longer_is_not_off_plan(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", planned_s=2.0, clip_range=(1.0, 3.0))

        assert self.footage(clips, spec).chosen.status == "ok"

    def test_the_audio_of_a_footage_clip_is_expected_when_the_shot_says_so(
        self, clips: Path
    ) -> None:
        spec = ShotSpec("f1", "footage", audio_content="speech_lipsync", clip_range=(1.0, 3.0))
        facts = healthy_media(audio=None, audio_streams=0)
        judge = ShotJudge(JudgeTools(FakeProber({"cam.mov": facts}), StreamingHasher()))

        verdict = outcome_of(judge, spec, (folder_claim(stand_in(clips, "cam.mov")),)).chosen

        assert verdict.kind is VerdictKind.PROBE_FAILED
        assert "audio_missing" in verdict.reason

    def test_a_clip_with_sound_passes_the_same_check(self, clips: Path) -> None:
        spec = ShotSpec("f1", "footage", audio_content="speech_lipsync", clip_range=(1.0, 3.0))
        facts = healthy_media(audio=healthy_audio())
        judge = ShotJudge(JudgeTools(FakeProber({"cam.mov": facts}), StreamingHasher()))

        verdict = outcome_of(judge, spec, (folder_claim(stand_in(clips, "cam.mov")),)).chosen

        assert verdict.status == "ok"
