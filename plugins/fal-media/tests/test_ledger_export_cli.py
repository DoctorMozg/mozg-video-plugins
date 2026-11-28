"""`falkit ledger export`: the document for a plan, tied to the ledger as `plan status` ties it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_contract_docs import pinned_version, schema_errors
from fal_fetch_cli_docs import OTHER_SHA, SHA, fetched_file, finished
from fal_fetch_docs import CLIP_PROBE, CLIP_URL, FakePricer
from fal_journal_docs import JournalRig
from fal_ledger_cli_docs import (
    RecordingLock,
    document_of,
    file_bytes,
    object_at,
    objects_at,
    run,
    run_export_of_all,
)
from fal_ledger_docs import NOON, FakeClock, PutRows, encoded, utc_day
from fal_ledger_docs import event as row
from fal_ledger_export_docs import (
    HARBOUR_PLAN,
    HASH,
    WORK_BEGAN,
    Shoot,
    entries_by_id,
    file_record,
    with_files,
)
from fal_motion_docs import event, scan_of
from fal_plan_cli_docs import pinned_command
from fal_plan_docs import (
    Call,
    MakeFile,
    demo_marker,
    loose_schemas,
    shipped_models,
    vertical_plan,
    write_plan,
)
from fal_qc_docs import HEAD, Fault, lay, record_of
from fal_review_docs import PICTURE, digest
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.config import LEDGER_NAME
from falkit.fetch_record import FetchRecorder
from falkit.journal_store import Journal
from falkit.judge_motion_file import write_motion
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.ledger_events import Event
from falkit.ledger_file import LedgerFile
from falkit.ledger_pick import PICK_TOPIC
from falkit.metrics_file import Method, record_metrics
from falkit.settle import Settlement

PLAN_ID = "harbour-morning-plan"
# The calls of one working day, in the order the ledger holds them.
DAY = [
    "toolu_plate",
    "toolu_ref",
    "toolu_s01",
    "toolu_s02_first",
    "toolu_adhoc",
    "toolu_s02_retake",
    "toolu_s04_changed",
]


@pytest.fixture
def command(ledger: Ledger) -> LedgerCommand:
    """The command as a person runs it: on the schemas the plugin ships."""
    return LedgerCommand(lambda: ledger)


@pytest.fixture
def shoot_for(ledger: Ledger, put_rows: PutRows) -> Callable[[Path], Shoot]:
    def start(plan_file: Path) -> Shoot:
        return Shoot(pinned_command(shipped_models, lambda: ledger), plan_file, put_rows)

    return start


@pytest.fixture
def harbour_day(shoot_for: Callable[[Path], Shoot], put_rows: PutRows) -> Shoot:
    """A refused take and its retake, a call off the plan, and one whose input was changed."""
    shoot = shoot_for(HARBOUR_PLAN)
    shoot.call("harbour-plate", "toolu_plate")
    shoot.call("fisherman-ref", "toolu_ref")
    shoot.call("s01", "toolu_s01")
    refused = shoot.call("s02", "toolu_s02_first", "refused")
    elsewhere = Call("toolu_adhoc", "fal-ai/flux/dev", {"prompt": "a gull"}, started=NOON - 3000)
    put_rows(*with_files(elsewhere.rows(), [file_record(path="/srv/out/gull.png")]))
    shoot.resend(refused, "toolu_s02_retake", take=2)
    shoot.call("s04", "toolu_s04_changed", "failed", duration="5")
    return shoot


def exported(command: LedgerCommand, plan_file: Path) -> dict[str, object]:
    result = run_export_of_all(command, "export", "--plan", str(plan_file))
    assert (result.status, result.err) == (EXIT_OK, "")
    return document_of(result)


def kept_takes(document: dict[str, object]) -> list[str]:
    """The calls whose file the export keeps for its shot, in the order they began."""
    return [
        call
        for call, entry in entries_by_id(document).items()
        if "files" in entry and any(file.get("kept") for file in objects_at(entry, "files"))
    ]


@pytest.mark.usefixtures("harbour_day")
class TestTheDocumentOfTheContractsOwnPlan:
    def test_each_call_is_one_entry_in_the_order_the_ledger_holds_them(
        self, command: LedgerCommand
    ) -> None:
        assert list(entries_by_id(exported(command, HARBOUR_PLAN))) == DAY

    def test_the_header_names_the_plan_and_the_moment_of_the_export(
        self, command: LedgerCommand
    ) -> None:
        document = exported(command, HARBOUR_PLAN)

        assert document["contract_version"] == pinned_version("generation-ledger")
        assert document["plan_id"] == PLAN_ID
        assert document["created_at"] == "2026-10-24T12:00:00Z"

    @pytest.mark.parametrize(
        ("call", "step", "attempt"),
        [
            ("toolu_plate", "harbour-plate", 1),
            ("toolu_ref", "fisherman-ref", 1),
            ("toolu_s01", "s01", 1),
            ("toolu_s02_first", "s02", 1),
            ("toolu_s02_retake", "s02", 2),
        ],
    )
    def test_a_call_of_a_request_carries_the_request_the_plan_and_the_take(
        self, command: LedgerCommand, call: str, step: str, attempt: int | None
    ) -> None:
        entry = entries_by_id(exported(command, HARBOUR_PLAN))[call]

        assert (entry["step_id"], entry["plan_id"], entry.get("attempt")) == (
            step,
            PLAN_ID,
            attempt,
        )

    def test_a_refused_take_and_its_retake_are_two_entries_of_one_request(
        self, command: LedgerCommand
    ) -> None:
        entries = entries_by_id(exported(command, HARBOUR_PLAN))

        refused, retake = entries["toolu_s02_first"], entries["toolu_s02_retake"]
        assert (refused["state"], retake["state"]) == ("refused", "verified")
        assert (refused["marker"], retake["marker"]) == (
            demo_marker("s02", 1, PLAN_ID),
            demo_marker("s02", 2, PLAN_ID),
        )

    def test_a_refusal_says_why(self, command: LedgerCommand) -> None:
        entry = entries_by_id(exported(command, HARBOUR_PLAN))["toolu_s02_first"]

        assert entry["error"] == {"kind": "content_policy"}

    @pytest.mark.parametrize(
        ("call", "links"),
        [
            ("toolu_plate", {"asset_id": "harbour-plate"}),
            ("toolu_s01", {"shot_id": "s01"}),
            ("toolu_s02_retake", {"shot_id": "s02"}),
        ],
    )
    def test_the_links_of_a_request_go_with_its_calls(
        self, command: LedgerCommand, call: str, links: dict[str, str]
    ) -> None:
        assert entries_by_id(exported(command, HARBOUR_PLAN))[call]["links"] == links

    def test_a_call_that_belongs_to_no_request_stays_ad_hoc(self, command: LedgerCommand) -> None:
        entry = entries_by_id(exported(command, HARBOUR_PLAN))["toolu_adhoc"]

        assert not {"step_id", "plan_id", "attempt", "links", "marker"} & set(entry)

    def test_a_call_whose_input_was_changed_is_ad_hoc_but_keeps_its_marker(
        self, command: LedgerCommand
    ) -> None:
        entry = entries_by_id(exported(command, HARBOUR_PLAN))["toolu_s04_changed"]

        assert entry["marker"] == demo_marker("s04", 1, PLAN_ID)
        assert not {"step_id", "plan_id", "attempt", "links"} & set(entry)

    def test_it_ties_the_calls_plan_status_takes_for_each_request_and_no_others(
        self, command: LedgerCommand, harbour_day: Shoot
    ) -> None:
        taken = {
            str(call["tool_use_id"]): str(row["id"])
            for row in objects_at(harbour_day.status(), "requests")
            for call in objects_at(row, "calls")
            if call["match"] == "take"
        }

        entries = entries_by_id(exported(command, HARBOUR_PLAN))

        assert {
            call: entry["step_id"] for call, entry in entries.items() if "step_id" in entry
        } == taken

    def test_the_whole_document_fits_the_contract(self, command: LedgerCommand) -> None:
        assert schema_errors("generation-ledger", exported(command, HARBOUR_PLAN)) == []

    def test_each_shot_keeps_its_newest_take_that_was_delivered(
        self, command: LedgerCommand
    ) -> None:
        assert kept_takes(exported(command, HARBOUR_PLAN)) == ["toolu_s01", "toolu_s02_retake"]

    def test_the_calls_that_are_over_are_charged_what_the_listing_counts_for_them(
        self, command: LedgerCommand
    ) -> None:
        entries = entries_by_id(exported(command, HARBOUR_PLAN)).values()
        totals = object_at(document_of(run(command, "show", "--json")), "totals")

        charged = sum(float(str(entry["usd_charged"])) for entry in entries)

        assert charged == float(str(totals["charged_usd"])) + float(str(totals["held_usd"]))


OLDER, NEWER = "toolu_s01_older", "toolu_s01_newer"


def pick_of_older(**changes: object) -> Event:
    """The row of a pick the user applied: the older take of s01 over the newer."""
    fields: dict[str, object] = {
        "plan_id": PLAN_ID,
        "step_id": "s01",
        "sheets": ["sheet-1", "sheet-2"],
        "take": OLDER,
        "sha256": HASH,
        "over": [NEWER],
        "both_orders": True,
        "applied": True,
        "why": "The gull crosses the frame.",
        "by": "user",
    }
    return row("note", NOON - 60, topic=PICK_TOPIC, **(fields | changes))


def verdict(call: str, given: str, t: float = NOON - 120) -> Event:
    reason = {"reason": "the gull is gone"} if given == "redo" else {}
    return row("reviewed", t, tool_use_id=call, file_sha256=HASH, verdict=given, **reason)


class TestAPickTheUserApplied:
    @pytest.fixture(autouse=True)
    def two_passed(self, shoot_for: Callable[[Path], Shoot], put_rows: PutRows) -> None:
        """Two takes of s01, both passed, so dvr's bind would weigh either."""
        shoot = shoot_for(HARBOUR_PLAN)
        shoot.call("harbour-plate", "toolu_plate")
        shoot.call("fisherman-ref", "toolu_ref")
        for call in (OLDER, NEWER):
            shoot.call("s01", call)
            put_rows(verdict(call, "pass"))

    def test_without_one_the_newer_passed_take_is_kept(self, command: LedgerCommand) -> None:
        assert kept_takes(exported(command, HARBOUR_PLAN)) == [NEWER]

    def test_it_keeps_the_picked_older_take_and_its_passed_review(
        self, command: LedgerCommand, put_rows: PutRows
    ) -> None:
        put_rows(pick_of_older())

        document = exported(command, HARBOUR_PLAN)

        assert kept_takes(document) == [OLDER]
        [file] = objects_at(entries_by_id(document)[OLDER], "files")
        assert object_at(file, "review")["verdict"] == "pass"
        assert schema_errors("generation-ledger", document) == []

    def test_a_keep_that_beats_no_take_still_keeps_the_take(
        self, command: LedgerCommand, put_rows: PutRows
    ) -> None:
        put_rows(pick_of_older(over=[], sheets=[]))

        assert kept_takes(exported(command, HARBOUR_PLAN)) == [OLDER]

    @pytest.mark.parametrize(
        "changes",
        [
            {"applied": False, "by": "agent"},
            {"sha256": "d" * 64},
            {"plan_id": "another-plan"},
            {"step_id": "s02"},
        ],
        ids=["offered only", "other bytes", "another plan", "another request"],
    )
    def test_a_pick_that_does_not_name_the_take_as_applied_changes_no_kept_take(
        self, command: LedgerCommand, put_rows: PutRows, changes: dict[str, object]
    ) -> None:
        put_rows(pick_of_older(**changes))

        assert kept_takes(exported(command, HARBOUR_PLAN)) == [NEWER]

    def test_a_picked_take_sent_back_since_is_not_kept(
        self, command: LedgerCommand, put_rows: PutRows
    ) -> None:
        put_rows(pick_of_older(), verdict(OLDER, "redo", NOON - 30))

        assert kept_takes(exported(command, HARBOUR_PLAN)) == [NEWER]


class TestADefaultTheSchemaLeavesOut:
    @pytest.fixture
    def vertical(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, vertical_plan())

    @pytest.fixture
    def made(self, shoot_for: Callable[[Path], Shoot], vertical: Path) -> dict[str, Call]:
        """A plate, a clip made from it and a clip from text, each as `plan next` offered it."""
        shoot = shoot_for(vertical)
        return {
            "plate": shoot.call("plate", "toolu_plate"),
            "shot": shoot.call("shot", "toolu_shot"),
            "wide": shoot.call("wide", "toolu_wide"),
        }

    def test_a_clip_made_from_an_image_was_offered_without_the_ratio_of_the_plan(
        self, made: dict[str, Call]
    ) -> None:
        assert "aspect_ratio" not in made["shot"].payload
        assert made["wide"].payload["aspect_ratio"] == "9:16"

    def test_a_call_made_with_the_offered_input_still_belongs_to_its_request(
        self, command: LedgerCommand, vertical: Path, made: dict[str, Call]
    ) -> None:
        entries = entries_by_id(exported(command, vertical))

        assert {call: entries[f"toolu_{call}"].get("step_id") for call in made} == {
            "plate": "plate",
            "shot": "shot",
            "wide": "wide",
        }

    def test_the_schemas_the_command_is_given_decide_which_defaults_are_put_in(
        self, ledger: Ledger, vertical: Path, made: dict[str, Call]
    ) -> None:
        loose = LedgerCommand(lambda: ledger, loose_schemas)

        entries = entries_by_id(exported(loose, vertical))

        assert "step_id" not in entries["toolu_shot"]
        assert entries["toolu_wide"]["step_id"] == "wide"


@pytest.mark.usefixtures("harbour_day")
class TestCallsOfOtherProjects:
    """The shared ledger also holds `toolu_adhoc`, a call that no request of the plan takes."""

    def test_a_call_that_no_request_takes_is_left_out_and_counted(
        self, command: LedgerCommand
    ) -> None:
        result = run(command, "export", "--plan", str(HARBOUR_PLAN))

        assert result.status == EXIT_OK
        assert "toolu_adhoc" not in entries_by_id(document_of(result))
        assert result.err == (
            "falkit: 1 call(s) of the ledger tie to no request of the plans and were left out; "
            "name one with --call TOOL_USE_ID to export it\n"
        )

    def test_a_written_file_says_the_count_once_in_its_summary_and_not_again_on_stderr(
        self, command: LedgerCommand, tmp_path: Path
    ) -> None:
        target = tmp_path / "ledger.json"

        result = run(command, "export", "--plan", str(HARBOUR_PLAN), "--out", str(target))

        assert result.err == ""
        assert result.out.endswith(", 1 tied to no request left out\n")

    def test_a_call_made_with_another_input_than_planned_is_still_the_plans(
        self, command: LedgerCommand
    ) -> None:
        document = document_of(run(command, "export", "--plan", str(HARBOUR_PLAN)))

        assert "toolu_s04_changed" in entries_by_id(document)

    def test_a_call_named_is_exported_ad_hoc_and_no_longer_counted_as_left_out(
        self, command: LedgerCommand
    ) -> None:
        result = run(command, "export", "--plan", str(HARBOUR_PLAN), "--call", "toolu_adhoc")

        entry = entries_by_id(document_of(result))["toolu_adhoc"]
        assert "step_id" not in entry
        assert result.err == ""

    def test_the_summary_of_a_written_file_counts_the_calls_left_out(
        self, command: LedgerCommand, tmp_path: Path
    ) -> None:
        target = tmp_path / "ledger.json"

        result = run(command, "export", "--plan", str(HARBOUR_PLAN), "--out", str(target), "--json")

        summary = document_of(result)
        assert (summary["calls_left_out"], summary["ad_hoc"], summary["entries"]) == (1, 1, 6)

    def test_a_call_the_ledger_does_not_hold_is_refused_and_nothing_is_printed(
        self, command: LedgerCommand
    ) -> None:
        result = run(command, "export", "--plan", str(HARBOUR_PLAN), "--call", "toolu_nope")

        assert (result.status, result.out) == (EXIT_REFUSED, "")
        assert "--call names no call of the ledger: toolu_nope" in result.err


class TestTheLedgerIsOnlyRead:
    @pytest.mark.usefixtures("harbour_day")
    def test_the_file_is_the_same_after_an_export(
        self, command: LedgerCommand, ledger: Ledger
    ) -> None:
        before = file_bytes(ledger)

        run_export_of_all(command, "export", "--plan", str(HARBOUR_PLAN))

        assert file_bytes(ledger) == before

    @pytest.mark.usefixtures("harbour_day")
    def test_the_lock_is_taken_for_the_read_and_given_back(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        lock = RecordingLock()
        command = LedgerCommand(lambda: Ledger(fal_home, clock=clock, lock=lock, day_of=utc_day))

        run(command, "export", "--plan", str(HARBOUR_PLAN))

        assert lock.diary == ["taken", "given back"]

    def test_a_ledger_that_holds_nothing_gives_a_document_with_no_entries(
        self, command: LedgerCommand
    ) -> None:
        document = exported(command, HARBOUR_PLAN)

        assert document["entries"] == []
        assert schema_errors("generation-ledger", document) == []

    @pytest.mark.usefixtures("harbour_day")
    def test_json_without_a_file_changes_nothing(self, command: LedgerCommand) -> None:
        plain = run_export_of_all(command, "export", "--plan", str(HARBOUR_PLAN))
        asked = run_export_of_all(command, "export", "--plan", str(HARBOUR_PLAN), "--json")

        assert asked == plain


class TestTheMomentOfTheExport:
    def test_it_is_the_clock_of_the_ledger_not_the_time_of_the_calls(
        self, command: LedgerCommand, clock: FakeClock
    ) -> None:
        clock.now = WORK_BEGAN + 7

        assert exported(command, HARBOUR_PLAN)["created_at"] == "2026-10-24T10:00:07Z"


class TestAFileThatFetchRecorded:
    @pytest.fixture
    def fetched(self, ledger: Ledger, put_rows: PutRows, tmp_path: Path) -> Path:
        """The call `toolu_1`, finished, and its one file recorded by the real recorder."""
        recorder = FetchRecorder(ledger, FakePricer(Settlement(0.75, "estimated from the files")))
        put_rows(*finished(CLIP_URL))
        work = recorder.plan("toolu_1")
        recorder.record(work, fetched_file(tmp_path))
        recorder.finish(work)
        return tmp_path / "call.mp4"

    @pytest.fixture
    def anything(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, vertical_plan())

    def test_it_is_exported_with_its_path_size_hash_address_and_measure(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        entry = entries_by_id(document)["toolu_1"]
        assert objects_at(entry, "files") == [
            {
                "path": str(fetched),
                "name": "call.mp4",
                "bytes": 1234,
                "sha256": SHA,
                "url": CLIP_URL,
                "probe": CLIP_PROBE.as_record(),
            }
        ]

    def test_the_document_with_it_fits_the_contract(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        assert schema_errors("generation-ledger", document) == []

    def test_its_qc_holds_the_findings_of_the_judge_and_the_decision_on_them(
        self, ledger: Ledger, anything: Path, fetched: Path, journal_rig: JournalRig
    ) -> None:
        lay(fetched, record_of("flag", Fault("support"), Fault("sign", "major"), sha256=SHA))
        journal_rig.verdict(verdict="redo", by="judge", sha=SHA)
        journal_rig.verdict(by="user", sha=SHA)

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert [(r["code"], r["disposition"], r["decided_by"]) for r in objects_at(file, "qc")] == [
            ("support", "best_possible", "user"),
            ("sign", "best_possible", "user"),
        ]
        assert schema_errors("generation-ledger", document) == []

    def test_its_onsets_end_state_and_usable_stretches_come_from_beside_it(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        scan = scan_of(60, event("impact", 20), event("flash", 33))
        write_motion(fetched, SHA, replace(scan, scan_version=2))
        cup = Fault("cup", "major", from_s=0.5, to_s=0.75)
        ending = {"at_s": 2.5, "from": "last_frame", "ref": "L", "frame": 60, "light": "dusk"}
        lay(fetched, record_of("flag", cup, sha256=SHA) | {"observed": [ending]})

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert (file["impacts"], file["observed"], file["usable"]) == (
            [{"at_s": 0.792}],
            [{"at_s": 2.5, "light": "dusk"}],
            [
                {"from_s": 0.0, "to_s": 0.25, "source": "judge"},
                {"from_s": 1.0, "to_s": 1.333, "source": "judge"},
                {"from_s": 1.375, "to_s": 2.5, "source": "judge"},
            ],
        )
        assert schema_errors("generation-ledger", document) == []

    def test_the_stretch_the_user_chose_in_the_journal_is_exported(
        self, ledger: Ledger, anything: Path, fetched: Path, journal: Journal
    ) -> None:
        write_motion(fetched, SHA, replace(scan_of(60), scan_version=2))
        chose = [{"from_s": 1.0, "to_s": 2.0}]
        journal.add(
            "verdict", HEAD, {"by": "user", "verdict": "pass", "file_sha256": SHA, "usable": chose}
        )

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert file["usable"] == [{"from_s": 1.0, "to_s": 2.0, "source": "user"}]

    def _measured(
        self, fetched: Path, window: tuple[float, float], speech_from_s: float | None
    ) -> None:
        measures: dict[str, object] = {
            "window": {"window": {"from_s": window[0], "to_s": window[1]}}
        }
        if speech_from_s is not None:
            heard = {"from_s": speech_from_s, "to_s": speech_from_s + 0.975, "class": "Speech"}
            measures["speech"] = {"readable": True, "windows": [{**heard, "score": 0.9}]}
        record_metrics(fetched, SHA, measures, [Method("test-measure", "1")])

    def test_a_window_that_starts_after_the_first_speech_is_exported_from_the_speech(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        write_motion(fetched, SHA, replace(scan_of(60), scan_version=2))
        self._measured(fetched, (0.333, 2.0), speech_from_s=0.0)

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert file["usable"] == [{"from_s": 0.0, "to_s": 2.0, "source": "measure"}]

    def test_a_settling_start_does_not_cut_a_take_that_speaks_from_zero(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        write_motion(fetched, SHA, replace(scan_of(60, event("bad_start", 1, 8)), scan_version=2))
        self._measured(fetched, (0.333, 2.0), speech_from_s=0.0)

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert file["usable"] == [{"from_s": 0.0, "to_s": 2.0, "source": "measure"}]

    def test_with_no_scan_the_window_moves_back_to_the_speech_too(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        self._measured(fetched, (0.5, 3.5), speech_from_s=0.0)

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert file["usable"] == [{"from_s": 0.0, "to_s": 3.5, "source": "measure"}]

    def test_a_window_that_starts_before_the_speech_is_exported_as_it_is(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        self._measured(fetched, (0.5, 3.5), speech_from_s=1.0)

        document = exported(LedgerCommand(lambda: ledger, loose_schemas), anything)

        [file] = objects_at(entries_by_id(document)["toolu_1"], "files")
        assert file["usable"] == [{"from_s": 0.5, "to_s": 3.5, "source": "measure"}]

    def test_a_judge_record_for_other_bytes_is_left_out_and_named(
        self, ledger: Ledger, anything: Path, fetched: Path
    ) -> None:
        lay(fetched, record_of("flag", Fault("support"), sha256=OTHER_SHA))

        result = run_export_of_all(
            LedgerCommand(lambda: ledger, loose_schemas), "export", "--plan", str(anything)
        )

        [file] = objects_at(entries_by_id(document_of(result))["toolu_1"], "files")
        assert "qc" not in file
        assert result.err == (
            f"falkit: warning: a judge record is not in the qc: beside {fetched}: "
            "call.mp4.judge.json is left out: it was made for other bytes than the file holds\n"
        )

    def test_a_journal_that_cannot_be_read_leaves_every_finding_open_and_says_so(
        self, ledger: Ledger, anything: Path, fetched: Path, journal: Journal
    ) -> None:
        lay(fetched, record_of("flag", Fault("support"), sha256=SHA))
        journal.path.parent.mkdir(parents=True, exist_ok=True)
        journal.path.mkdir()

        result = run_export_of_all(
            LedgerCommand(lambda: ledger, loose_schemas), "export", "--plan", str(anything)
        )

        [file] = objects_at(entries_by_id(document_of(result))["toolu_1"], "files")
        assert objects_at(file, "qc")[0]["disposition"] == "open"
        assert result.err.startswith(
            "falkit: warning: the journal cannot be read, so no decision on a finding counts: "
        )


def put_in(home: Path, *rows: Event) -> None:
    """Rows in the ledger of another home, as the sessions that ran under it wrote them."""
    LedgerFile(home / LEDGER_NAME).append(encoded(*rows))


def taken_elsewhere(shoot: Shoot, step: str, tool_use_id: str, minute: int) -> list[Event]:
    """A verified take of the request, filed by a session under another home."""
    endpoint, sent = shoot.offer(step)
    link = f"https://v3.fal.media/files/{tool_use_id}.png"
    made = Call(tool_use_id, endpoint, sent, started=WORK_BEGAN + 60 * minute, url=link)
    saved = file_record(path=f"/srv/out/{tool_use_id}.png", name=f"{tool_use_id}.png", url=link)
    return with_files(made.rows(), [saved])


def with_homes(*homes: Path) -> list[str]:
    """The export of the harbour plan that reads these other homes too."""
    return ["export", "--plan", str(HARBOUR_PLAN), *(f"--home={home}" for home in homes)]


def listing(home: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(home.iterdir())}


@pytest.fixture
def older(tmp_path: Path) -> Path:
    """The home an earlier session of the same film ran under."""
    home = tmp_path / "older-home"
    home.mkdir()
    return home


@pytest.fixture
def shoot(shoot_for: Callable[[Path], Shoot]) -> Shoot:
    return shoot_for(HARBOUR_PLAN)


class TestSeveralHomes:
    def test_the_calls_of_another_home_join_the_document_in_the_order_they_began(
        self, command: LedgerCommand, shoot: Shoot, older: Path
    ) -> None:
        shoot.call("harbour-plate", "toolu_plate")
        put_in(older, *taken_elsewhere(shoot, "fisherman-ref", "toolu_ref", -10))
        put_in(older, *taken_elsewhere(shoot, "s01", "toolu_s01", 30))

        result = run(command, *with_homes(older))

        assert (result.status, result.err) == (EXIT_OK, "")
        entries = entries_by_id(document_of(result))
        assert list(entries) == ["toolu_ref", "toolu_plate", "toolu_s01"]
        assert (entries["toolu_s01"]["step_id"], entries["toolu_s01"]["attempt"]) == ("s01", 1)
        assert schema_errors("generation-ledger", document_of(result)) == []

    def test_without_another_home_the_document_is_the_one_of_this_home(
        self, command: LedgerCommand, shoot: Shoot, older: Path
    ) -> None:
        shoot.call("harbour-plate", "toolu_plate")
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))

        assert list(entries_by_id(exported(command, HARBOUR_PLAN))) == ["toolu_plate"]

    def test_the_other_home_is_read_without_its_lock_and_nothing_is_written_there(
        self, command: LedgerCommand, shoot: Shoot, older: Path
    ) -> None:
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))
        before = listing(older)

        run(command, *with_homes(older))

        assert listing(older) == before

    def test_the_decisions_in_the_journal_of_the_other_home_count_for_its_files(
        self,
        command: LedgerCommand,
        shoot: Shoot,
        older: Path,
        make_file: MakeFile,
        clock: FakeClock,
    ) -> None:
        picture, sha = make_file("older/plate.png", PICTURE), digest(PICTURE)
        rows = taken_elsewhere(shoot, "harbour-plate", "toolu_plate", 0)
        put_in(older, *with_files(rows, [file_record(path=str(picture), sha256=sha)]))
        lay(picture, record_of("flag", Fault("support"), sha256=sha))
        decided = JournalRig(Journal(older, clock=clock), clock)
        decided.verdict("toolu_plate", "redo", by="judge", sha=sha)
        decided.verdict("toolu_plate", by="user", sha=sha)

        document = document_of(run(command, *with_homes(older)))

        [file] = objects_at(entries_by_id(document)["toolu_plate"], "files")
        [record] = objects_at(file, "qc")
        assert (record["disposition"], record["decided_by"]) == ("best_possible", "user")

    def test_a_call_in_both_homes_is_refused_and_nothing_is_printed(
        self, command: LedgerCommand, older: Path, put_rows: PutRows, shoot: Shoot
    ) -> None:
        rows = taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30)
        put_rows(*rows)
        put_in(older, *rows)

        result = run(command, *with_homes(older))

        assert (result.status, result.out) == (EXIT_REFUSED, "")
        assert result.err == (
            "falkit: the call toolu_old_plate is in two of the ledgers: give each home once, "
            "and never a copy of another\n"
        )

    def test_the_home_of_this_session_is_not_another(
        self, command: LedgerCommand, fal_home: Path, shoot: Shoot
    ) -> None:
        shoot.call("harbour-plate", "toolu_plate")

        result = run(command, *with_homes(fal_home))

        assert result.status == EXIT_REFUSED
        assert "is the home of this session, which is always read" in result.err

    def test_a_home_given_twice_is_refused(
        self, command: LedgerCommand, older: Path, shoot: Shoot
    ) -> None:
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))

        result = run(command, *with_homes(older, older))

        assert (result.status, result.err) == (
            EXIT_REFUSED,
            "falkit: a home is given twice: give each --home once\n",
        )

    def test_a_folder_that_holds_no_ledger_is_refused(
        self, command: LedgerCommand, older: Path
    ) -> None:
        result = run(command, *with_homes(older))

        assert (result.status, result.err) == (
            EXIT_REFUSED,
            f"falkit: there is no ledger at {older / LEDGER_NAME}: --home names the folder that "
            "holds one\n",
        )

    @pytest.mark.parametrize("home", ["", "nowhere"], ids=["blank", "a folder that is not there"])
    def test_a_home_that_is_no_folder_is_a_usage_error(
        self,
        command: LedgerCommand,
        tmp_path: Path,
        home: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        named = str(tmp_path / home) if home else home

        with pytest.raises(SystemExit) as stop:
            run_export_of_all(command, "export", "--plan", str(HARBOUR_PLAN), "--home", named)

        assert stop.value.code == EXIT_USAGE
        assert "argument --home" in capsys.readouterr().err

    def test_a_damaged_ledger_in_another_home_is_refused(
        self, command: LedgerCommand, older: Path, shoot: Shoot
    ) -> None:
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))
        with (older / LEDGER_NAME).open("ab") as ledger_file:
            ledger_file.write(b"not a row\n")

        result = run(command, *with_homes(older))

        assert (result.status, result.out) == (EXIT_REFUSED, "")
        assert result.err.startswith(
            f"falkit: the ledger at {older / LEDGER_NAME} has 1 damaged line(s), so it may lack "
            "calls; falkit never repairs a ledger: run `falkit doctor` with "
        )

    def test_a_cut_off_last_row_in_another_home_is_left_out_and_said(
        self, command: LedgerCommand, older: Path, shoot: Shoot
    ) -> None:
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))
        with (older / LEDGER_NAME).open("ab") as ledger_file:
            ledger_file.write(b'{"v":1,"ki')

        result = run(command, *with_homes(older))

        assert result.status == EXIT_OK
        assert "toolu_old_plate" in entries_by_id(document_of(result))
        assert result.err == (
            f"falkit: warning: the ledger at {older / LEDGER_NAME} ends in a cut-off row, which "
            "is left out\n"
        )

    def test_damage_in_this_home_still_ends_the_run_in_failure(
        self, command: LedgerCommand, ledger: Ledger, older: Path, shoot: Shoot
    ) -> None:
        shoot.call("harbour-plate", "toolu_plate")
        put_in(older, *taken_elsewhere(shoot, "harbour-plate", "toolu_old_plate", 30))
        with ledger.path.open("ab") as ledger_file:
            ledger_file.write(b"not a row\n")

        result = run(command, *with_homes(older))

        assert result.status == EXIT_FAILED
        assert "the ledger has 1 damaged line(s)" in result.err
