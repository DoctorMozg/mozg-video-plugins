"""The `qc` the ledger export writes for a file: the findings on its bytes, and records left out."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_contract_docs import contract_schema
from fal_plan_docs import MakeFile
from fal_qc_docs import Fault, lay, record_of, verdict
from fal_review_docs import OTHER_PICTURE, PICTURE, digest
from falkit.ledger_export_qc import QcBuilder, located
from jsonschema import Draft202012Validator

SHA = digest(PICTURE)
SUPPORT = Fault("support")
SIGN = Fault("sign", "major", evidence="the sign of the stall reads backwards")
JUDGED = verdict(10.0, "judge", "redo", sha256=SHA)
LEFT_OUT = "plate.png.judge.json is left out: it was made for other bytes than the file holds"


@pytest.fixture
def picture(make_file: MakeFile) -> Path:
    return make_file("generated/plate.png", PICTURE)


class TestTheRecordsOfAFile:
    def test_a_judged_file_gets_its_findings_heaviest_first(self, picture: Path) -> None:
        lay(picture, record_of("flag", SIGN, SUPPORT, sha256=SHA))

        found = QcBuilder([JUDGED]).records(str(picture), SHA)

        assert [(r["code"], r["severity"]) for r in found] == [
            ("support", "blocker"),
            ("sign", "issue"),
        ]

    def test_each_record_is_one_the_ledger_contract_holds(self, picture: Path) -> None:
        lay(picture, record_of("flag", SIGN, SUPPORT, sha256=SHA))
        passed = verdict(20.0, "user", sha256=SHA, codes=["support"])
        schema = contract_schema("generation-ledger")
        check = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/qc_record"})

        found = QcBuilder([JUDGED, passed]).records(str(picture), SHA)

        assert [error.message for r in found for error in check.iter_errors(r)] == []

    def test_a_decision_of_the_user_is_in_the_record(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))

        [record] = QcBuilder([JUDGED, verdict(20.0, "user", sha256=SHA)]).records(str(picture), SHA)

        assert (record["disposition"], record["decided_by"], record["decided_at"]) == (
            "best_possible",
            "user",
            "1970-01-01T00:00:20Z",
        )

    def test_a_file_nobody_judged_gets_none(self, picture: Path) -> None:
        assert QcBuilder([]).records(str(picture), SHA) == []

    def test_decisions_on_other_bytes_count_for_nothing(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        elsewhere = verdict(20.0, "user", sha256=digest(OTHER_PICTURE))

        [record] = QcBuilder([JUDGED, elsewhere]).records(str(picture), SHA)

        assert (record["disposition"], record["decided_by"]) == ("open", "none")


class TestARecordLeftOut:
    def test_a_record_for_other_bytes_is_left_out_and_named(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=digest(OTHER_PICTURE)))
        builder = QcBuilder([JUDGED])

        assert builder.records(str(picture), SHA) == []
        assert builder.left_out == (f"beside {picture}: {LEFT_OUT}",)

    def test_a_file_read_twice_names_its_record_once(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=digest(OTHER_PICTURE)))
        builder = QcBuilder([])

        builder.records(str(picture), SHA)
        builder.records(str(picture), SHA)

        assert len(builder.left_out) == 1

    def test_nothing_is_left_out_where_every_record_fits(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        builder = QcBuilder([JUDGED])

        builder.records(str(picture), SHA)

        assert builder.left_out == ()


class TestWhereTheFileLies:
    def test_a_relative_path_is_read_from_the_folder_of_the_call(self, picture: Path) -> None:
        lay(picture, record_of("flag", SUPPORT, sha256=SHA))
        folder = picture.parent.parent

        found = QcBuilder([JUDGED]).records("generated/plate.png", SHA, str(folder))

        assert [r["code"] for r in found] == ["support"]

    @pytest.mark.parametrize(
        ("path", "cwd", "where"),
        [
            ("/films/a/plate.png", "/elsewhere", "/films/a/plate.png"),
            ("generated/plate.png", "/films/a", "/films/a/generated/plate.png"),
            ("generated/plate.png", None, "generated/plate.png"),
            ("generated/plate.png", "", "generated/plate.png"),
        ],
        ids=["absolute", "relative", "no folder", "an empty folder"],
    )
    def test_located(self, path: str, cwd: str | None, where: str) -> None:
        assert located(path, cwd) == Path(where)


class TestWhatItRefuses:
    @pytest.mark.parametrize("path", ["", None])
    def test_a_file_needs_its_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a non-empty text"):
            QcBuilder([]).records(path, SHA)  # type: ignore[arg-type]

    @pytest.mark.parametrize("sha256", ["", "A" * 64, "a" * 63])
    def test_a_file_needs_the_hash_of_its_bytes(self, picture: Path, sha256: str) -> None:
        with pytest.raises(ValueError, match="sha256 must be 64 lowercase hex digits"):
            QcBuilder([]).records(str(picture), sha256)
