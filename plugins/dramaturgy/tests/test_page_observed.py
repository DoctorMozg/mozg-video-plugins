"""The observed rows of the drama section: the file `dramakit takes observe --json` writes, held to
the package of the page, and `dramakit review page --observed` putting them on the page."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from document_edits import Json
from dramakit.app import main
from dramakit.page_observed import ObservedFileError, observed_rows
from fixtures_package import MakePackage, SuiteExample
from jsonschema import Draft202012Validator
from page_docs import ReadSection, RunPage, WriteFilm
from page_docs import film as film  # the fixture
from page_docs import page_validator as page_validator  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture

PutObserved = Callable[..., Path]


def a_row(shot: str, target: str | None = "s04", kind: str = "carried_sentence") -> Json:
    proposal: Json = {"kind": kind, "text": "The fisherman holds an oar.", "status": "open"}
    if target is not None:
        proposal["target"] = target
    return {
        "shot": shot,
        "at_s": 3.96,
        "differences": [
            {"about": "fisherman: right hand", "planned": "nothing", "observed": "oar"}
        ],
        "proposal": proposal,
    }


@pytest.fixture
def put_observed(tmp_path: Path) -> PutObserved:
    """Writes a file shaped like the output of `takes observe --json` with the rows given."""

    def put(*rows: Json, package_id: str = "harbour-morning", **more: Any) -> Path:  # noqa: ANN401
        path = tmp_path / "observed.json"
        document = {"package_id": package_id, "ledger_id": "x", "observed": list(rows), **more}
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return put


class TestTheRowsOfAFile:
    def test_the_rows_follow_the_order_of_the_film(
        self, put_observed: PutObserved, make_package: MakePackage
    ) -> None:
        path = put_observed(a_row("s03"), a_row("s02", "s03"))
        assert [row["shot"] for row in observed_rows(path, make_package())] == ["s02", "s03"]

    def test_a_row_without_a_target_is_taken(
        self, put_observed: PutObserved, make_package: MakePackage
    ) -> None:
        path = put_observed(a_row("s04", None, "retake"))
        assert observed_rows(path, make_package()) == [a_row("s04", None, "retake")]

    def test_a_file_of_another_package_is_refused(
        self, put_observed: PutObserved, make_package: MakePackage
    ) -> None:
        path = put_observed(a_row("s03"), package_id="kitchen-recap")
        with pytest.raises(ObservedFileError, match="takes of 'kitchen-recap', not those of"):
            observed_rows(path, make_package())

    @pytest.mark.parametrize(
        ("row", "where"),
        [
            (a_row("s09"), r"observed\[0\]\.shot names 's09'"),
            (a_row("s03", "s09"), r"observed\[0\]\.proposal\.target names 's09'"),
            ({**a_row("s03"), "shot": 3}, r"observed\[0\]\.shot names 3"),
        ],
    )
    def test_a_row_that_names_no_shot_is_refused(
        self, put_observed: PutObserved, make_package: MakePackage, row: Json, where: str
    ) -> None:
        with pytest.raises(ObservedFileError, match=f"{where}, which is no shot of the package"):
            observed_rows(put_observed(row), make_package())

    def test_a_row_that_is_no_object_is_refused(
        self, put_observed: PutObserved, make_package: MakePackage
    ) -> None:
        with pytest.raises(ObservedFileError, match=r"observed\[0\] is not an object"):
            observed_rows(put_observed("s03"), make_package())

    def test_a_file_without_rows_is_refused(
        self, put_observed: PutObserved, make_package: MakePackage
    ) -> None:
        path = put_observed(observed=None)
        with pytest.raises(ObservedFileError, match="has no observed list; write it with"):
            observed_rows(path, make_package())

    def test_a_file_that_is_no_json_is_refused(
        self, tmp_path: Path, make_package: MakePackage
    ) -> None:
        path = tmp_path / "observed.json"
        path.write_text("{", encoding="utf-8")
        with pytest.raises(ObservedFileError, match="the observed takes"):
            observed_rows(path, make_package())

    def test_the_inputs_are_checked(self, make_package: MakePackage, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            observed_rows("observed.json", make_package())  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="package must be a Package"):
            observed_rows(tmp_path, object())  # type: ignore[arg-type]


class TestTheRowsOnThePage:
    def test_the_rows_of_a_run_of_observe_go_on_the_page(
        self,
        run_page: RunPage,
        write_film: WriteFilm,
        read_section: ReadSection,
        suite_example: SuiteExample,
        page_validator: Draft202012Validator,
        tmp_path: Path,
    ) -> None:
        package = write_film()
        ledger = tmp_path / "ledger-export.json"
        ledger.write_text(json.dumps(suite_example("generation-ledger", "harbour-morning")))
        out = io.StringIO()
        main(["takes", "observe", str(package), "--ledger", str(ledger), "--json"], out)
        observed = tmp_path / "observed.json"
        observed.write_text(out.getvalue(), encoding="utf-8")

        status, _, err = run_page("--observed", observed, package=package)

        section = read_section()
        assert (status, err) == (0, "")
        assert section["observed"] == json.loads(out.getvalue())["observed"]
        assert list(page_validator.iter_errors(section)) == []

    def test_a_page_without_observed_takes_has_no_field(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()
        assert "observed" not in read_section()

    def test_takes_that_all_match_the_plan_leave_an_empty_list(
        self, run_page: RunPage, read_section: ReadSection, put_observed: PutObserved
    ) -> None:
        run_page("--observed", put_observed())
        assert read_section()["observed"] == []

    def test_a_row_the_contract_refuses_fails_the_page(
        self, run_page: RunPage, put_observed: PutObserved, film: Path
    ) -> None:
        status, _, err = run_page("--observed", put_observed(a_row("s03", kind="redo")))

        assert status == 1
        assert "the drama section breaks its contract at observed[0].proposal.kind" in err
        assert not (film / "review" / "data" / "drama.js").exists()

    def test_a_refused_file_writes_nothing(
        self, run_page: RunPage, put_observed: PutObserved, film: Path
    ) -> None:
        observed = put_observed(a_row("s09"))
        status, _, err = run_page("--approved", "G4", "--observed", observed)

        assert status == 2
        assert "which is no shot of the package" in err
        assert not (film / "review").exists()
