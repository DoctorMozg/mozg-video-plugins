"""The review page: the helper each plugin writes its section with, the page the sync builds, and
the rules of the review-page contract that tie fields to sections."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from dramakit.review_page_io import (
    BUNDLED_PAGE,
    QC_DECIDERS,
    QC_DISPOSITIONS,
    QC_SEVERITIES,
    QC_SOURCES,
    ROOT_MARK,
    Gate,
    QcAttempt,
    QcRow,
    RefreshRecord,
    ReviewFolder,
    ReviewPageError,
    active_films,
    open_page,
    with_qc,
)
from jsonschema import Draft202012Validator
from sync_contracts import ContractSync

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE_DIR = REPO_ROOT / "contracts" / "review-page"
SHELL = b"<html>the bundled page</html>\n"
DATA_HEAD = "window.REVIEW_DATA = window.REVIEW_DATA || {};"

Doc = dict[str, Any]


def example(section: str) -> Doc:
    document: Doc = json.loads((PAGE_DIR / "examples" / f"{section}.json").read_text("utf-8"))
    return document


def read_back(script: str) -> tuple[str, Doc]:
    """The section name and the document a data file assigns, read the way a browser would."""
    head, _, rest = script.partition("\n")
    assert head == DATA_HEAD
    match = re.fullmatch(r"window\.REVIEW_DATA\.(\w+) = (.*);\n", rest, re.DOTALL)
    assert match is not None
    document: Doc = json.loads(match.group(2))
    return match.group(1), document


@pytest.fixture
def shell(tmp_path: Path) -> Path:
    page = tmp_path / "plugin" / "data" / "review-page" / "index.html"
    page.parent.mkdir(parents=True)
    page.write_bytes(SHELL)
    return page


@pytest.fixture
def folder(tmp_path: Path) -> ReviewFolder:
    return ReviewFolder.of_film(tmp_path / "HarbourMorning")


class TestWritingASection:
    def test_the_section_is_a_script_that_hands_the_page_the_document(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)

        written = folder.data_file("drama").read_text(encoding="utf-8")
        assert read_back(written) == ("drama", example("drama"))

    def test_the_page_is_placed_beside_the_data_and_returned(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        page = folder.write("fal", example("fal"), shell)

        assert page == folder.root / "index.html"
        assert page.read_bytes() == SHELL

    def test_a_second_section_leaves_the_first_as_it_was(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)
        before = folder.data_file("drama").read_bytes()

        folder.write("resolve", example("resolve"), shell)

        assert folder.data_file("drama").read_bytes() == before
        assert sorted(path.name for path in (folder.root / "data").iterdir()) == [
            "drama.js",
            "resolve.js",
        ]

    def test_a_page_that_differs_from_the_bundled_one_is_replaced(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)
        folder.page.write_bytes(b"an older page")

        folder.write("drama", example("drama"), shell)

        assert folder.page.read_bytes() == SHELL

    def test_a_page_that_matches_is_not_written_again(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)
        before = folder.page.stat().st_ino

        folder.write("fal", example("fal"), shell)

        assert folder.page.stat().st_ino == before

    def test_text_keeps_its_own_characters(self, folder: ReviewFolder, shell: Path) -> None:
        document = example("drama")
        document["film"]["title"] = "Игра без чувств"

        folder.write("drama", document, shell)

        assert "Игра без чувств" in folder.data_file("drama").read_text(encoding="utf-8")

    def test_no_temporary_file_is_left_behind(self, folder: ReviewFolder, shell: Path) -> None:
        folder.write("drama", example("drama"), shell)

        names = [path.name for path in folder.root.rglob("*")]
        assert sorted(names) == ["data", "drama.js", "index.html"]

    def test_a_document_of_another_section_is_refused(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        with pytest.raises(ValueError, match="holds the section 'fal', not 'drama'"):
            folder.write("drama", example("fal"), shell)
        assert not folder.root.exists()

    def test_an_unknown_section_is_refused(self, folder: ReviewFolder, shell: Path) -> None:
        with pytest.raises(ValueError, match="one of drama, fal, animation, resolve, got 'audio'"):
            folder.write("audio", {"section": "audio"}, shell)

    def test_a_missing_bundled_page_is_named(self, folder: ReviewFolder, tmp_path: Path) -> None:
        with pytest.raises(ReviewPageError, match=r"the bundled page .* cannot be read"):
            folder.write("drama", example("drama"), tmp_path / "absent.html")

    def test_a_review_folder_that_cannot_be_made_is_named(
        self, tmp_path: Path, shell: Path
    ) -> None:
        (tmp_path / "film").write_text("a file where the film folder should be", encoding="utf-8")
        folder = ReviewFolder.of_film(tmp_path / "film")

        with pytest.raises(ReviewPageError, match="cannot be written"):
            folder.write("drama", example("drama"), shell)


class TestTheFolder:
    def test_a_relative_folder_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must be an absolute path, got 'review'"):
            ReviewFolder(Path("review"))

    @pytest.mark.parametrize(
        ("file", "link"),
        [
            ("media/takes/s01/s01-t1.mp4", "../media/takes/s01/s01-t1.mp4"),
            ("review/sketches/s01-t1.png", "sketches/s01-t1.png"),
            ("drama/export/r2/plan.json", "../drama/export/r2/plan.json"),
        ],
    )
    def test_a_file_is_linked_from_the_review_folder(
        self, folder: ReviewFolder, file: str, link: str
    ) -> None:
        assert folder.link(folder.root.parent / file) == link

    def test_a_relative_file_is_refused(self, folder: ReviewFolder) -> None:
        with pytest.raises(ValueError, match="a linked file must be an absolute path"):
            folder.link(Path("media/a.png"))

    def test_an_unknown_section_has_no_data_file(self, folder: ReviewFolder) -> None:
        with pytest.raises(ValueError, match="got 'Drama'"):
            folder.data_file("Drama")


class TestTheGate:
    @pytest.fixture
    def message(self, tmp_path: Path) -> Path:
        return tmp_path / "gate.txt"

    def test_no_options_name_no_gate(self) -> None:
        assert Gate.of(None, None) is None

    def test_what_the_gate_asks_is_written_on_one_line(self) -> None:
        gate = Gate.of("G3+G4+G5", "Approve the package\n  and its exports.")

        assert gate is not None
        assert gate.as_dict() == {"id": "G3+G4+G5", "asks": "Approve the package and its exports."}

    def test_the_message_keeps_its_lines_and_loses_only_the_blank_ends(self, message: Path) -> None:
        message.write_text("\nG5 - package\n\n  Price: $1.20\n\n", encoding="utf-8")

        gate = Gate.of("G5", "Approve.", message)

        assert gate is not None
        assert gate.as_dict()["message"] == "G5 - package\n\n  Price: $1.20"

    @pytest.mark.parametrize(
        ("gate", "asks"), [("G4", None), (None, "Approve."), ("G4", "  "), (" ", "Approve.")]
    )
    def test_a_gate_goes_with_what_it_asks(self, gate: str | None, asks: str | None) -> None:
        with pytest.raises(ValueError, match="--gate and --asks go together"):
            Gate.of(gate, asks)

    def test_a_message_without_a_gate_is_refused(self, message: Path) -> None:
        message.write_text("G4", encoding="utf-8")

        with pytest.raises(ValueError, match="--message goes with --gate and --asks"):
            Gate.of(None, None, message)

    @pytest.mark.parametrize("name", ["../G4", "G4/x", " G4", ".hidden", "batch 2", "G" * 41])
    def test_a_gate_that_is_no_plain_name_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="a gate is a plain name"):
            Gate.of(name, "Approve.")

    @pytest.mark.parametrize(
        ("content", "said"),
        [("", "is empty"), (" \n\t\n", "is empty"), ("x" * 256_001, "the limit is 256000")],
        ids=["empty", "blank", "too long"],
    )
    def test_a_message_with_nothing_to_read_or_too_much_is_refused(
        self, message: Path, content: str, said: str
    ) -> None:
        message.write_text(content, encoding="utf-8")

        with pytest.raises(ValueError, match=said):
            Gate.of("G5", "Approve.", message)

    def test_a_message_that_cannot_be_read_is_named(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.txt"

        with pytest.raises(ValueError, match=r"the gate message .*missing\.txt cannot be read"):
            Gate.of("G5", "Approve.", missing)

    def test_a_message_that_is_not_text_is_named(self, message: Path) -> None:
        message.write_bytes(b"\xff\xfe\x00 not utf-8")

        with pytest.raises(ValueError, match="cannot be read"):
            Gate.of("G5", "Approve.", message)


class TestOpening:
    def test_without_an_opener_the_page_is_not_opened(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setattr("dramakit.review_page_io.shutil.which", lambda _name: None)

        assert open_page(tmp_path / "index.html") is False

    def test_the_opener_gets_the_page_and_is_left_running(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        started: list[tuple[list[str], dict[str, object]]] = []
        monkeypatch.setattr("dramakit.review_page_io.shutil.which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(
            "dramakit.review_page_io.subprocess.Popen",
            lambda args, **options: started.append((args, options)),
        )

        assert open_page(tmp_path / "index.html") is True
        [(args, options)] = started
        assert args[1] == str(tmp_path / "index.html")
        assert options["start_new_session"] is True
        assert options["stdout"] is subprocess.DEVNULL

    def test_an_opener_that_cannot_start_is_reported_as_not_opened(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def refuse(*_args: object, **_options: object) -> None:
            raise PermissionError("not allowed")

        monkeypatch.setattr("dramakit.review_page_io.shutil.which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr("dramakit.review_page_io.subprocess.Popen", refuse)

        assert open_page(tmp_path / "index.html") is False


class TestTheBuiltPage:
    @pytest.fixture(scope="class")
    def built(self) -> str:
        return ContractSync(REPO_ROOT).built_page().decode("utf-8")

    def test_the_helper_finds_the_page_its_plugin_carries(self, built: str) -> None:
        assert BUNDLED_PAGE.read_text(encoding="utf-8") == built

    def test_the_data_files_load_before_the_script_that_reads_them(self, built: str) -> None:
        places = [
            built.index(f'<script src="data/{name}.js"></script>')
            for name in ("drama", "fal", "resolve")
        ]
        assert places == sorted(places)
        assert places[-1] < built.index("<script>\n")

    def test_no_marker_is_left_unfilled(self, built: str) -> None:
        assert "/*@" not in built

    def test_the_page_asks_the_network_for_nothing(self, built: str) -> None:
        assert re.search(r"(src|href)=[\"']?(https?:)?//", built) is None
        assert "@import" not in built


@pytest.fixture(scope="module")
def section_validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads((PAGE_DIR / "schema.json").read_text("utf-8")))


def errors(validator: Draft202012Validator, document: Doc) -> list[str]:
    found = (
        f"{'/'.join(map(str, error.absolute_path)) or '<root>'}:{error.validator}"
        for error in validator.iter_errors(document)
    )
    return sorted(found)


class TestTheSectionContract:
    @pytest.mark.parametrize(
        ("section", "field", "value"),
        [
            ("drama", "attempts", []),
            ("fal", "shots", []),
            ("resolve", "plan", {"plan_id": "p", "spent_usd": 0}),
        ],
    )
    def test_a_section_carries_no_field_of_another(
        self, section_validator: Draft202012Validator, section: str, field: str, value: object
    ) -> None:
        document = example(section)
        document[field] = value

        [error] = section_validator.iter_errors(document)
        assert list(error.schema_path)[-2:] == ["then", "properties"]
        assert error.instance == value

    @pytest.mark.parametrize(
        ("section", "field"),
        [("drama", "shots"), ("fal", "attempts"), ("resolve", "timeline")],
    )
    def test_a_section_must_carry_its_own_body(
        self, section_validator: Draft202012Validator, section: str, field: str
    ) -> None:
        document = example(section)
        del document[field]

        assert errors(section_validator, document) == ["<root>:required"]

    @pytest.mark.parametrize(
        "file",
        ["/home/someone/media/a.mp4", "C:\\media\\a.mp4", "media\\a.mp4", ""],
        ids=["absolute", "drive", "backslash", "empty"],
    )
    def test_a_file_is_relative_with_forward_slashes(
        self, section_validator: Draft202012Validator, file: str
    ) -> None:
        document = example("resolve")
        document["render"]["file"] = file

        assert errors(section_validator, document) != []

    def test_every_example_is_named_after_its_section(self) -> None:
        for path in sorted((PAGE_DIR / "examples").glob("*.json")):
            assert example(path.stem)["section"] == path.stem


QC_ENUMS = {
    "severity": QC_SEVERITIES,
    "disposition": QC_DISPOSITIONS,
    "source": QC_SOURCES,
    "decided_by": QC_DECIDERS,
}


def qc_row(**changes: object) -> Doc:
    row: Doc = {
        "shot": "s03",
        "code": "freeze",
        "severity": "issue",
        "disposition": "open",
        "source": "judge",
        "decided_by": "none",
    }
    return row | changes


NEW_FINDING: Doc = {"shot": "s03", "code": "freeze", "severity": "issue", "source": "judge"}


def with_rows(section: str, *rows: Doc) -> Doc:
    document = example(section)
    document["qc"] = list(rows)
    return document


def rows_of(document: Mapping[str, object]) -> list[Doc]:
    return cast(list[Doc], document["qc"])


class TestQcRowsInTheSchema:
    @pytest.mark.parametrize("section", ["drama", "fal", "resolve"])
    def test_every_section_may_carry_rows(
        self, section_validator: Draft202012Validator, section: str
    ) -> None:
        assert errors(section_validator, with_rows(section, qc_row())) == []

    def test_a_section_without_rows_is_still_whole(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        del document["qc"]

        assert errors(section_validator, document) == []

    def test_an_empty_list_says_the_checks_found_nothing(
        self, section_validator: Draft202012Validator
    ) -> None:
        assert errors(section_validator, with_rows("resolve")) == []

    def test_a_row_may_carry_a_note(self, section_validator: Draft202012Validator) -> None:
        document = with_rows("fal", qc_row(note="Held for 0.75 s."))

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param({"severity": "critical"}, "qc/0/severity:enum", id="judge severity"),
            pytest.param({"disposition": "closed"}, "qc/0/disposition:enum", id="disposition"),
            pytest.param({"source": "person"}, "qc/0/source:enum", id="source"),
            pytest.param({"decided_by": "judge"}, "qc/0/decided_by:enum", id="decider"),
            pytest.param({"shot": "s 03"}, "qc/0/shot:pattern", id="shot with a space"),
            pytest.param({"shot": ""}, "qc/0/shot:pattern", id="empty shot"),
            pytest.param({"code": ""}, "qc/0/code:minLength", id="empty code"),
            pytest.param({"note": ""}, "qc/0/note:minLength", id="empty note"),
            pytest.param({"note": "x" * 301}, "qc/0/note:maxLength", id="long note"),
            pytest.param({"evidence": "e"}, "qc/0:additionalProperties", id="unknown field"),
        ],
    )
    def test_a_row_that_breaks_a_rule_is_named_by_its_place(
        self, section_validator: Draft202012Validator, change: Doc, expected: str
    ) -> None:
        assert errors(section_validator, with_rows("fal", qc_row(**change))) == [expected]

    @pytest.mark.parametrize("field", [*QC_ENUMS, "shot", "code"])
    def test_a_row_needs_all_of_its_fields_but_the_note(
        self, section_validator: Draft202012Validator, field: str
    ) -> None:
        row = qc_row()
        del row[field]

        assert errors(section_validator, with_rows("fal", row)) == ["qc/0:required"]

    def test_a_section_of_the_older_minor_is_no_longer_what_writers_write(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        document["contract_version"] = "0.3.0"

        assert errors(section_validator, document) == ["contract_version:const"]

    @pytest.mark.parametrize("field", list(QC_ENUMS))
    def test_the_helper_names_the_values_the_schema_allows(self, field: str) -> None:
        schema = json.loads((PAGE_DIR / "schema.json").read_text("utf-8"))
        allowed = schema["$defs"]["qcRow"]["properties"][field]["enum"]

        assert list(QC_ENUMS[field]) == allowed


class TestQcRowsOfTheWriter:
    def test_a_new_finding_is_open_and_nobody_has_decided_it(self) -> None:
        row = QcRow(shot="s03", code="freeze", severity="issue", source="judge")

        assert row.as_dict() == qc_row()

    def test_a_decided_row_keeps_what_was_decided_and_by_whom(self) -> None:
        row = QcRow(
            "s03",
            "framing",
            "fyi",
            "judge",
            disposition="creative_intent",
            decided_by="user",
            note="Kept as it is.",
        )

        assert row.as_dict() == qc_row(
            code="framing",
            severity="fyi",
            disposition="creative_intent",
            decided_by="user",
            note="Kept as it is.",
        )

    def test_the_attempt_a_finding_was_made_on_is_a_field_of_its_own(
        self, section_validator: Draft202012Validator
    ) -> None:
        row = QcRow("s03", "freeze", "issue", "judge", attempt=QcAttempt("s03-redraw1", 2))

        assert row.as_dict() == qc_row(attempt={"step": "s03-redraw1", "n": 2})
        assert errors(section_validator, with_rows("fal", row.as_dict())) == []

    @pytest.mark.parametrize(
        ("attempt", "said"),
        [
            pytest.param(("s 03", 1), "names its step by its id", id="step with a space"),
            pytest.param(("", 1), "names its step by its id", id="empty step"),
            pytest.param(("s03", 0), "counts submissions from 1", id="zero"),
            pytest.param(("s03", True), "counts submissions from 1", id="a bool is no count"),
        ],
    )
    def test_an_attempt_the_page_could_not_rank_by_is_refused(
        self, attempt: tuple[str, object], said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            QcAttempt(*attempt)  # type: ignore[arg-type]

    def test_a_row_attempt_is_a_qc_attempt(self) -> None:
        with pytest.raises(ValueError, match="attempt is a QcAttempt"):
            QcRow("s03", "freeze", "issue", "judge", attempt=("s03", 1))  # type: ignore[arg-type]

    def test_the_schema_refuses_an_attempt_that_is_not_a_step_and_a_count(
        self, section_validator: Draft202012Validator
    ) -> None:
        for attempt in ({"step": "s03"}, {"step": "s03", "n": 0}, {"step": "s03", "n": 1, "x": 1}):
            row = qc_row(attempt=attempt)

            assert errors(section_validator, with_rows("fal", row)) != [], attempt

    def test_a_note_is_written_on_one_line(self) -> None:
        row = QcRow("s03", "freeze", "issue", "judge", note="Held\n  for 0.75 s.\n")

        assert row.as_dict()["note"] == "Held for 0.75 s."

    def test_a_note_at_the_limit_is_accepted(self) -> None:
        row = QcRow("s03", "freeze", "issue", "judge", note="x" * 300)

        assert row.as_dict()["note"] == "x" * 300

    @pytest.mark.parametrize(
        ("field", "value"),
        [(field, value) for field, values in QC_ENUMS.items() for value in values],
    )
    def test_every_value_of_the_schema_makes_a_row_that_fits_it(
        self, section_validator: Draft202012Validator, field: str, value: str
    ) -> None:
        changes: Doc = {field: value}
        row = QcRow(**(NEW_FINDING | changes))

        assert errors(section_validator, with_rows("fal", row.as_dict())) == []

    @pytest.mark.parametrize(
        ("changes", "said"),
        [
            pytest.param({"shot": ""}, "names a shot by its id", id="empty shot"),
            pytest.param({"shot": "s 03"}, "names a shot by its id", id="shot with a space"),
            pytest.param({"shot": "s" * 129}, "names a shot by its id", id="shot too long"),
            pytest.param({"code": " "}, "needs the code that raised it", id="blank code"),
            pytest.param(
                {"severity": "critical"}, "severity is one of fyi, issue, blocker", id="sev"
            ),
            pytest.param(
                {"disposition": "closed"},
                "disposition is one of open, will_fix, best_possible, creative_intent",
                id="disposition",
            ),
            pytest.param(
                {"source": "person"}, "source is one of judge, agent, user, check", id="src"
            ),
            pytest.param(
                {"decided_by": "judge"}, "decided_by is one of user, agent, none", id="by"
            ),
            pytest.param({"note": "  "}, "a QC note needs words", id="blank note"),
            pytest.param({"note": "x" * 301}, "at most 300 characters, got 301", id="long note"),
        ],
    )
    def test_a_row_the_page_could_not_use_is_refused_by_its_field(
        self, changes: Doc, said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            QcRow(**(NEW_FINDING | changes))

    def test_the_long_note_is_measured_after_the_blanks_are_folded(self) -> None:
        row = QcRow("s03", "freeze", "issue", "judge", note=("x " * 150).strip())

        assert len(str(row.as_dict()["note"])) == 299

    def test_a_row_cannot_be_changed_after_it_is_made(self) -> None:
        row = QcRow("s03", "freeze", "issue", "judge")

        with pytest.raises(AttributeError):
            row.severity = "blocker"  # type: ignore[misc]


class TestAddingRowsToASection:
    def test_the_rows_join_the_document_and_the_original_is_left_alone(self) -> None:
        original = example("fal")
        del original["qc"]
        rows = [QcRow("s03", "freeze", "issue", "judge"), QcRow("s04", "gap", "blocker", "check")]

        added = with_qc(original, rows)

        assert [row["shot"] for row in rows_of(added)] == ["s03", "s04"]
        assert "qc" not in original
        assert {key: value for key, value in added.items() if key != "qc"} == original

    def test_a_section_with_no_findings_carries_an_empty_list(self) -> None:
        original = example("resolve")
        del original["qc"]

        assert with_qc(original, [])["qc"] == []

    def test_rows_may_come_from_any_iterable(self) -> None:
        original = example("fal")
        del original["qc"]

        added = with_qc(original, (QcRow("s03", "freeze", "issue", "judge") for _ in range(2)))

        assert len(rows_of(added)) == 2

    def test_the_rows_keep_the_order_they_were_given(self) -> None:
        original = example("fal")
        del original["qc"]
        codes = ["b", "a", "c"]

        added = with_qc(original, [QcRow("s03", code, "fyi", "judge") for code in codes])

        assert [row["code"] for row in rows_of(added)] == codes

    def test_a_section_that_has_rows_is_refused_rather_than_merged(self) -> None:
        with pytest.raises(ValueError, match="'fal' section already carries QC rows"):
            with_qc(example("fal"), [QcRow("s03", "freeze", "issue", "judge")])

    def test_a_value_that_is_no_row_is_refused(self) -> None:
        original = example("fal")
        del original["qc"]

        with pytest.raises(ValueError, match="QC rows are QcRow values, got dict"):
            with_qc(original, [qc_row()])  # type: ignore[list-item]

    def test_a_written_section_reads_back_with_its_rows(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        document = example("resolve")
        del document["qc"]
        rows = [QcRow("s04", "black_frames", "blocker", "check", note="Black from 12.00 s.")]

        folder.write("resolve", with_qc(document, rows), shell)

        _, read = read_back(folder.data_file("resolve").read_text(encoding="utf-8"))
        assert read["qc"] == [
            qc_row(shot="s04", code="black_frames", severity="blocker", source="check")
            | {"note": "Black from 12.00 s."}
        ]

    @pytest.mark.parametrize("section", ["fal", "resolve"])
    def test_every_example_row_is_one_the_writer_could_have_made(self, section: str) -> None:
        rows = rows_of(example(section))

        assert rows
        assert [QcRow(**row).as_dict() for row in rows] == rows


Change = Callable[[Doc], object]


def first_pair(document: Doc) -> Doc:
    pair: Doc = document["pairs"][0]
    return pair


def first_observed(document: Doc) -> Doc:
    row: Doc = document["observed"][0]
    return row


def the_only_error_sits_in_the_section_rule(
    validator: Draft202012Validator, document: Doc, value: object
) -> bool:
    [error] = validator.iter_errors(document)
    return list(error.schema_path)[-2:] == ["then", "properties"] and error.instance == value


class TestPairsInTheSchema:
    def test_a_section_without_pairs_is_still_whole(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        del document["pairs"]

        assert errors(section_validator, document) == []

    def test_an_empty_list_says_no_join_was_judged(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        document["pairs"] = []

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize("section", ["drama", "resolve"])
    def test_only_the_fal_section_carries_pairs(
        self, section_validator: Draft202012Validator, section: str
    ) -> None:
        document = example(section)
        document["pairs"] = []

        assert the_only_error_sits_in_the_section_rule(section_validator, document, [])

    def test_a_pass_names_no_faulted_take(self, section_validator: Draft202012Validator) -> None:
        document = example("fal")
        pair = first_pair(document)
        pair.update(decision="pass", why="no critical or major question failed")
        del pair["faulted"]

        assert errors(section_validator, document) == []

    def test_a_pass_that_names_a_faulted_take_is_refused(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        first_pair(document)["decision"] = "pass"

        assert errors(section_validator, document) == ["pairs/0:not"]

    @pytest.mark.parametrize("decision", ["redraw", "flag"])
    def test_a_redraw_or_a_flag_names_the_faulted_take(
        self, section_validator: Draft202012Validator, decision: str
    ) -> None:
        document = example("fal")
        pair = first_pair(document)
        pair["decision"] = decision
        del pair["faulted"]

        assert errors(section_validator, document) == ["pairs/0:required"]

    def test_a_failed_answer_carries_its_evidence(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        failed = first_pair(document)["questions"][1]
        assert failed["answer"] == "fail"
        del failed["evidence"]

        assert errors(section_validator, document) == ["pairs/0/questions/1:required"]

    @pytest.mark.parametrize("answer", ["pass", "unverified"])
    def test_an_answer_that_finds_no_fault_may_go_without_evidence(
        self, section_validator: Draft202012Validator, answer: str
    ) -> None:
        document = example("fal")
        question = first_pair(document)["questions"][1]
        question["answer"] = answer
        del question["evidence"]

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param(lambda p: p.update(join="s01 s02"), "pairs/0/join:pattern", id="join id"),
            pytest.param(lambda p: p.update(kind="jump"), "pairs/0/kind:enum", id="join kind"),
            pytest.param(lambda p: p.pop("why"), "pairs/0:required", id="no why"),
            pytest.param(
                lambda p: p.update(verdict="ok"), "pairs/0:additionalProperties", id="key"
            ),
            pytest.param(lambda p: p.update(decision="fix"), "pairs/0/decision:enum", id="a fix"),
            pytest.param(lambda p: p.update(faulted="both"), "pairs/0/faulted:enum", id="both"),
            pytest.param(lambda p: p["earlier"].pop("step"), "pairs/0/earlier:required", id="step"),
            pytest.param(
                lambda p: p["later"].update(file="/media/s02.mp4"),
                "pairs/0/later/file:pattern",
                id="absolute file",
            ),
            pytest.param(
                lambda p: p["later"].update(at_s=-0.04), "pairs/0/later/at_s:minimum", id="at_s"
            ),
            pytest.param(
                lambda p: p["questions"][0].update(severity="blocker"),
                "pairs/0/questions/0/severity:enum",
                id="QC word for a judge severity",
            ),
            pytest.param(
                lambda p: p["questions"][0].update(answer="yes"),
                "pairs/0/questions/0/answer:enum",
                id="answer",
            ),
            pytest.param(
                lambda p: p["questions"][0].update(evidence=""),
                "pairs/0/questions/0/evidence:minLength",
                id="empty evidence",
            ),
        ],
    )
    def test_a_pair_that_breaks_a_rule_is_named_by_its_place(
        self, section_validator: Draft202012Validator, change: Change, expected: str
    ) -> None:
        document = example("fal")
        change(first_pair(document))

        assert errors(section_validator, document) == [expected]


class TestObservedInTheSchema:
    def test_a_section_without_observed_takes_is_still_whole(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("drama")
        del document["observed"]

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize("section", ["fal", "resolve"])
    def test_only_the_drama_section_carries_observed_takes(
        self, section_validator: Draft202012Validator, section: str
    ) -> None:
        document = example(section)
        document["observed"] = []

        assert the_only_error_sits_in_the_section_rule(section_validator, document, [])

    def test_a_row_may_leave_out_the_moment_and_the_target(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("drama")
        row = first_observed(document)
        del row["at_s"], row["proposal"]["target"]

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize("kind", ["start_state", "carried_sentence", "retake"])
    @pytest.mark.parametrize("status", ["open", "accepted", "rejected"])
    def test_every_kind_of_change_may_stand_at_every_status(
        self, section_validator: Draft202012Validator, kind: str, status: str
    ) -> None:
        document = example("drama")
        first_observed(document)["proposal"].update(kind=kind, status=status)

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param(lambda r: r.update(shot="s 03"), "observed/0/shot:pattern", id="shot"),
            pytest.param(lambda r: r.update(at_s=-1), "observed/0/at_s:minimum", id="moment"),
            pytest.param(lambda r: r.pop("proposal"), "observed/0:required", id="no proposal"),
            pytest.param(lambda r: r.update(note="n"), "observed/0:additionalProperties", id="key"),
            pytest.param(
                lambda r: r.update(differences=[]),
                "observed/0/differences:minItems",
                id="nothing differs",
            ),
            pytest.param(
                lambda r: r["differences"][0].pop("planned"),
                "observed/0/differences/0:required",
                id="difference without the plan",
            ),
            pytest.param(
                lambda r: r["differences"][0].update(observed=""),
                "observed/0/differences/0/observed:minLength",
                id="empty observation",
            ),
            pytest.param(
                lambda r: r["proposal"].update(kind="carried"),
                "observed/0/proposal/kind:enum",
                id="kind",
            ),
            pytest.param(
                lambda r: r["proposal"].update(status="applied"),
                "observed/0/proposal/status:enum",
                id="status",
            ),
            pytest.param(
                lambda r: r["proposal"].pop("status"),
                "observed/0/proposal:required",
                id="no status",
            ),
            pytest.param(
                lambda r: r["proposal"].update(target="next shot"),
                "observed/0/proposal/target:pattern",
                id="target",
            ),
        ],
    )
    def test_a_row_that_breaks_a_rule_is_named_by_its_place(
        self, section_validator: Draft202012Validator, change: Change, expected: str
    ) -> None:
        document = example("drama")
        change(first_observed(document))

        assert errors(section_validator, document) == [expected]


# In the fal example the chosen take of s02 carries every measure but the prefilter's duplicate.
SPOKEN_TAKE = 6


def measures_of(document: Doc, index: int = SPOKEN_TAKE) -> Doc:
    metrics: Doc = document["attempts"][index]["metrics"]
    return metrics


class TestMeasuresAndDriftInTheSchema:
    def test_a_section_without_measures_or_a_drift_curve_is_still_whole(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        del document["drift"]
        for attempt in document["attempts"]:
            attempt.pop("metrics", None)

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize("section", ["drama", "resolve"])
    def test_only_the_fal_section_carries_a_drift_curve(
        self, section_validator: Draft202012Validator, section: str
    ) -> None:
        document = example(section)
        document["drift"] = []

        assert the_only_error_sits_in_the_section_rule(section_validator, document, [])

    def test_a_take_that_repeats_another_names_its_file(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        measures_of(document)["prefilter"]["duplicate_of"] = "../media/takes/s01/s01-t1.mp4"

        assert errors(section_validator, document) == []

    def test_a_generated_sound_is_an_attempt_of_its_own_kind(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        bed = {**document["attempts"][2], "step": "cue_bed", "kind": "sound"}
        document["attempts"].append(bed)

        assert errors(section_validator, document) == []

    def test_a_relip_is_the_judge_block_of_a_take_and_never_of_a_join(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        assert document["attempts"][SPOKEN_TAKE]["judge"]["decision"] == "relip"
        first_pair(document)["decision"] = "relip"

        assert errors(section_validator, document) == ["pairs/0/decision:enum"]

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param(
                lambda d: measures_of(d)["lip_offset"].pop("ms"),
                "attempts/6/metrics/lip_offset:required",
                id="a readable offset without its milliseconds",
            ),
            pytest.param(
                lambda d: measures_of(d)["audio_follow"].update(peak=1.2),
                "attempts/6/metrics/audio_follow/peak:maximum",
                id="a peak above one",
            ),
            pytest.param(
                lambda d: measures_of(d)["faces"][0].update(flags=["extra_face"]),
                "attempts/6/metrics/faces/0/flags/0:enum",
                id="an extra face as a flag",
            ),
            pytest.param(
                lambda d: measures_of(d)["prefilter"].update(duplicate_of="/media/s01-t1.mp4"),
                "attempts/6/metrics/prefilter/duplicate_of:pattern",
                id="a repeated take outside the folder",
            ),
            pytest.param(
                lambda d: measures_of(d).update(face_similarity=0.7),
                "attempts/6/metrics:additionalProperties",
                id="a bare score",
            ),
            pytest.param(
                lambda d: d["drift"][0].update(points=[]),
                "drift/0/points:minItems",
                id="a person without a take",
            ),
            pytest.param(
                lambda d: d["drift"][0]["points"][0].pop("n"),
                "drift/0/points/0:required",
                id="a point without its attempt",
            ),
            pytest.param(
                lambda d: d["drift"][0]["points"][1].update(similarity=-1.5),
                "drift/0/points/1/similarity:minimum",
                id="a similarity below minus one",
            ),
            pytest.param(
                lambda d: d["drift"][0]["points"][1].update(outlier="yes"),
                "drift/0/points/1/outlier:type",
                id="an outlier as text",
            ),
        ],
    )
    def test_a_measure_or_a_point_that_breaks_a_rule_is_named_by_its_place(
        self, section_validator: Draft202012Validator, change: Change, expected: str
    ) -> None:
        document = example("fal")
        change(document)

        assert errors(section_validator, document) == [expected]


# In the fal example the chosen take of s01 was picked over its second candidate in both orders.
PICKED_TAKE = 4


def pick_of(document: Doc) -> Doc:
    pick: Doc = document["attempts"][PICKED_TAKE]["pick"]
    return pick


class TestPicksAndSpeakersInTheSchema:
    @pytest.mark.parametrize(
        "change",
        [
            pytest.param({"applied": False}, id="offered and not applied"),
            pytest.param({"applied": False, "both_orders": False}, id="named in one order only"),
            pytest.param({"over": [2, 3]}, id="over two candidates"),
        ],
    )
    def test_a_pick_offered_or_held_in_one_order_only_is_whole(
        self, section_validator: Draft202012Validator, change: Doc
    ) -> None:
        document = example("fal")
        pick_of(document).update(change)

        assert errors(section_validator, document) == []

    def test_a_speaker_that_could_not_tell_carries_no_value(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        measures_of(document)["speaker"] = [{"person": "The fisherman", "readable": False}]

        assert errors(section_validator, document) == []

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            pytest.param(
                lambda d: pick_of(d).update(both_orders=False),
                "attempts/4/pick/both_orders:const",
                id="applied though one order named another take",
            ),
            pytest.param(
                lambda d: pick_of(d).pop("applied"),
                "attempts/4/pick:required",
                id="a pick that does not say whether it was applied",
            ),
            pytest.param(
                lambda d: pick_of(d).update(over=[2, 2]),
                "attempts/4/pick/over:uniqueItems",
                id="one candidate twice",
            ),
            pytest.param(
                lambda d: pick_of(d).update(over=[0]),
                "attempts/4/pick/over/0:minimum",
                id="an attempt numbered from zero",
            ),
            pytest.param(
                lambda d: pick_of(d).update(pick="first"),
                "attempts/4/pick:additionalProperties",
                id="the agent's answer as it was given",
            ),
            pytest.param(
                lambda d: measures_of(d)["speaker"][0].pop("reference"),
                "attempts/6/metrics/speaker/0:required",
                id="a voice heard against nothing",
            ),
            pytest.param(
                lambda d: measures_of(d)["speaker"][0].update(similarity=1.2),
                "attempts/6/metrics/speaker/0/similarity:maximum",
                id="a voice closer than the same",
            ),
            pytest.param(
                lambda d: measures_of(d)["speaker"][0].update(reference="voice-s02.mp3"),
                "attempts/6/metrics/speaker/0/reference:pattern",
                id="a voice line named by its file",
            ),
        ],
    )
    def test_a_pick_or_a_speaker_that_breaks_a_rule_is_named_by_its_place(
        self, section_validator: Draft202012Validator, change: Change, expected: str
    ) -> None:
        document = example("fal")
        change(document)

        assert errors(section_validator, document) == [expected]

    def test_a_keep_of_the_only_take_has_nothing_it_was_picked_over(
        self, section_validator: Draft202012Validator
    ) -> None:
        document = example("fal")
        pick_of(document).update(over=[])

        assert errors(section_validator, document) == []


class TestTheEntryAtTheRoot:
    @pytest.mark.parametrize("section", ["drama", "fal", "resolve"])
    def test_any_section_write_leaves_a_page_at_the_root_that_forwards_to_the_review(
        self, folder: ReviewFolder, shell: Path, section: str
    ) -> None:
        folder.write(section, example(section), shell)

        entry = folder.root.parent / "review.html"
        text = entry.read_text(encoding="utf-8")
        assert 'content="0; url=review/index.html"' in text
        assert '<a href="review/index.html">' in text
        assert ROOT_MARK in text
        assert (entry.parent / "review" / "index.html").is_file()

    def test_the_links_are_relative_so_the_folder_can_move(
        self, folder: ReviewFolder, shell: Path, tmp_path: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)

        assert str(tmp_path) not in folder.root_entry.read_text(encoding="utf-8")

    def test_a_second_write_leaves_the_entry_as_it_was(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.write("drama", example("drama"), shell)
        before = folder.root_entry.stat().st_mtime_ns

        folder.write("fal", example("fal"), shell)

        assert folder.root_entry.stat().st_mtime_ns == before

    def test_a_file_of_the_user_at_that_path_is_refused_and_nothing_is_written(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.root_entry.parent.mkdir(parents=True)
        folder.root_entry.write_text("my own notes\n", encoding="utf-8")

        with pytest.raises(ReviewPageError, match="is not the generated review entry"):
            folder.write("drama", example("drama"), shell)

        assert folder.root_entry.read_text(encoding="utf-8") == "my own notes\n"
        assert not folder.root.exists()

    def test_a_generated_entry_of_an_older_text_is_replaced(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        folder.root_entry.parent.mkdir(parents=True)
        folder.root_entry.write_text(f"{ROOT_MARK}\nold\n", encoding="utf-8")

        folder.write("drama", example("drama"), shell)

        assert "review/index.html" in folder.root_entry.read_text(encoding="utf-8")


def record_of(folder: ReviewFolder, section: str) -> RefreshRecord:
    record = folder.recorded(section)
    assert record is not None
    return record


def stale(folder: ReviewFolder, section: str) -> bool:
    return record_of(folder, section).stale


class TestRefreshRecords:
    def test_the_gate_on_disk_is_read_back_with_its_message(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        document = {**example("drama"), "gate": {"id": "G3", "asks": "Approve", "message": "m\nn"}}
        folder.write("drama", document, shell)

        gate = folder.open_gate("drama")

        assert gate == Gate("G3", "Approve", "m\nn")

    def test_no_gate_is_none_for_a_missing_or_gateless_section(
        self, folder: ReviewFolder, shell: Path
    ) -> None:
        assert folder.open_gate("fal") is None
        document = {key: value for key, value in example("fal").items() if key != "gate"}
        folder.write("fal", document, shell)
        assert folder.open_gate("fal") is None

    def test_a_record_is_stale_only_when_its_files_changed(
        self, folder: ReviewFolder, tmp_path: Path
    ) -> None:
        source = tmp_path / "package.json"
        source.write_text("{}", encoding="utf-8")
        folder.remember("drama", {"package": str(source)}, [source])
        assert not stale(folder, "drama")

        source.write_text('{"a": 1}', encoding="utf-8")
        assert stale(folder, "drama")

        folder.settle(record_of(folder, "drama"))
        assert not stale(folder, "drama")

    def test_a_file_that_appears_changes_the_stamp(
        self, folder: ReviewFolder, tmp_path: Path
    ) -> None:
        source = tmp_path / "ledger.jsonl"
        folder.remember("fal", {}, [source])
        assert not stale(folder, "fal")

        source.write_text("row\n", encoding="utf-8")

        assert stale(folder, "fal")


class TestFindingTheActiveFilm:
    def film_with_record(self, root: Path) -> Path:
        ReviewFolder.of_film(root).remember("drama", {}, [])
        return root

    def test_the_film_that_holds_the_edited_file_is_found(self, tmp_path: Path) -> None:
        film = self.film_with_record(tmp_path / "A")

        assert active_films(None, [film / "drama" / "package.json"]) == [film]

    def test_films_below_the_working_folder_are_found_two_levels_down(self, tmp_path: Path) -> None:
        near = self.film_with_record(tmp_path / "A")
        far = self.film_with_record(tmp_path / "films" / "B")
        self.film_with_record(tmp_path / "x" / "y" / "z" / "C")

        assert set(active_films(tmp_path, [])) == {near, far}

    def test_the_most_recently_refreshed_come_first_and_only_a_few_are_kept(
        self, tmp_path: Path
    ) -> None:
        import os

        films = [self.film_with_record(tmp_path / name) for name in "ABCDE"]
        for age, film in enumerate(films):
            record = film / "review" / "refresh"
            os.utime(record, (1_000_000 + age, 1_000_000 + age))

        assert active_films(tmp_path, []) == [films[4], films[3], films[2]]

    def test_a_working_folder_without_a_film_finds_none(self, tmp_path: Path) -> None:
        assert active_films(tmp_path, []) == []
