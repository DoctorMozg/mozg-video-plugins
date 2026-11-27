"""A take kept shorter than its shot plans keeps the cut waiting and lists what could fill it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_journal_docs import JournalRig
from fal_plan_cli_docs import PutRows, document_of, run
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_docs import CLIP, CLIP_A1, Call, MakeFile, plan, request, rows_of, write_plan
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.journal_rows import Head
from falkit.metrics_file import Method, record_metrics
from falkit.plan_cli import PlanCommand

SHA = "d" * 64


@pytest.fixture
def made(make_file: MakeFile, put_rows: PutRows) -> Path:
    """One video request of 4 s, its one take verified and cut by the measure to 2.2 s."""
    take = make_file("generated/clip-t1.mp4", b"a take; only its metrics are read")
    window = {"window": {"from_s": 0.0, "to_s": 2.2}}
    record_metrics(take, SHA, {"window": window}, [Method("window", "1")])
    put_rows(*rows_of(Call("t1", CLIP, CLIP_A1, file_path=str(take), file_sha256=SHA)))
    return write_plan(make_file, plan(request()))


class TestPlanCheckWithGaps:
    def test_it_lists_the_gap_and_the_fills_priced(self, command: PlanCommand, made: Path) -> None:
        result = run(command, "check", str(made), "--gaps")

        assert result.status == EXIT_OK, result.err
        assert "gap in clip: clip-t1.mp4 is kept from 0.00 to 2.20 s" in result.out
        assert "  continue: a new shot of 3 s that opens on the last kept frame" in result.out
        assert result.out.index("  continue:") < result.out.index("  cutback:")
        assert result.out.index("  cutback:") < result.out.index("  take:")

    def test_the_json_carries_them(self, command: PlanCommand, made: Path) -> None:
        document = document_of(run(command, "check", str(made), "--gaps", "--json"))

        gaps = document["gaps"]
        assert isinstance(gaps, list)
        assert [(each["request"], each["missing_s"]) for each in gaps] == [("clip", 1.8)]
        assert [fill["kind"] for fill in gaps[0]["fills"]] == ["continue", "cutback", "take"]

    def test_without_the_option_the_ledger_stays_unread(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = run(command, "check", str(made))

        assert "gap in" not in result.out
        assert "gaps" not in document_of(run(command, "check", str(made), "--json"))

    def test_a_take_the_user_cut_to_the_whole_leaves_none(
        self, command: PlanCommand, made: Path, journal_rig: JournalRig
    ) -> None:
        fields: dict[str, object] = {"by": "user", "verdict": "pass", "file_sha256": SHA}
        span = {"usable": [{"from_s": 0.0, "to_s": 4.0}]}
        journal_rig.journal.add("verdict", Head("t1", CLIP), fields | span)

        assert "gap in" not in run(command, "check", str(made), "--gaps").out


class TestThePlanIsNotDoneWithAGap:
    def test_next_refuses_done_and_lists_the_gap(self, command: PlanCommand, made: Path) -> None:
        result = run(command, "next", str(made))

        assert result.status == EXIT_REFUSED
        assert "1 take(s) are kept shorter than their shot needs" in result.err
        assert "gap in clip: clip-t1.mp4" in result.err

    def test_a_shorter_shot_in_the_plan_closes_it(
        self, command: PlanCommand, made: Path, make_file: MakeFile
    ) -> None:
        shorter = write_plan(
            make_file, plan(request(expect={"window": {"in_s": 0, "out_s": 2.2}})), "shorter.json"
        )

        result = run(command, "next", str(shorter))

        assert result.status == EXIT_OK, result.err
        assert "gap in" not in result.err


class TestAGapAgainstTheVoiceLine:
    @pytest.fixture
    def whole(self, made: Path, journal_rig: JournalRig) -> Path:
        """The same take, kept whole by the user: the plan is met, a longer voice line is not."""
        fields: dict[str, object] = {"by": "user", "verdict": "pass", "file_sha256": SHA}
        span = {"usable": [{"from_s": 0.0, "to_s": 4.0}]}
        journal_rig.journal.add("verdict", Head("t1", CLIP), fields | span)
        return made

    def test_check_lists_it(self, command: PlanCommand, whole: Path) -> None:
        result = run(command, "check", str(whole), "--gaps", "--voice-over", "clip=5.1")

        assert "the voice line over it runs 5.10 s" in result.out
        assert "1.10 s are missing" in result.out

    def test_the_shot_id_of_the_request_names_it_too(
        self, command: PlanCommand, whole: Path, make_file: MakeFile
    ) -> None:
        linked = write_plan(make_file, plan(request(links={"shot_id": "s03"})), whole.name)

        result = run(command, "check", str(linked), "--gaps", "--voice-over", "s03=5.1")

        assert "gap in clip" in result.out

    def test_a_voice_line_that_fits_lists_nothing(self, command: PlanCommand, whole: Path) -> None:
        assert (
            "gap in"
            not in run(command, "check", str(whole), "--gaps", "--voice-over", "clip=3").out
        )

    def test_next_refuses_done_until_the_gap_is_filled(
        self, command: PlanCommand, whole: Path
    ) -> None:
        result = run(command, "next", str(whole), "--voice-over", "clip=5.1")

        assert result.status == EXIT_REFUSED
        assert "the voice line over it runs 5.10 s" in result.err

    def test_a_form_that_is_not_a_shot_and_seconds_is_a_usage_error(
        self, command: PlanCommand, whole: Path
    ) -> None:
        with pytest.raises(SystemExit):
            run(command, "check", str(whole), "--gaps", "--voice-over", "five")
