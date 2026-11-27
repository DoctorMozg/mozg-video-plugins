"""The export of a cover: its file says so, carries the title and the subject box, and the
cover a cut is to use is the one file kept for its request."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_contract_docs import schema_errors
from fal_ledger_cli_docs import objects_at
from fal_ledger_docs import NOON, reserved, state_of
from fal_ledger_export_docs import (
    HASH,
    START,
    contract_errors,
    entries_in,
    export_of,
    fetched,
    file_record,
    reviewed,
)
from fal_plan_docs import plan_of, plate, shipped_schemas
from falkit.estimate_render import JsonObject
from falkit.ledger_events import Event
from falkit.ledger_export import Export, export_document, keep_covers
from falkit.ledger_export_cover import recorded_box
from falkit.ledger_export_observed import TakeFactsBuilder
from falkit.plan_model import Plan
from falkit.plan_status import status_as_sent
from falkit.request_hash import input_sha256

OTHER = "d" * 64
BOX = {"x": 96, "y": 410, "w": 576, "h": 640}
EDIT = "google/nano-banana-2.1/edit"
INPUT = {"prompt": "cover", "image_urls": ["a"], "aspect_ratio": "9:16", "num_images": 1}


def cover_plan(**cover: object) -> Plan:
    return plan_of(
        plate(
            id="cover-1",
            endpoint=EDIT,
            input=INPUT,
            shows={"people": [], "cover": dict(cover)},
        ),
        plate(id="scene", input={"prompt": "a pier"}),
    )


def export_with(plan: Plan, *rows: Event) -> Export:
    return export_of(plan, *rows)


def call(files: list[dict[str, object]], *more: Event, tool: str = "c1") -> list[Event]:
    return [
        reserved(tool, START, endpoint=EDIT, input_sha256=input_sha256(INPUT)),
        fetched(*files),
        *more,
    ]


def files_of(export: Export) -> list[dict[str, object]]:
    return [f for entry in entries_in(export) for f in objects_at(entry, "files")]


class TestTheCoverFile:
    def test_a_file_of_a_cover_request_says_so_with_its_title(self) -> None:
        export = export_with(cover_plan(title="Night Market"), *call([file_record()]))

        [file] = files_of(export)

        assert file["cover"] == {"title": "Night Market"}

    def test_a_cover_with_no_title_carries_an_empty_marker(self) -> None:
        export = export_with(cover_plan(), *call([file_record()]))

        [file] = files_of(export)

        assert file["cover"] == {}

    def test_the_export_fits_the_contract(self) -> None:
        export = export_with(
            cover_plan(title="Night Market"), *call([file_record()], reviewed(HASH))
        )

        assert contract_errors(export) == []

    def test_a_file_of_another_request_is_no_cover(self) -> None:
        plain = plan_of(plate(id="scene", endpoint=EDIT, input=INPUT))

        [file] = files_of(export_with(plain, *call([file_record()])))

        assert "cover" not in file


class TestTheKeptCover:
    def test_the_file_that_passed_is_kept(self) -> None:
        export = export_with(
            cover_plan(),
            *call([file_record(), file_record(sha256=OTHER, name="b.png")], reviewed(HASH)),
        )

        kept = [f["sha256"] for f in files_of(export) if f.get("kept")]

        assert kept == [HASH]

    def test_a_file_sent_back_is_not_kept(self) -> None:
        export = export_with(
            cover_plan(), *call([file_record()], reviewed(HASH, "redo", reason="a sixth finger"))
        )

        assert [f for f in files_of(export) if f.get("kept")] == []

    def test_with_none_judged_the_newest_is_kept(self) -> None:
        export = export_with(
            cover_plan(),
            *call([file_record(), file_record(sha256=OTHER, name="b.png")]),
        )

        assert [f["sha256"] for f in files_of(export) if f.get("kept")] == [OTHER]

    def test_each_cover_request_keeps_one_file(self) -> None:
        entries: list[JsonObject] = [
            {
                "plan_id": "p",
                "step_id": step,
                "state": "verified",
                "files": [{"sha256": step, "cover": {}}],
            }
            for step in ("cover-1", "cover-2")
        ]

        assert keep_covers(entries) == 2

    def test_a_call_whose_files_never_arrived_keeps_nothing(self) -> None:
        entries: list[JsonObject] = [
            {"plan_id": "p", "step_id": "cover-1", "state": "pending", "files": [{"cover": {}}]}
        ]

        assert keep_covers(entries) == 0

    def test_a_picture_that_is_no_cover_is_never_kept_by_this(self) -> None:
        entries: list[JsonObject] = [
            {"plan_id": "p", "step_id": "scene", "state": "verified", "files": [{"sha256": "x"}]}
        ]

        assert keep_covers(entries) == 0
        assert "kept" not in entries[0]["files"][0]  # type: ignore[index]


class TestTheBoxFromTheRecord:
    @pytest.fixture
    def picture(self, tmp_path: Path) -> Path:
        path = tmp_path / "cover.png"
        path.write_bytes(b"png")
        return path

    def lay(self, picture: Path, **record: object) -> None:
        beside = picture.with_name(picture.name + ".judge.json")
        beside.write_text(json.dumps({"sha256": HASH, "schema_version": 1, **record}))

    def test_the_box_of_a_record_for_these_bytes_is_exported(self, picture: Path) -> None:
        self.lay(picture, subject_box=BOX)

        found = TakeFactsBuilder(()).facts(picture.name, HASH, str(picture.parent), [])

        assert found["subject_box"] == BOX

    def test_a_record_with_no_box_adds_none(self, picture: Path) -> None:
        self.lay(picture)

        assert "subject_box" not in TakeFactsBuilder(()).facts(
            picture.name, HASH, str(picture.parent), []
        )

    @pytest.mark.parametrize(
        "box", [{"x": 1.5, "y": 0, "w": 1, "h": 1}, {"x": 1, "y": 2, "w": 3}, "box", None]
    )
    def test_a_box_that_is_not_four_whole_numbers_is_left_out(self, box: object) -> None:
        assert recorded_box({"subject_box": box}) is None

    def test_the_schema_refuses_a_box_with_a_missing_side(self) -> None:
        document = {"cover": {"subject_box": {"x": 1, "y": 2, "w": 3}}}

        assert schema_errors("generation-ledger", document)


class TestACoverTheJudgeFailed:
    """A failed cover is never delivered silently, but the box the judge placed is not lost."""

    @pytest.fixture
    def picture(self, tmp_path: Path) -> Path:
        path = tmp_path / "cover.png"
        path.write_bytes(b"png")
        path.with_name(path.name + ".judge.json").write_text(
            json.dumps({"sha256": HASH, "schema_version": 1, "subject_box": BOX})
        )
        return path

    def exported(self, picture: Path, plan: Plan, *, sha256: str) -> list[dict[str, object]]:
        record = file_record(path=picture.name, cwd=str(picture.parent))
        rows = [
            reserved("c1", START, endpoint=EDIT, input_sha256=sha256, cwd=str(picture.parent)),
            fetched(record),
            reviewed(HASH, "redo", reason="shoes fall under the band"),
        ]
        state = state_of(*rows)
        status = status_as_sent(plan, state, shipped_schemas())
        export = export_document(
            [status], state, NOON, facts=TakeFactsBuilder(()), named=frozenset(state.entries)
        )
        return files_of(export)

    def test_the_failed_cover_of_a_request_keeps_its_box_and_is_not_kept(
        self, picture: Path
    ) -> None:
        [file] = self.exported(picture, cover_plan(), sha256=input_sha256(INPUT))

        assert file["cover"] == {"subject_box": BOX}
        assert "kept" not in file

    def test_a_cover_made_with_another_input_than_the_plan_keeps_its_box_too(
        self, picture: Path
    ) -> None:
        [file] = self.exported(picture, cover_plan(), sha256=OTHER)

        assert file["cover"] == {"subject_box": BOX}
        assert "kept" not in file


class TestTheJudgeDecisionOfACover:
    """The judge's decision and the codes of its findings travel with the cover, kept or not."""

    def exported(
        self, tmp_path: Path, plan: Plan, record: dict[str, object] | None, verdict: str = "redo"
    ) -> list[dict[str, object]]:
        picture = tmp_path / "cover.png"
        picture.write_bytes(b"png")
        if record is not None:
            picture.with_name(picture.name + ".judge.json").write_text(
                json.dumps({"sha256": HASH, "schema_version": 1, **record})
            )
        sha = input_sha256(INPUT)
        rows = [
            reserved("c1", START, endpoint=EDIT, input_sha256=sha, cwd=str(tmp_path)),
            fetched(file_record(path=picture.name, cwd=str(tmp_path))),
            reviewed(HASH, verdict, reason="shoes fall under the band"),
        ]
        state = state_of(*rows)
        status = status_as_sent(plan, state, shipped_schemas())
        export = export_document(
            [status], state, NOON, facts=TakeFactsBuilder(()), named=frozenset(state.entries)
        )
        return files_of(export)

    def test_a_failed_cover_carries_the_decision_and_the_codes_of_its_findings(
        self, tmp_path: Path
    ) -> None:
        record: dict[str, object] = {
            "decision": "redraw",
            "tags": ["hands", "scale"],
            "subject_box": BOX,
        }

        [file] = self.exported(tmp_path, cover_plan(), record)

        assert file["cover"] == {
            "subject_box": BOX,
            "decision": {"name": "redraw", "codes": ["hands", "scale"]},
        }
        assert "kept" not in file

    def test_a_kept_cover_that_passed_carries_the_decision_with_no_codes(
        self, tmp_path: Path
    ) -> None:
        [file] = self.exported(tmp_path, cover_plan(), {"decision": "pass", "tags": []}, "pass")

        assert file["cover"] == {"decision": {"name": "pass"}}
        assert file["kept"] is True

    def test_a_cover_with_no_judge_record_has_no_decision(self, tmp_path: Path) -> None:
        [file] = self.exported(tmp_path, cover_plan(), None)

        assert file["cover"] == {}

    def test_a_record_that_names_no_decision_adds_none(self, tmp_path: Path) -> None:
        [file] = self.exported(tmp_path, cover_plan(), {"tags": ["hands"]})

        assert file["cover"] == {}

    def test_a_picture_that_is_no_cover_gets_no_decision(self, tmp_path: Path) -> None:
        plan = plan_of(plate(id="scene", input=INPUT))

        [file] = self.exported(tmp_path, plan, {"decision": "fix", "tags": ["hands"]})

        assert "cover" not in file

    @pytest.fixture
    def decided(self, tmp_path: Path) -> Export:
        picture = tmp_path / "cover.png"
        picture.write_bytes(b"png")
        picture.with_name(picture.name + ".judge.json").write_text(
            json.dumps({"sha256": HASH, "schema_version": 1, "decision": "fix", "tags": ["a"]})
        )
        sha = input_sha256(INPUT)
        rows = [
            reserved("c1", START, endpoint=EDIT, input_sha256=sha, cwd=str(tmp_path)),
            fetched(file_record(path=picture.name, cwd=str(tmp_path))),
        ]
        state = state_of(*rows)
        status = status_as_sent(cover_plan(), state, shipped_schemas())
        return export_document(
            [status], state, NOON, facts=TakeFactsBuilder(()), named=frozenset(state.entries)
        )

    def test_the_export_fits_the_contract_with_a_decision(self, decided: Export) -> None:
        assert files_of(decided)[0]["cover"] == {"decision": {"name": "fix", "codes": ["a"]}}
        assert contract_errors(decided) == []

    @pytest.mark.parametrize(
        "decision", [{"codes": ["a"]}, {"name": "fix", "codes": [""]}, {"name": "fix", "extra": 1}]
    )
    def test_the_schema_refuses_a_decision_that_is_not_a_name_and_codes(
        self, decided: Export, decision: dict[str, object]
    ) -> None:
        files_of(decided)[0]["cover"]["decision"] = decision  # type: ignore[index]

        assert any("decision" in error for error in contract_errors(decided))
