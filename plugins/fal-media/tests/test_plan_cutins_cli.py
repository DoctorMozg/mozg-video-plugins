"""`falkit plan cutins`: inserts proposed over the takes kept in a first pass, and written on the
user's word."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_journal_docs import JournalRig
from fal_plan_cli_docs import PutRows, document_of, run
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import pinned as pinned
from fal_plan_docs import CLIP, Call, MakeFile, plan, request, rows_of, write_plan
from fal_qc_docs import Fault, lay, record_of
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.judge_motion_file import write_motion
from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan
from falkit.metrics_file import Method, record_metrics
from falkit.plan_cli import PlanCommand
from falkit.plan_loader import load_plan

SHA = "d" * 64
MASTER = {
    "id": "m1",
    "links": {"shot_id": "s02"},
    "input": {"duration": "6"},
    "shows": {"props": [{"name": "Scissors"}]},
}
SENT = {"duration": "6", "end_user_id": "m1-a1"}
LINE = {
    "shot_id": "s02",
    "text": "She picks up the scissors and cuts the cord.",
    "est_duration_s": 4.4,
}


def scan_with(*impacts: float) -> TakeScan:
    events = tuple(
        ScanEvent("impact", round(at * 24) + 1, round(at * 24) + 1, at, at, 40.0) for at in impacts
    )
    times = tuple(round(n / 24, 6) for n in range(144))
    return TakeScan(144, 24, 6.0, times, events, "t", "test", scan_version=2)


@pytest.fixture
def take(make_file: MakeFile) -> Path:
    return make_file("generated/m1-t1.mp4", b"a take; only its scan and metrics are read")


def keep(take: Path, *impacts: float, window: tuple[float, float] = (0.5, 5.5)) -> None:
    write_motion(take, SHA, scan_with(*impacts))
    kept = {"window": {"from_s": window[0], "to_s": window[1]}}
    record_metrics(take, SHA, {"window": kept}, [Method("window", "1")])


@pytest.fixture
def made(make_file: MakeFile, put_rows: PutRows, take: Path) -> Path:
    """One master of 6 s, its take verified and kept from 0.5 to 5.5 s, an impact at 1.9 s."""
    keep(take, 1.9)
    put_rows(*rows_of(Call("t1", CLIP, SENT, file_path=str(take), file_sha256=SHA)))
    return write_plan(make_file, plan(request(**MASTER)))


class TestTheProposals:
    def test_an_impact_in_the_kept_part_gets_an_insert_priced_and_not_run(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = run(command, "cutins", str(made))

        assert result.status == EXIT_OK, result.err
        assert "cut-in s02-cut1 over s02 at 1.40 s for 2 s: the scan finds an impact" in result.out
        assert "still s02-cut1-still, then take s02-cut1 on" in result.out
        assert "expected $" in result.out
        assert "nothing runs" in result.out

    def test_the_json_carries_them(self, command: PlanCommand, made: Path) -> None:
        document = document_of(run(command, "cutins", str(made), "--json"))

        cutins = document["cutins"]
        assert isinstance(cutins, list)
        assert [(each["id"], each["over"], each["at_s"], each["kind"]) for each in cutins] == [
            ("s02-cut1", "s02", 1.4, "action")
        ]
        assert cutins[0]["requests"] == ["s02-cut1-still", "s02-cut1"]

    def test_the_words_over_the_master_add_the_prop_they_name(
        self, command: PlanCommand, made: Path, take: Path, tmp_path: Path
    ) -> None:
        keep(take, 0.6)  # far enough from the word to keep both
        package = tmp_path / "package.json"
        package.write_text(json.dumps({"narration": [LINE]}), encoding="utf-8")

        document = document_of(
            run(command, "cutins", str(made), "--package", str(package), "--json")
        )

        found = {each["kind"]: each for each in document["cutins"]}  # type: ignore[attr-defined]
        assert found["prop"]["at_s"] == 1.7
        assert "scissors" in found["prop"]["why"]

    def test_a_package_that_cannot_be_read_is_refused(
        self, command: PlanCommand, made: Path, tmp_path: Path
    ) -> None:
        result = run(command, "cutins", str(made), "--package", str(tmp_path / "none.json"))

        assert result.status == EXIT_REFUSED
        assert "cannot be read" in result.err

    def test_a_master_with_no_scan_is_named_and_left_out(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        Path(str(take) + ".motion.json").unlink()

        result = run(command, "cutins", str(made))

        assert result.status == EXIT_OK
        assert "no cut-in is proposed" in result.out
        assert "m1 is left out" in result.err

    def test_an_impact_outside_the_kept_part_gets_none(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        keep(take, 0.3, 4.8, window=(0.5, 4.5))  # 4 s kept: within the uncut limit

        assert "no cut-in is proposed" in run(command, "cutins", str(made)).out

    def test_a_take_that_is_not_verified_is_no_master_yet(
        self, command: PlanCommand, make_file: MakeFile, put_rows: PutRows, take: Path
    ) -> None:
        keep(take, 1.9)
        put_rows(*rows_of(Call("t1", CLIP, SENT, state="pending", file_path=str(take))))

        result = run(command, "cutins", str(write_plan(make_file, plan(request(**MASTER)))))

        assert "no cut-in is proposed" in result.out

    def test_a_plan_with_problems_is_refused(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        bad = write_plan(make_file, plan(request(id="a b")))

        assert run(command, "cutins", str(bad)).status == EXIT_FAILED


class TestACoverForAFault:
    PULL_OUT = Fault("pull_out", "critical", tag="cut", timed=True, from_s=1.9, to_s=2.1)

    def flagged(self, take: Path, journal_rig: JournalRig) -> None:
        lay(take, record_of("flag", self.PULL_OUT, sha256=SHA))
        journal_rig.verdict(verdict="redo", by="judge", sha=SHA)

    def test_a_fault_of_the_master_gets_a_cover_insert_over_it(
        self, command: PlanCommand, made: Path, take: Path, journal_rig: JournalRig
    ) -> None:
        keep(take)
        self.flagged(take, journal_rig)

        result = run(command, "cutins", str(made))

        assert result.status == EXIT_OK, result.err
        assert (
            "cut-in s02-cut1 over s02 at 1.10 s for 2 s: covers a fault at 1.40 to 1.60 s"
            in result.out
        )
        assert "falkit review --covered-by s02-cut1 passes m1 under it" in result.out

    def test_the_cover_covers_the_fault_it_is_for(
        self, command: PlanCommand, made: Path, take: Path, journal_rig: JournalRig
    ) -> None:
        keep(take)
        self.flagged(take, journal_rig)

        found = document_of(run(command, "cutins", str(made), "--json"))["cutins"][0]  # type: ignore[index]

        assert found["kind"] == "cover"
        assert found["at_s"] <= 1.4
        assert found["at_s"] + found["seconds"] >= 1.6

    def test_a_master_with_no_fault_gets_no_cover(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        keep(take, window=(0.5, 4.5))  # 4 s kept: within the uncut limit

        assert "no cut-in is proposed" in run(command, "cutins", str(made)).out


class TestAPaceInsertForALongStretch:
    def test_a_kept_master_past_the_limit_with_no_moment_gets_one_in_the_middle(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        keep(take, window=(0.5, 6.0))  # 5.5 s kept, no impact

        document = document_of(run(command, "cutins", str(made), "--json"))

        cutins = document["cutins"]
        assert isinstance(cutins, list)
        (found,) = cutins
        assert (found["kind"], found["at_s"], found["seconds"]) == ("pace", 1.75, 2)
        assert "no cut" in found["why"]
        assert found["expected_usd"] > 0

    def test_it_is_told_priced_and_not_run(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        keep(take, window=(0.5, 6.0))

        result = run(command, "cutins", str(made))

        assert (
            "cut-in s02-cut1 over s02 at 1.75 s for 2 s: breaks 5.50 s of the master" in result.out
        )
        assert "expected $" in result.out
        assert "nothing runs" in result.out

    def test_an_insert_for_an_impact_that_already_breaks_the_stretch_asks_no_pace(
        self, command: PlanCommand, made: Path
    ) -> None:
        document = document_of(run(command, "cutins", str(made), "--json"))

        assert [each["kind"] for each in document["cutins"]] == ["action"]  # type: ignore[attr-defined]

    def test_a_pace_insert_can_be_written_into_the_plan(
        self, command: PlanCommand, made: Path, take: Path
    ) -> None:
        keep(take, window=(0.5, 6.0))

        result = run(command, "cutins", str(made), "--add", "s02-cut1")

        assert result.status == EXIT_OK, result.err
        assert "s02-cut1" in made.read_text(encoding="utf-8")


SPEECH = "Nobody believed that the old boat would hold"


def speaking_package(tmp_path: Path, mode: str = "lip_sync") -> Path:
    package = {
        "characters": [
            {"id": "fisherman", "name": "The fisherman"},
            {"id": "clerk", "name": "The clerk"},
        ],
        "shots": [{"id": "s02", "characters": ["fisherman", "clerk"]}],
        "narration": [
            {
                "shot_id": "s02",
                "text": SPEECH,
                "est_duration_s": 4.4,
                "speaker_ref": "fisherman",
                "delivery_mode": mode,
            }
        ],
    }
    path = tmp_path / "speaking.json"
    path.write_text(json.dumps(package), encoding="utf-8")
    return path


class TestAReactionToASpeaker:
    def test_a_listener_is_proposed_inside_the_speech_and_breaks_the_stretch(
        self, command: PlanCommand, made: Path, take: Path, tmp_path: Path
    ) -> None:
        keep(take, window=(0, 6.0))  # 6 s kept, no impact

        document = document_of(
            run(
                command, "cutins", str(made), "--package", str(speaking_package(tmp_path)), "--json"
            )
        )

        cutins = document["cutins"]
        assert isinstance(cutins, list)
        (found,) = cutins  # the cut-in alone leaves 1.3 s and 2.7 s: no pace insert is needed
        assert (found["kind"], found["at_s"], found["seconds"]) == ("reaction", 1.3, 2)
        assert "The clerk" in found["why"]
        assert found["expected_usd"] > 0

    def test_it_is_told_priced_and_not_run(
        self, command: PlanCommand, made: Path, take: Path, tmp_path: Path
    ) -> None:
        keep(take, window=(0, 6.0))

        result = run(command, "cutins", str(made), "--package", str(speaking_package(tmp_path)))

        assert "cut-in s02-cut1 over s02 at 1.30 s for 2 s: The clerk" in result.out
        assert "nothing runs" in result.out

    def test_a_voice_over_gets_the_pace_insert_alone(
        self, command: PlanCommand, made: Path, take: Path, tmp_path: Path
    ) -> None:
        keep(take, window=(0, 6.0))
        package = speaking_package(tmp_path, mode="voice_over")

        document = document_of(
            run(command, "cutins", str(made), "--package", str(package), "--json")
        )

        assert [each["kind"] for each in document["cutins"]] == ["pace"]  # type: ignore[attr-defined]

    def test_a_reaction_can_be_written_into_the_plan(
        self, command: PlanCommand, made: Path, take: Path, tmp_path: Path
    ) -> None:
        keep(take, window=(0, 6.0))
        package = speaking_package(tmp_path)

        result = run(command, "cutins", str(made), "--package", str(package), "--add", "s02-cut1")

        assert result.status == EXIT_OK, result.err
        written = load_plan(made).plan
        assert written is not None
        insert = written.steps[-1].insert
        assert (insert.over, insert.at_s) == ("s02", 1.3)  # type: ignore[union-attr]


class TestWritingThem:
    def test_the_named_cutin_goes_into_the_plan_after_its_master(
        self, command: PlanCommand, made: Path
    ) -> None:
        result = run(command, "cutins", str(made), "--add", "s02-cut1")

        assert result.status == EXIT_OK, result.err
        written = load_plan(made).plan
        assert written is not None
        assert [step.id for step in written.steps] == ["m1", "s02-cut1-still", "s02-cut1"]
        insert = written.steps[2].insert
        assert (insert.over, insert.at_s, insert.seconds) == ("s02", 1.4, 2)  # type: ignore[union-attr]
        assert json.loads(made.read_text(encoding="utf-8"))["contract_version"] == "0.11.0"

    def test_a_cutin_written_is_not_proposed_again(self, command: PlanCommand, made: Path) -> None:
        run(command, "cutins", str(made), "--add", "s02-cut1")

        assert "no cut-in is proposed" in run(command, "cutins", str(made)).out

    def test_a_name_that_is_not_a_proposal_writes_nothing(
        self, command: PlanCommand, made: Path
    ) -> None:
        before = made.read_text(encoding="utf-8")

        result = run(command, "cutins", str(made), "--add", "s02-cut9")

        assert result.status == EXIT_REFUSED
        assert "no proposed cut-in s02-cut9" in result.err
        assert made.read_text(encoding="utf-8") == before

    def test_the_plan_with_a_cutin_still_passes_its_checks(
        self, command: PlanCommand, made: Path
    ) -> None:
        run(command, "cutins", str(made), "--add", "s02-cut1")

        assert run(command, "check", str(made)).status == EXIT_OK


class TestSetOnTheTake:
    def written_take(self, path: Path) -> dict[str, object]:
        found = json.loads(path.read_text(encoding="utf-8"))["requests"]
        return next(each for each in found if each["id"] == "s02-cut1")["input"]  # type: ignore[no-any-return]

    def test_a_value_set_goes_into_the_input_of_the_take_only(
        self, pinned: PlanCommand, made: Path
    ) -> None:
        result = run(pinned, "cutins", str(made), "--add", "s02-cut1", "--set", "draft=true")

        assert result.status == EXIT_OK, result.err
        assert self.written_take(made)["draft"] is True
        still = next(
            each
            for each in json.loads(made.read_text(encoding="utf-8"))["requests"]
            if each["id"] == "s02-cut1-still"
        )
        assert "draft" not in still["input"]

    def test_an_unknown_field_is_refused_by_the_check_and_nothing_is_written(
        self, pinned: PlanCommand, made: Path
    ) -> None:
        before = made.read_text(encoding="utf-8")

        result = run(pinned, "cutins", str(made), "--add", "s02-cut1", "--set", "no_such=1")

        assert result.status == EXIT_REFUSED
        assert "no_such" in result.err
        assert made.read_text(encoding="utf-8") == before

    def test_a_plan_with_a_relative_file_token_takes_a_cutin(
        self, command: PlanCommand, made: Path, make_file: MakeFile
    ) -> None:
        make_file("refs/photo.png", b"a picture")
        document = json.loads(made.read_text(encoding="utf-8"))
        document["requests"].insert(
            0,
            {
                "id": "ref",
                "kind": "image",
                "endpoint": "google/nano-banana-2.1/edit",
                "input": {"prompt": "a vendor", "image_urls": ["@file:refs/photo.png"]},
            },
        )
        made.write_text(json.dumps(document), encoding="utf-8")

        result = run(command, "cutins", str(made), "--add", "s02-cut1")

        assert result.status == EXIT_OK, result.err


class TestWhatTheMasterAlreadyHolds:
    def test_an_insert_over_the_shot_already_there_keeps_its_distance(
        self, command: PlanCommand, made: Path, make_file: MakeFile
    ) -> None:
        held = request(
            id="s02-held",
            links={"shot_id": "s02-held"},
            insert={"over": "s02", "at_s": 1.5, "seconds": 2},
        )
        document = plan(request(**MASTER), held)
        crowded = write_plan(make_file, document, "crowded.json")

        assert "no cut-in is proposed" in run(command, "cutins", str(crowded)).out

    def test_an_insert_is_no_master(
        self, command: PlanCommand, made: Path, make_file: MakeFile
    ) -> None:
        inserted = request(**MASTER, insert={"over": "s01", "at_s": 0, "seconds": 2})
        covered = write_plan(make_file, plan(inserted), "inserted.json")

        assert "no cut-in is proposed" in run(command, "cutins", str(covered)).out
