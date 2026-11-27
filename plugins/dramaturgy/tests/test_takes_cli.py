"""The `takes` command: kept takes held against the plan and windows fitted to them, as text or as
JSON, from a package file and a ledger export file."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

import pytest
from document_edits import Json, edited
from dramakit.app import main
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.contract_schema import BUNDLED_DIR
from dramakit.strict_json import read_json_file
from fixtures_package import SuiteExample, WritePackage
from jsonschema import Draft202012Validator

RunTakes = Callable[..., tuple[int, str, str]]

S04_START = (
    "The fisherman: seated in the stern, at screen center, facing right, an oar in the right "
    "hand. Small blue boat: afloat, the coiled rope in the bow, half a body length from the pier."
)
HARBOUR_OBSERVED = f"""\
s03: the take of s03 at 3.96 s
  The fisherman: screen: planned left; observed center
  The fisherman: right hand: planned nothing named; observed an oar
  propose start_state for s04: {S04_START}
not observed: s01: the kept take of s01 has no observation at 4 s
not observed: s04: the kept take of s04 has no observation at 4 s
1 take differs from the plan; 2 windows not observed. Nothing in the package changes until the \
person accepts a proposal.
"""
HARBOUR_FIT = """\
s01: unset, 0 to 4 s of the take of s01: nobody set the usable stretches of generated/s01.mp4
s02: fits, 0 to 4 s of the take of s02: it lies inside a usable stretch
s03: no_room, 0 to 4 s of the take of s03: no usable stretch of the 4 s asked of s03 that no \
other window shows holds its 4 s; a longer take would be a new request
s04: unset, 0 to 4 s of the take of s04: nobody set the usable stretches of generated/s04.mp4
0 windows to move, 0 inserts to lock, 0 events to move. Nothing in the package changes until \
the person accepts a proposal.
"""
S03_SEEN = "entries[7].files[0].observed[0]"
# s03 asks for 6 s, and its user marked 1 to 6 s as usable, so its 4 s window moves to 1 s.
ROOM_IN_S03 = {"shots[2].take_s": 6}
USABLE_S03 = {"entries[7].files[0].usable": [{"from_s": 1, "to_s": 6, "source": "user"}]}
SYNC_S03 = {"shots[2].audio_content": "sync_sfx", "shots[2].event_s": 1.02}


def with_insert(shots: list[Json]) -> list[Json]:
    """Adds the insert i01 of 1 s over s03 at 0.5 s, made like s04."""
    made = {**shots[3], "id": "i01", "order": 5, "planned_s": 1, "insert_over": "s03"}
    return [*shots, {**made, "at_s": 0.5}]


@pytest.fixture
def files(write_package: WritePackage, suite_example: SuiteExample, tmp_path: Path) -> Files:
    return Files(write_package, suite_example, tmp_path)


class Files:
    """The harbour package and its ledger export written to files, each edited by paths."""

    def __init__(
        self, write_package: WritePackage, suite_example: SuiteExample, folder: Path
    ) -> None:
        self._write_package = write_package
        self._suite_example = suite_example
        self._folder = folder

    def __call__(
        self,
        package: Mapping[str, object] | None = None,
        export: Mapping[str, object] | None = None,
    ) -> tuple[str, str]:
        document = edited(self._suite_example("generation-ledger", "harbour-morning"), export or {})
        ledger = self._folder / "ledger-export.json"
        ledger.write_text(json.dumps(document), encoding="utf-8")
        return str(self._write_package(package)), str(ledger)


@pytest.fixture
def run_takes() -> RunTakes:
    """Runs `dramakit takes` with the arguments; gives the status, the answer and the refusal."""

    def run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["takes", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture(scope="module")
def observed_row() -> Draft202012Validator:
    """The review page's schema of one observed row, which `observe --json` writes."""
    path = BUNDLED_DIR / "review-page.schema.json"
    schema = cast(Json, read_json_file(path, "the review-page schema"))
    return Draft202012Validator({"$ref": "#/$defs/observedRow", "$defs": schema["$defs"]})


def answer(run_takes: RunTakes, *argv: str) -> Json:
    status, out, err = run_takes(*argv, "--json")
    assert (status, err) == (EXIT_OK, "")
    return cast(Json, json.loads(out))


class TestObserve:
    def test_the_text_lists_each_difference_and_the_proposal(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files()
        assert run_takes("observe", package, "--ledger", ledger) == (EXIT_OK, HARBOUR_OBSERVED, "")

    def test_takes_as_planned_leave_only_the_summary(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files(export={S03_SEEN: lambda seen: {**seen, "subjects": []}})
        _, out, _ = run_takes("observe", package, "--ledger", ledger)
        assert (
            out.splitlines()[0]
            == "not observed: s01: the kept take of s01 has no observation at 4 s"
        )
        assert out.splitlines()[-1].startswith("0 takes differ from the plan; 2 windows")

    def test_the_json_rows_fit_the_review_page(
        self, files: Files, run_takes: RunTakes, observed_row: Draft202012Validator
    ) -> None:
        package, ledger = files()
        rows = answer(run_takes, "observe", package, "--ledger", ledger)["observed"]
        assert [list(observed_row.iter_errors(each)) for each in rows] == [[]]

    def test_the_json_names_its_inputs_and_what_was_not_seen(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files()
        found = answer(run_takes, "observe", package, "--ledger", ledger)
        assert (found["package_id"], found["ledger_id"], found["unobserved"][1]) == (
            "harbour-morning",
            "harbour-morning-ledger-3",
            {"shot": "s04", "reason": "the kept take of s04 has no observation at 4 s"},
        )

    def test_every_proposal_starts_open(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files()
        row = answer(run_takes, "observe", package, "--ledger", ledger)["observed"][0]
        assert row["proposal"] == {
            "kind": "start_state",
            "text": S04_START,
            "target": "s04",
            "status": "open",
        }


class TestFit:
    def test_the_text_lists_each_window(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files()
        assert run_takes("fit", package, "--ledger", ledger) == (EXIT_OK, HARBOUR_FIT, "")

    def test_a_move_names_where_the_window_goes(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files(ROOM_IN_S03, USABLE_S03)
        windows = answer(run_takes, "fit", package, "--ledger", ledger)["windows"]
        assert windows[2] == {
            "shot": "s03",
            "take_of": "s03",
            "kind": "move",
            "in_s": 0.0,
            "out_s": 4.0,
            "reason": "moved inside a usable stretch, 1 to 5 s",
            "moved_to": {"in_s": 1.0, "out_s": 5.0},
        }

    def test_a_window_that_stays_has_nowhere_to_go(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files()
        windows = answer(run_takes, "fit", package, "--ledger", ledger)["windows"]
        assert [("moved_to" in each) for each in windows] == [False] * 4

    def test_an_insert_locks_to_the_onset_under_it(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files({"shots": with_insert})
        found = answer(run_takes, "fit", package, "--ledger", ledger)
        assert found["locks"] == [
            {"insert": "i01", "anchor": "s03", "at_s": 0.5, "onset_s": 1.42, "locked_at_s": 1.42}
        ]

    def test_the_text_of_a_lock(self, files: Files, run_takes: RunTakes) -> None:
        package, ledger = files({"shots": with_insert})
        _, out, _ = run_takes("fit", package, "--ledger", ledger)
        assert "i01: at_s 0.5 to 1.42, the impact onset at 1.42 s of the take under s03\n" in out

    def test_an_event_off_its_onset_is_a_proposal_in_the_text(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files(SYNC_S03)
        _, out, _ = run_takes("fit", package, "--ledger", ledger)
        assert out.splitlines()[-2:] == [
            "s03: event_s 1.02 to 1.42: the impact onset at 1.42 s of generated/s03.mp4 is 0.4 s "
            "late",
            "0 windows to move, 0 inserts to lock, 1 event to move. Nothing in the package changes "
            "until the person accepts a proposal.",
        ]

    def test_the_json_gives_each_event_and_the_onset_it_was_held_against(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files(SYNC_S03, {"entries[7].files[0].impacts": []})
        found = answer(run_takes, "fit", package, "--ledger", ledger)
        assert found["events"] == [
            {
                "shot": "s03",
                "take_of": "s03",
                "event_s": 1.02,
                "kind": "no_onset",
                "reason": "the scan found no impact onset in 0 to 4 s of generated/s03.mp4, the "
                "part of it the shot shows",
            }
        ]


class TestRefusals:
    @pytest.mark.parametrize("action", ["observe", "fit"])
    def test_a_missing_export_is_refused(
        self, files: Files, run_takes: RunTakes, tmp_path: Path, action: str
    ) -> None:
        package, _ = files()
        status, out, err = run_takes(action, package, "--ledger", str(tmp_path / "none.json"))
        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: the ledger export not found: ")

    def test_an_export_that_breaks_its_contract_is_refused(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files(export={"ledger_id": 3})
        status, _, err = run_takes("observe", package, "--ledger", ledger)
        assert status == EXIT_USAGE
        assert "breaks the generation-ledger contract: ledger_id" in err

    def test_a_package_that_lacks_its_shots_is_refused(
        self, files: Files, run_takes: RunTakes
    ) -> None:
        package, ledger = files({"shots": lambda shots: None})
        status, _, err = run_takes("fit", package, "--ledger", ledger)
        assert (status, err.startswith("dramakit: ")) == (EXIT_USAGE, True)

    def test_the_export_must_be_named(self, files: Files, run_takes: RunTakes) -> None:
        package, _ = files()
        with pytest.raises(SystemExit) as stop:
            run_takes("observe", package)
        assert stop.value.code == EXIT_USAGE
