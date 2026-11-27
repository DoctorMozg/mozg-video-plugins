"""dvr-manifest bind, one shot of a plan: stale, footage, kept as planned, and the calls."""

from __future__ import annotations

import errno
import logging
import re
from pathlib import Path

import pytest
from bind_bench import (
    PLACEHOLDER_NOTE,
    TIMELINE,
    Bench,
    check_record,
    picture_only,
    qc_codes,
    sha_of,
    spec_of,
)
from bind_docs import GENERATED, entry_of, folder_claim
from dvrkit.manifest_bind_io import ID_RULE, PathBook
from dvrkit.manifest_bind_judge import (
    Evidence,
    JudgeTools,
    Outcome,
    ShotJudge,
    Verdict,
    VerdictKind,
)
from dvrkit.manifest_bind_shot import OWNED, STALE_REASON, ShotWriter
from dvrkit.probe import ProbeError
from dvrkit.report import quoted
from ledger_docs import Doc
from manifest_docs import shot
from probe_docs import healthy_media, healthy_video


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    folder = tmp_path / "out"
    folder.mkdir()
    return Bench(folder)


class TestAShotOfAPlan:
    def test_what_the_plan_says_is_carried_unchanged(self, bench: Bench) -> None:
        planned = shot(
            "s1",
            3,
            scene_id="act2",
            planned_s=5,
            transition_in="dissolve",
            audio_content="ambience",
            continuity_from="s0",
            criticality="must",
            fallback="hold",
        )

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        carried = {key: value for key, value in planned.items() if key not in OWNED}
        assert {key: built.document[key] for key in carried} == carried

    def test_the_order_of_the_plan_wins_over_the_position(self, bench: Bench) -> None:
        planned = shot("s1", 3, planned_s=5)
        path = bench.clip("s1.mp4")

        built = bench.writer.write(
            99, spec_of(planned), bench.outcome(spec_of(planned), [folder_claim(path)]), planned
        )

        assert (built.document["order"], built.document["scene_id"]) == (3, "sc1")

    def test_what_bind_owns_is_replaced_by_what_it_found(self, bench: Bench) -> None:
        path = bench.clip("s1.mp4")
        old = {
            "status": "refused",
            "attempt": 9,
            "file": "old.mp4",
            "sha256": "b" * 64,
            "source_in_frame": 1,
            "source_out_frame": 2,
            "qc": [check_record("stale_finding", "blocker", "old")],
        }
        planned = shot("s1", 1, planned_s=5, **old)

        built = bench.write_plan(planned, [folder_claim(path)])

        assert built.document["status"] == "ok"
        assert built.document["attempt"] == 1
        assert built.document["file"] == "clips/s1.mp4"
        assert built.document["sha256"] == sha_of(path)
        assert "source_in_frame" not in built.document
        assert "qc" not in built.document

    def test_a_shot_that_turns_out_missing_loses_the_file_the_plan_named(
        self, bench: Bench
    ) -> None:
        ghost = bench.folder / "clips" / "s1.mp4"
        planned = shot("s1", 1, status="ok", file="clips/s1.mp4", sha256="b" * 64)

        built = bench.write_plan(planned, [folder_claim(ghost)])

        assert built.status == "missing"
        assert "file" not in built.document
        assert "sha256" not in built.document

    def test_the_note_of_the_plan_comes_first(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5, note="Keep the fog.")
        path = bench.clip("s1_a1.mp4")

        built = bench.write_plan(
            planned, [folder_claim(path, 1)], [entry_of("failed", attempt=2, index=1)]
        )

        assert built.document["note"] == (
            "Keep the fog. Attempt 2 was passed over: the ledger says failed."
        )

    def test_a_note_that_is_not_text_is_dropped_not_copied(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5, note=5)

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert "note" not in built.document

    def test_a_plan_that_gives_the_length_is_not_given_a_placeholder(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5)

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert built.document["planned_s"] == 5
        assert "note" not in built.document

    def test_the_planned_length_is_what_the_clip_is_held_to(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=3)
        path = bench.clip("s1.mp4")

        built = bench.write_plan(planned, [folder_claim(path)])

        assert built.status == "refused"
        assert qc_codes(built) == ["frames_off_plan"]
        assert built.document["file"] == "clips/s1.mp4"
        assert bench.passes(built)

    def test_the_same_clip_without_a_plan_is_not_held_to_one(self, bench: Bench) -> None:
        built = bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        assert built.status == "ok"

    def test_the_sound_a_plan_expects_is_asked_of_the_clip(self, bench: Bench) -> None:
        bench.prober.answer("s1.mp4", picture_only())
        planned = shot("s1", 1, planned_s=5, audio_content="speech_lipsync")

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert built.status == "refused"
        assert qc_codes(built) == ["audio_missing"]


class TestStaleShots:
    def stale(self, **fields: object) -> Doc:
        return shot("s1", 1, planned_s=5, status="stale", file="clips/s1.mp4", **fields)

    def test_a_stale_shot_with_a_usable_file_stays_stale(self, bench: Bench) -> None:
        path = bench.clip("s1.mp4")
        planned = self.stale(sha256="b" * 64)

        built = bench.write_plan(planned, [folder_claim(path)])

        assert built.status == "stale"
        assert built.reason == STALE_REASON == "the skeleton marks it stale, and bind keeps that"
        assert built.document["sha256"] == sha_of(path)
        assert bench.passes(built)

    def test_a_stale_shot_whose_file_fails_the_probe_is_refused(self, bench: Bench) -> None:
        bench.prober.answer("s1.mp4", healthy_media(kind="audio", video=None, video_streams=0))
        planned = self.stale(sha256="b" * 64)

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert built.status == "refused"
        assert built.reason is not None
        assert built.reason != STALE_REASON

    def test_a_stale_shot_whose_file_is_gone_is_missing(self, bench: Bench) -> None:
        ghost = bench.folder / "clips" / "s1.mp4"

        built = bench.write_plan(self.stale(sha256="b" * 64), [folder_claim(ghost)])

        assert built.status == "missing"

    def test_a_shot_that_was_ok_and_is_found_is_ok(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5, status="missing")

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert (built.status, built.reason) == ("ok", None)


class TestShotsNothingWasFoundFor:
    @pytest.mark.parametrize("status", ["planned", "ok"])
    def test_a_shot_that_needs_no_attention_is_copied_as_planned(
        self, bench: Bench, status: str
    ) -> None:
        planned = shot("t1", 1, origin="title", status=status, note="Opening card.")

        built = bench.writer.write(1, spec_of(planned), None, planned)

        assert built.document == planned
        assert built.document is not planned
        assert (built.status, built.reason, built.sha256) == (status, None, None)

    @pytest.mark.parametrize("status", ["missing", "refused", "stale"])
    def test_a_shot_the_plan_calls_troubled_is_kept_and_listed(
        self, bench: Bench, status: str
    ) -> None:
        planned = shot("s1", 1, status=status, note="Retake.")

        built = bench.writer.write(1, spec_of(planned), None, planned)

        assert built.document == planned
        assert built.status == status
        assert built.reason == f"the skeleton says {status}, and nothing was found to change that"

    def test_the_hash_of_a_kept_shot_is_the_plans(self, bench: Bench) -> None:
        planned = shot("t1", 1, origin="title", status="ok", file="t.png", sha256="c" * 64)

        built = bench.writer.write(1, spec_of(planned), None, planned)

        assert built.sha256 == "c" * 64

    def test_a_shot_with_neither_a_plan_nor_an_outcome_cannot_be_written(
        self, bench: Bench
    ) -> None:
        message = "shot 's1' has neither a plan nor an outcome"

        with pytest.raises(ValueError, match=exactly(message)):
            bench.writer.write(1, GENERATED, None)


class TestFootageShots:
    def footage(self, **fields: object) -> Doc:
        planned: Doc = {"clip_id": "cam1", "in_s": 1, "out_s": 3, "planned_s": 2}
        return shot("f1", 1, origin="footage", **{**planned, **fields})

    def test_the_range_becomes_frames_of_the_clip(self, bench: Bench) -> None:
        path = bench.clip("cam1.mov")

        built = bench.write_plan(self.footage(), [folder_claim(path)])

        assert built.status == "ok"
        assert (built.document["source_in_frame"], built.document["source_out_frame"]) == (24, 72)
        assert (built.document["clip_id"], built.document["in_s"], built.document["out_s"]) == (
            "cam1",
            1,
            3,
        )
        assert "attempt" not in built.document
        assert built.document["planned_s"] == 2
        assert bench.passes(built)

    def test_a_range_that_ends_past_the_clip_is_refused_with_its_numbers_kept(
        self, bench: Bench
    ) -> None:
        path = bench.clip("cam1.mov")

        built = bench.write_plan(self.footage(out_s=6), [folder_claim(path)])

        assert built.status == "refused"
        assert built.reason == "the range ends at frame 144 and the clip has 121 frames"
        assert "source_in_frame" not in built.document
        assert (built.document["clip_id"], built.document["in_s"], built.document["out_s"]) == (
            "cam1",
            1,
            6,
        )
        assert built.document["file"] == "clips/cam1.mov"
        assert built.document["sha256"] == sha_of(path)
        assert qc_codes(built) == ["source_range_invalid"]
        assert bench.passes(built)

    def test_a_range_that_runs_backwards_loses_its_numbers_and_keeps_its_clip(
        self, bench: Bench
    ) -> None:
        path = bench.clip("cam1.mov")

        built = bench.write_plan(self.footage(in_s=5, out_s=2), [folder_claim(path)])

        assert built.status == "refused"
        assert "in_s" not in built.document
        assert "out_s" not in built.document
        assert built.document["clip_id"] == "cam1"
        assert "file" not in built.document
        assert built.document["note"] == ("The range runs backwards: out_s 2 is not after in_s 5.")
        assert built.document["qc"] == [
            check_record(
                "source_range_invalid",
                "blocker",
                "the range runs backwards: out_s 2 is not after in_s 5",
            )
        ]
        assert bench.passes(built)

    def test_a_range_of_no_length_loses_its_numbers_too(self, bench: Bench) -> None:
        path = bench.clip("cam1.mov")

        built = bench.write_plan(self.footage(in_s=2, out_s=2), [folder_claim(path)])

        assert built.status == "refused"
        assert "in_s" not in built.document
        assert "out_s" not in built.document

    def test_a_backwards_range_is_refused_even_when_no_file_is_there(self, bench: Bench) -> None:
        built = bench.write_plan(self.footage(in_s=5, out_s=2))

        assert built.status == "refused"
        assert built.reason == "the range runs backwards: out_s 2 is not after in_s 5"


class BrokenHasher:
    def digest(self, path: Path) -> str:
        raise OSError(errno.EIO, "Input/output error")


class TestWhatCannotBeRead:
    def test_a_file_that_cannot_be_hashed_is_refused_without_a_file_or_a_hash(
        self, bench: Bench
    ) -> None:
        judge = ShotJudge(JudgeTools(bench.prober, BrokenHasher()))
        writer = ShotWriter(judge, TIMELINE, PathBook(bench.folder), "main")
        evidence = Evidence((folder_claim(bench.clip("s1.mp4")),), ())

        built = writer.write(1, GENERATED, judge.judge(GENERATED, evidence))

        assert built.status == "refused"
        assert built.sha256 is None
        assert "file" not in built.document
        assert "sha256" not in built.document

    @pytest.mark.parametrize(
        ("has_file", "sha256"),
        [(True, None), (False, "a" * 64)],
        ids=["a file without a hash", "a hash without a file"],
    )
    def test_a_file_is_written_only_together_with_its_hash(
        self, bench: Bench, has_file: bool, sha256: str | None
    ) -> None:
        claim = folder_claim(bench.clip("s1.mp4")) if has_file else None
        verdict = Verdict(1, VerdictKind.UNREADABLE, "the file cannot be read", claim, sha256)

        built = bench.writer.write(1, GENERATED, Outcome(verdict))

        assert "file" not in built.document
        assert "sha256" not in built.document

    def test_a_length_that_is_made_up_is_logged(
        self, bench: Bench, caplog: pytest.LogCaptureFixture
    ) -> None:
        bench.prober.answer(
            "s1.mp4", healthy_media(video=healthy_video(frames=None), duration_s=None)
        )

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_shot"):
            bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        writer_records = [r for r in caplog.records if r.name == "dvrkit.manifest_bind_shot"]
        assert [r.getMessage() for r in writer_records] == [f"shot 's1': {PLACEHOLDER_NOTE}"]
        assert [r.levelno for r in writer_records] == [logging.INFO]


class TestTheCalls:
    @pytest.mark.parametrize("order", [0, -1, 1.5, True, "1", None])
    def test_the_position_is_a_whole_number_of_at_least_one(
        self, bench: Bench, order: object
    ) -> None:
        with pytest.raises(ValueError, match="order must be a whole number"):
            bench.writer.write(order, GENERATED, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("spec", ["s1", None, {"shot_id": "s1"}])
    def test_the_spec_must_be_one(self, bench: Bench, spec: object) -> None:
        with pytest.raises(
            ValueError, match=exactly(f"spec must be a ShotSpec, got {quoted(spec)}")
        ):
            bench.writer.write(1, spec, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("outcome", ["ok", 5, Verdict(1, VerdictKind.USABLE, "")])
    def test_the_outcome_must_be_one_or_none(self, bench: Bench, outcome: object) -> None:
        message = f"outcome must be an Outcome or None, got {quoted(outcome)}"
        with pytest.raises(ValueError, match=exactly(message)):
            bench.writer.write(1, GENERATED, outcome, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("planned", ["s1", 5, ["s1"]])
    def test_the_plan_must_be_an_object_or_none(self, bench: Bench, planned: object) -> None:
        message = f"planned must be an object or None, got {quoted(planned)}"
        with pytest.raises(ValueError, match=exactly(message)):
            bench.writer.write(1, GENERATED, None, planned)  # type: ignore[arg-type]

    @pytest.mark.parametrize("scene_id", ["", "a b", "-x", "x" * 129, None, 5])
    def test_the_scene_must_be_an_id(self, bench: Bench, scene_id: object) -> None:
        message = f"scene_id must be {ID_RULE}, got {quoted(scene_id)}"
        with pytest.raises(ValueError, match=exactly(message)):
            ShotWriter(bench.judge, TIMELINE, PathBook(bench.folder), scene_id)  # type: ignore[arg-type]

    def test_the_parts_must_be_what_they_are_called(self, bench: Bench) -> None:
        book = PathBook(bench.folder)

        with pytest.raises(ValueError, match=exactly("judge must be a ShotJudge, got 'judge'")):
            ShotWriter("judge", TIMELINE, book, "main")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("timeline must be a Timeline, got a tuple")):
            ShotWriter(bench.judge, (24, (1, 1)), book, "main")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("book must be a PathBook, got a PosixPath")):
            ShotWriter(bench.judge, TIMELINE, bench.folder, "main")  # type: ignore[arg-type]

    def test_a_probe_that_cannot_run_is_not_hidden(self, bench: Bench) -> None:
        bench.prober.answer("s1.mp4", ProbeError("boom"))

        built = bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        assert built.status == "refused"
        assert qc_codes(built) == ["unreadable"]
