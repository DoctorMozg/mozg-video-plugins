"""The ledger export as dramaturgy reads it: the file kept for each shot, what the take of a window
shows at its out point, and the stretches of it that may be cut."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.contract_schema import pinned_version
from dramakit.package import Package
from dramakit.package_takes import Take
from dramakit.take_record import (
    LedgerExportError,
    Observation,
    Span,
    TakeRecord,
    read_take_record,
)
from fixtures_package import MakePackage, SuiteExample

WriteExport = Callable[..., Path]

# In the harbour-morning export s02 has two takes, of which the second is kept.
S02_FIRST = "entries[4].files[0]"
S02_KEPT = "entries[5].files[0]"
S01_KEPT = "entries[2].files[0]"
# The last frame of a 4 s take at 24 frames a second, as the judge wrote it.
LAST_FRAME = 3.96
FRAME = 4.0 / 96
FIVE_BREAKS = {f"entries[{number}].state": "lost" for number in range(5)}
MIDDLE = {"at_s": 2.5, "subjects": [], "light": "low sun from the right"}
NEAR_END = {"at_s": 3.98, "subjects": []}
REUSE = {"shots[3].take_from": "s02", "shots[3].out_s": 2.5}


@pytest.fixture
def write_export(suite_example: SuiteExample, tmp_path: Path) -> WriteExport:
    """Writes the harbour-morning ledger export, edited by paths as `make_document` takes them."""

    def write(edits: Mapping[str, object] | None = None) -> Path:
        document = edited(suite_example("generation-ledger", "harbour-morning"), edits or {})
        path = tmp_path / "ledger-export.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


@pytest.fixture
def record(write_export: WriteExport) -> TakeRecord:
    return read_take_record(write_export())


def take_of(package: Package, shot_id: str) -> Take:
    shot = package.shot(shot_id)
    assert shot is not None
    return package.takes.of(shot)


def without_probe(file: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in file.items() if key != "probe"}


def refusal(path: Path) -> str:
    with pytest.raises(LedgerExportError) as caught:
        read_take_record(path)
    return str(caught.value)


class TestTheKeptTakeOfAShot:
    def test_each_shot_with_a_kept_file_has_its_take_and_nothing_else_does(
        self, record: TakeRecord
    ) -> None:
        assert sorted(record.takes) == ["s01", "s02", "s03", "s04"]
        assert record.ledger_id == "harbour-morning-ledger-3"

    def test_the_kept_file_is_the_take_and_a_file_not_kept_is_not(self, record: TakeRecord) -> None:
        found = record.kept("s02")

        assert found is not None
        assert (found.path, found.request, found.length_s) == ("generated/s02_a2.mp4", "s02", 4.0)
        assert found.frame_s == pytest.approx(FRAME)

    def test_the_stretches_and_onsets_of_the_take_are_read_in_order(
        self, record: TakeRecord
    ) -> None:
        found = record.kept("s03")

        assert found is not None
        assert (found.usable, found.impacts) == ((Span(1.0, 4.0, "user"),), (1.42,))

    def test_a_list_left_out_is_none_and_an_empty_list_is_kept_empty(
        self, write_export: WriteExport
    ) -> None:
        found = read_take_record(write_export({f"{S01_KEPT}.usable": []})).kept("s01")

        assert found is not None
        assert (found.usable, found.observed, found.impacts) == ((), None, None)

    def test_the_verdict_of_a_review_is_read(self, write_export: WriteExport) -> None:
        review = {"verdict": "redo", "reason": "the rope leaves his hand"}

        found = read_take_record(write_export({f"{S01_KEPT}.review": review})).kept("s01")

        assert found is not None
        assert found.verdict == "redo"

    def test_a_kept_file_of_an_asset_is_no_take_of_a_shot(self, write_export: WriteExport) -> None:
        found = read_take_record(write_export({"entries[0].files[0].kept": True}))

        assert sorted(found.takes) == ["s01", "s02", "s03", "s04"]

    def test_a_second_kept_file_of_a_shot_is_refused(self, write_export: WriteExport) -> None:
        assert refusal(write_export({f"{S02_FIRST}.kept": True})) == (
            "shot s02 has two kept files, generated/s02.mp4 and generated/s02_a2.mp4, and the "
            "contract allows one"
        )

    def test_a_shot_without_a_kept_file_has_no_take(self, write_export: WriteExport) -> None:
        found = read_take_record(write_export({f"{S02_KEPT}.kept": False}))

        assert found.kept("s02") is None

    def test_the_takes_are_logged(
        self, write_export: WriteExport, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.take_record"):
            read_take_record(write_export())

        assert "4 shot(s) with a kept take" in caplog.text


class TestWhatAWindowEndsOn:
    def test_a_shot_that_plays_its_whole_take_ends_on_the_last_frame_described(
        self, record: TakeRecord, make_package: MakePackage
    ) -> None:
        found = record.end_of(take_of(make_package(), "s02"))

        assert found is not None
        assert found.at_s == LAST_FRAME
        assert found.frame["time_of_day"] == "dawn"

    def test_a_take_nobody_described_has_nothing_at_its_end(
        self, record: TakeRecord, make_package: MakePackage
    ) -> None:
        assert record.end_of(take_of(make_package(), "s01")) is None

    def test_a_reuse_reads_the_take_of_its_owner_at_its_own_out_point(
        self, write_export: WriteExport, make_package: MakePackage
    ) -> None:
        export = write_export({f"{S02_KEPT}.observed": lambda old: [MIDDLE, *old]})

        found = read_take_record(export).end_of(take_of(make_package(REUSE), "s04"))

        assert found == Observation(2.5, MIDDLE)

    def test_a_reuse_whose_out_point_nobody_described_has_nothing_there(
        self, record: TakeRecord, make_package: MakePackage
    ) -> None:
        assert record.end_of(take_of(make_package(REUSE), "s04")) is None

    def test_a_shot_without_a_kept_take_has_nothing_at_its_end(
        self, write_export: WriteExport, make_package: MakePackage
    ) -> None:
        found = read_take_record(write_export({f"{S02_KEPT}.kept": False}))

        assert found.end_of(take_of(make_package(), "s02")) is None

    def test_what_is_no_take_is_refused(self, record: TakeRecord) -> None:
        with pytest.raises(ValueError, match=r"^take must be a Take, got "):
            record.end_of("s02")  # type: ignore[arg-type]


class TestAFrameNearAnOutPoint:
    @pytest.mark.parametrize(
        ("at_s", "found"),
        [(LAST_FRAME, True), (4.0, True), (LAST_FRAME - 0.04, True), (3.91, False), (4.01, False)],
        ids=["the frame", "the end", "a frame before", "past a frame", "a frame after"],
    )
    def test_an_observation_within_a_frame_is_the_one(
        self, record: TakeRecord, at_s: float, found: bool
    ) -> None:
        take = record.kept("s02")

        assert take is not None
        assert (take.observed_at(at_s) is not None) is found

    @pytest.mark.parametrize(("at_s", "found"), [(3.92, True), (3.9, False)])
    def test_a_take_without_a_probe_allows_fifty_milliseconds(
        self, write_export: WriteExport, at_s: float, found: bool
    ) -> None:
        take = read_take_record(write_export({S02_KEPT: without_probe})).kept("s02")

        assert take is not None
        assert (take.observed_at(at_s) is not None) is found

    def test_of_two_observations_within_a_frame_the_nearer_is_the_one(
        self, write_export: WriteExport
    ) -> None:
        edit = {f"{S02_KEPT}.observed": lambda old: [*old, NEAR_END]}
        take = read_take_record(write_export(edit)).kept("s02")

        assert take is not None
        assert take.observed_at(4.0) == Observation(3.98, NEAR_END)


class TestTheMetricsOfATake:
    def test_they_are_held_to_the_contract_and_change_nothing_that_is_read(
        self, write_export: WriteExport, record: TakeRecord
    ) -> None:
        unmeasured = read_take_record(write_export({f"{S02_KEPT}.metrics": {}}))

        assert dict(unmeasured.takes) == dict(record.takes)

    def test_a_metric_that_breaks_the_contract_is_refused_with_its_place(
        self, write_export: WriteExport
    ) -> None:
        path = write_export({f"{S02_KEPT}.metrics.faces": [{"person": "The fisherman"}]})

        assert "entries[5].files[0].metrics.faces[0].readable member is required" in refusal(path)

    def test_a_speaker_measure_changes_nothing_that_is_read(
        self, write_export: WriteExport, record: TakeRecord
    ) -> None:
        heard = {"person": "The fisherman", "readable": True, "similarity": 0.81, "speech_s": 3.4}
        measured = write_export(
            {f"{S02_KEPT}.metrics.speaker": [{**heard, "reference": "ab" * 32}]}
        )

        assert dict(read_take_record(measured).takes) == dict(record.takes)

    def test_a_speaker_heard_without_the_voice_line_it_was_compared_with_is_refused(
        self, write_export: WriteExport
    ) -> None:
        heard = {"person": "The fisherman", "readable": True, "similarity": 0.81, "speech_s": 3.4}
        path = write_export({f"{S02_KEPT}.metrics.speaker": [heard]})

        said = refusal(path)

        assert "entries[5].files[0].metrics.speaker[0].reference member is required" in said


class TestAnExportThatCannotBeUsed:
    @pytest.mark.parametrize("found", ["0.3.0", "0.4.0", "0.5.0"])
    def test_one_of_the_series_before_is_refused_with_both_versions_named(
        self, write_export: WriteExport, found: str
    ) -> None:
        said = refusal(write_export({"contract_version": found}))

        wanted = pinned_version("generation-ledger")
        assert f"'{found}' is not the one value allowed, '{wanted}'" in said

    def test_one_that_breaks_the_contract_is_refused_with_its_first_breaks(
        self, write_export: WriteExport
    ) -> None:
        path = write_export({"ledger_id": None, "contract_version": "0.2.0"})

        said = refusal(path)

        assert said.startswith(f"the ledger export {path} breaks the generation-ledger contract: ")
        assert "contract_version" in said
        assert "ledger_id" in said

    def test_more_than_three_breaks_are_counted(self, write_export: WriteExport) -> None:
        assert refusal(write_export(FIVE_BREAKS)).endswith("; and 2 more")

    @pytest.mark.parametrize(
        ("text", "said"), [("{", "is not valid JSON"), ("[]", "breaks the generation-ledger")]
    )
    def test_a_file_that_is_no_export_is_refused(
        self, tmp_path: Path, text: str, said: str
    ) -> None:
        path = tmp_path / "export.json"
        path.write_text(text, encoding="utf-8")

        assert said in refusal(path)

    def test_a_missing_file_is_refused(self, tmp_path: Path) -> None:
        assert "export.json" in refusal(tmp_path / "export.json")

    def test_what_is_no_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path, got "):
            read_take_record("ledger-export.json")  # type: ignore[arg-type]
