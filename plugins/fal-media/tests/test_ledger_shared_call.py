"""One voice call cut into two files, each for its own request: the derived file names its request,
the call is adopted for both, and the export gives each request an entry with its own file."""

from __future__ import annotations

import hashlib

import pytest
from fal_ledger_docs import NOON, PutRows, state_of
from fal_ledger_docs import rows_of as ledger_rows
from fal_ledger_export_docs import contract_errors, entries_in, export_of, file_record, with_files
from fal_plan_cli_docs import plan_command, run
from fal_plan_docs import (
    VOICE,
    Call,
    Json,
    MakeFile,
    parsed,
    plan,
    rows_of,
    shipped_models,
    voice,
    write_plan,
)
from falkit.ledger import Ledger
from falkit.ledger_derived import DERIVED_TOPIC, DerivedFile
from falkit.ledger_events import Event, build_event
from falkit.ledger_export import Export
from falkit.plan_cli import PlanCommand

REASON = "one voice call, cut at its pause into two lines"
WHOLE = b"both sentences in one fetch"
FIRST = b"the first sentence"
SECOND = b"the second sentence"
WHOLE_SHA, FIRST_SHA, SECOND_SHA = (
    hashlib.sha256(each).hexdigest() for each in (WHOLE, FIRST, SECOND)
)


PATH = "/srv/out/line3.mp3"


def script() -> Json:
    """Two lines of voice, each tied to its own narration line."""
    return plan(
        voice(id="line_3", links={"narration_id": "line_narrator_3"}),
        voice(id="line_3b", links={"narration_id": "line_narrator_3b"}),
    )


def one_fetch() -> Call:
    return Call(
        "v1",
        VOICE,
        {"text": "Both sentences, said once"},
        legacy=True,
    )


def fetched() -> list[Event]:
    return with_files(rows_of(one_fetch()), [file_record(path=PATH, sha256=WHOLE_SHA)])


def cut(sha256: str, name: str, size: int, step_id: str | None = None) -> Event:
    fields: dict[str, object] = {
        "topic": DERIVED_TOPIC,
        "tool_use_id": "v1",
        "path": f"/srv/out/{name}.mp3",
        "bytes": size,
        "sha256": sha256,
        "from_sha256": WHOLE_SHA,
        "how": "trim",
    }
    if step_id is not None:
        fields["step_id"] = step_id
    return build_event("note", NOON, fields)


def both_cuts() -> list[Event]:
    return [
        cut(FIRST_SHA, "line3", len(FIRST), "line_3"),
        cut(SECOND_SHA, "line3b", len(SECOND), "line_3b"),
    ]


class TestADerivedFileNamesItsRequest:
    def test_the_step_is_kept_with_the_file_and_exported_as_derived_from(self) -> None:
        state = state_of(*fetched(), cut(FIRST_SHA, "line3", len(FIRST), "line_3"))

        [made] = state.entries["v1"].derived

        assert made["derived_from"] == {"sha256": WHOLE_SHA, "how": "trim", "step_id": "line_3"}

    def test_a_file_that_names_no_request_has_none_in_its_record(self) -> None:
        state = state_of(*fetched(), cut(FIRST_SHA, "line3", len(FIRST)))

        [made] = state.entries["v1"].derived

        assert made["derived_from"] == {"sha256": WHOLE_SHA, "how": "trim"}

    def test_a_blank_step_is_no_name(self) -> None:
        with pytest.raises(ValueError, match="step_id"):
            DerivedFile("v1", "/srv/x.mp3", 1, FIRST_SHA, WHOLE_SHA, "trim", step_id=" ")


class Rig:
    """The ledger of one fetch cut in two, and the plan file the adoptions are made against."""

    def __init__(self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> None:
        self.ledger = ledger
        self.command: PlanCommand = plan_command(shipped_models, lambda: ledger)
        self.file = write_plan(make_file, script(), "plan.json")
        put_rows(*fetched())
        self._put_rows = put_rows

    def cuts(self, *rows: Event) -> None:
        self._put_rows(*rows)

    def adopt(self, step: str) -> str:
        done = run(
            self.command,
            "adopt",
            str(self.file),
            "--reason",
            REASON,
            "--call",
            "v1",
            "--step",
            step,
        )
        return done.out

    def export(self) -> Export:
        return export_of(parsed(script()), *ledger_rows(self.ledger.path))


@pytest.fixture
def rig(make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> Rig:
    return Rig(make_file, ledger, put_rows)


def hashes(entry: dict[str, object]) -> list[object]:
    files = entry["files"]
    assert isinstance(files, list)
    return [each["sha256"] for each in files]


class TestTheExportGivesEachRequestItsFile:
    @pytest.fixture
    def shared(self, rig: Rig) -> Export:
        rig.cuts(*both_cuts())
        rig.adopt("line_3")
        rig.adopt("line_3b")
        return rig.export()

    def test_the_call_has_one_entry_for_each_request_it_stands_for(self, shared: Export) -> None:
        entries = entries_in(shared)

        assert [(each["tool_use_id"], each["step_id"]) for each in entries] == [
            ("v1", "line_3"),
            ("v1", "line_3b"),
        ]
        assert [each["links"] for each in entries] == [
            {"narration_id": "line_narrator_3"},
            {"narration_id": "line_narrator_3b"},
        ]

    def test_each_entry_holds_the_take_and_only_the_cut_of_its_own_request(
        self, shared: Export
    ) -> None:
        first, second = entries_in(shared)

        assert hashes(first) == [WHOLE_SHA, FIRST_SHA]
        assert hashes(second) == [WHOLE_SHA, SECOND_SHA]

    def test_the_document_still_fits_the_contract(self, shared: Export) -> None:
        assert contract_errors(shared) == []
        assert (shared.matched, shared.ad_hoc) == (2, 0)

    def test_a_cut_for_a_request_the_call_does_not_stand_for_is_left_out(self, rig: Rig) -> None:
        rig.cuts(*both_cuts())
        rig.adopt("line_3")

        export = rig.export()

        [only] = entries_in(export)
        assert hashes(only) == [WHOLE_SHA, FIRST_SHA]
        assert export.files_left_out == 1


class TestAdoptingOneCallForSeveralRequests:
    def test_a_second_request_takes_the_call_when_it_has_a_file_of_its_own(self, rig: Rig) -> None:
        rig.cuts(*both_cuts())

        assert "line_3  adopted" in rig.adopt("line_3")
        assert "line_3b  adopted" in rig.adopt("line_3b")

    def test_a_second_request_with_no_file_of_its_own_is_refused_and_told_what_to_record(
        self, rig: Rig
    ) -> None:
        rig.cuts(cut(FIRST_SHA, "line3", len(FIRST), "line_3"))
        rig.adopt("line_3")

        second = rig.adopt("line_3b")

        assert "line_3b  refused" in second
        assert "stands for another request" in second
        assert "ledger derive v1 FILE --from SOURCE --how HOW --step line_3b" in second
