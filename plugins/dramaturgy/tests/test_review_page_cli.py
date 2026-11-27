"""`dramakit review page`: where the page goes, the gate it asks, approvals and the changes since
the last one, opening the page and the report."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dramakit.page_drama import DramaSection
from page_docs import ReadSection, RunPage, WriteFilm, shot_of
from page_docs import film as film  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import Rewrite, Run
from review_cli_docs import rewrite as rewrite  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture
from stage_docs import WriteCut
from stage_docs import write_cut as write_cut  # the fixture

LATER = datetime(2026, 10, 19, 9, 0, tzinfo=UTC)


class TestAPackageWrittenInPart:
    @pytest.mark.parametrize("stage", ["brief", "story", "bible", "script"])
    def test_a_package_before_its_shots_gets_a_page_with_no_shot_yet(
        self, run_page: RunPage, write_cut: WriteCut, stage: str
    ) -> None:
        status, out, _ = run_page(package=write_cut(stage))

        assert (status, " · 0 shots · " in out) == (0, True)


class TestTheFilmFolder:
    def test_the_page_goes_into_the_folder_the_brief_names(
        self, run_page: RunPage, film: Path
    ) -> None:
        status, out, _ = run_page()

        assert status == 0
        assert (film / "review" / "index.html").is_file()
        assert out.startswith(f"page: {film / 'review' / 'index.html'} · 4 shots · ")

    def test_a_film_folder_given_that_matches_the_brief_is_taken(
        self, run_page: RunPage, film: Path
    ) -> None:
        status, _, _ = run_page("--film", film)

        assert status == 0

    def test_a_film_folder_other_than_the_brief_names_is_refused(
        self, run_page: RunPage, tmp_path: Path
    ) -> None:
        status, _, err = run_page("--film", tmp_path / "Other")

        assert status == 2
        assert "is not the film folder the brief names" in err
        assert not (tmp_path / "Other").exists()

    def test_without_a_film_folder_the_page_goes_beside_the_package_and_says_so(
        self, run_page: RunPage, write_film: WriteFilm, tmp_path: Path
    ) -> None:
        package = write_film({"brief.film_folder": None})

        status, _, err = run_page(package=package)

        assert status == 0
        assert (tmp_path / "review" / "data" / "drama.js").is_file()
        assert err.startswith("note: no brief.film_folder; the page goes beside")

    def test_a_film_folder_given_where_the_brief_names_none_is_taken(
        self, run_page: RunPage, write_film: WriteFilm, tmp_path: Path
    ) -> None:
        package = write_film({"brief.film_folder": None})

        status, _, err = run_page("--film", tmp_path / "Elsewhere", package=package)

        assert (status, err) == (0, "")
        assert (tmp_path / "Elsewhere" / "review" / "data" / "drama.js").is_file()

    def test_a_second_run_leaves_the_sections_of_other_tools_alone(
        self, run_page: RunPage, film: Path
    ) -> None:
        fal = film / "review" / "data" / "fal.js"
        fal.parent.mkdir(parents=True)
        fal.write_text("window.REVIEW_DATA.fal = {};\n", encoding="utf-8")

        run_page()
        run_page()

        assert fal.read_text(encoding="utf-8") == "window.REVIEW_DATA.fal = {};\n"


class TestTheGate:
    def test_the_gate_and_what_it_asks_are_written(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page("--gate", "G4", "--asks", "Approve the shots\n and the sound plan.")

        assert read_section()["gate"] == {
            "id": "G4",
            "asks": "Approve the shots and the sound plan.",
        }

    def test_the_whole_gate_message_goes_onto_the_page(
        self, run_page: RunPage, read_section: ReadSection, tmp_path: Path
    ) -> None:
        message = tmp_path / "G4.txt"
        message.write_text("G4 - shots\n\nPrice: $1.20\n", encoding="utf-8")

        run_page("--gate", "G4", "--asks", "Approve the shots.", "--message", message)

        assert read_section()["gate"]["message"] == "G4 - shots\n\nPrice: $1.20"

    def test_a_message_that_cannot_be_read_writes_nothing(
        self, run_page: RunPage, film: Path, tmp_path: Path
    ) -> None:
        status, _, err = run_page(
            "--gate", "G4", "--asks", "Approve.", "--message", tmp_path / "missing.txt"
        )

        assert status == 2
        assert "missing.txt cannot be read" in err
        assert not (film / "review").exists()

    def test_without_a_gate_the_section_names_none(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        assert "gate" not in read_section()

    @pytest.mark.parametrize(
        "argv", [("--gate", "G4"), ("--asks", "Approve."), ("--gate", "G4", "--asks", "  ")]
    )
    def test_a_gate_goes_with_what_it_asks(self, run_page: RunPage, argv: tuple[str, ...]) -> None:
        status, _, err = run_page(*argv)

        assert status == 2
        assert "--gate and --asks go together" in err


class TestApprovals:
    @pytest.fixture
    def package(self, write_film: WriteFilm) -> Path:
        return write_film()

    def test_before_any_approval_nothing_is_marked(
        self, run_page: RunPage, read_section: ReadSection, package: Path
    ) -> None:
        run_page(package=package)

        section = read_section()
        assert "changes" not in section
        assert all("change" not in shot for shot in section["shots"])

    def test_an_approval_is_kept_and_nothing_has_changed_since(
        self, run_page: RunPage, read_section: ReadSection, package: Path, film: Path
    ) -> None:
        status, out, _ = run_page("--approved", "G4", package=package)

        assert status == 0
        assert (film / "review" / "approved" / "G4.json").is_file()
        assert read_section()["changes"] == {
            "against": "G4",
            "approved_at": "2026-10-18T16:20:00Z",
            "new": [],
            "changed": [],
            "removed": [],
        }
        assert "against G4: 0 new, 0 changed, 0 removed" in out

    def test_shots_new_changed_and_removed_since_the_approval_are_marked(
        self, run_page: RunPage, read_section: ReadSection, package: Path, rewrite: Rewrite
    ) -> None:
        run_page("--approved", "G4", package=package)

        def edit(document: dict[str, object]) -> None:
            shots = document["shots"]
            assert isinstance(shots, list)
            shots[1]["action"] = "A fisherman coils a rope."
            shots[3]["id"] = "s05"

        rewrite(package, edit)
        run_page(package=package, now=LATER)

        section = read_section()
        assert (section["changes"]["changed"], section["changes"]["new"]) == (["s02"], ["s05"])
        assert section["changes"]["removed"] == ["s04"]
        assert shot_of(section, "s02")["change"] == "changed"
        assert shot_of(section, "s05")["change"] == "new"
        assert "change" not in shot_of(section, "s01")

    def test_a_new_sketch_or_finding_is_no_change_of_the_shot(
        self, run_page: RunPage, read_section: ReadSection, package: Path, film: Path
    ) -> None:
        run_page("--approved", "G4", package=package)
        (film / "review" / "sketches").mkdir()
        (film / "review" / "sketches" / "s01-t1.png").write_bytes(b"picture")

        run_page(package=package)

        assert read_section()["changes"]["changed"] == []

    def test_the_newest_approval_is_the_one_measured_against(
        self, run_page: RunPage, read_section: ReadSection, package: Path
    ) -> None:
        run_page("--approved", "G5", package=package, now=LATER)
        run_page("--approved", "G4", package=package)

        run_page(package=package)

        assert read_section()["changes"]["against"] == "G5"

    def test_a_merged_gate_is_approved_under_its_own_name(
        self, run_page: RunPage, read_section: ReadSection, package: Path, film: Path
    ) -> None:
        status, _, _ = run_page("--approved", "G3+G4+G5", package=package)

        assert status == 0
        assert (film / "review" / "approved" / "G3+G4+G5.json").is_file()
        assert read_section()["changes"]["against"] == "G3+G4+G5"

    def test_a_file_that_is_no_approval_record_is_named(
        self, run_page: RunPage, package: Path, film: Path
    ) -> None:
        record = film / "review" / "approved" / "G3.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({"gate": "G3"}), encoding="utf-8")

        status, _, err = run_page(package=package)

        assert status == 2
        assert f"{record} is no approval record" in err

    @pytest.mark.parametrize("gate", ["../G4", "G4/x", "", ".hidden"])
    def test_a_gate_that_is_no_plain_name_is_refused(
        self, run_page: RunPage, package: Path, film: Path, gate: str
    ) -> None:
        status, _, err = run_page("--approved", gate, package=package)

        assert status == 2
        assert "a gate is a plain name" in err
        assert not (film / "review" / "approved").exists()


class TestOpeningAndReport:
    def test_the_page_is_opened_unless_told_not_to(
        self, run_review: Run, write_film: WriteFilm, film: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        opened: list[Path] = []

        def opener(page: Path) -> bool:
            opened.append(page)
            return True

        monkeypatch.setattr("dramakit.review_page_cli.open_page", opener)

        status, out, _ = run_review("page", write_film())

        assert status == 0
        assert opened == [film / "review" / "index.html"]
        assert "not opened" not in out

    def test_no_open_never_calls_the_opener(
        self, run_page: RunPage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(page: Path) -> bool:
            raise AssertionError(f"opened {page}")

        monkeypatch.setattr("dramakit.review_page_cli.open_page", refuse)

        status, out, _ = run_page()

        assert status == 0
        assert out.rstrip().endswith("· not opened")

    def test_the_report_as_json(self, run_page: RunPage, film: Path) -> None:
        status, out, _ = run_page("--json")

        assert status == 0
        assert json.loads(out) == {
            "page": str(film / "review" / "index.html"),
            "opened": False,
            "shots": 4,
            "needs": 0,
            "changes": None,
        }

    def test_a_section_that_breaks_its_contract_is_not_written(
        self, run_page: RunPage, film: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = DramaSection({"section": "drama"}, shots=0, needs=0, changes=None)
        monkeypatch.setattr("dramakit.review_page_cli.drama_section", lambda given: broken)

        status, _, err = run_page()

        assert status == 1
        assert "the drama section breaks its contract at contract_version" in err
        assert not (film / "review" / "data").exists()

    def test_a_check_output_of_another_shape_is_refused(
        self, run_page: RunPage, tmp_path: Path
    ) -> None:
        check = tmp_path / "check.json"
        check.write_text("[]", encoding="utf-8")

        status, _, err = run_page("--check", check)

        assert status == 2
        assert "must hold the JSON object that `dramakit check --json` prints" in err


class TestViewerFindingsOnThePage:
    def test_the_findings_of_a_viewer_gate_are_needs_of_the_section(
        self, run_page: RunPage, read_section: ReadSection, tmp_path: Path
    ) -> None:
        rows = [
            {"rule": "VWR-001", "severity": "info", "message": "Viewer round: 1 of 2"},
            {"rule": "VWR-001", "severity": "warning", "message": "P02 missed"},
        ]
        findings = tmp_path / "viewer.findings.json"
        findings.write_text(json.dumps({"findings": rows}), encoding="utf-8")

        status, _, _ = run_page("--check", findings)

        needs = read_section()["needs"]
        assert status == 0
        assert [(each["level"], each["text"]) for each in needs] == [
            ("warning", "P02 missed"),
            ("note", "Viewer round: 1 of 2"),
        ]
