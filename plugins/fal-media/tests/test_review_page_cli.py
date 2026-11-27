"""`falkit review-page`: where the film is, what the run says, and what it leaves alone."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_cmd_docs import document_of
from fal_ledger_docs import NOON, PutRows
from fal_page_docs import (
    Film,
    Opened,
    PageRig,
    harbour_film,
    harbour_requests,
    page_command,
)
from fal_plan_docs import MakeFile, plan, plate, request, write_plan
from falkit.cli import build_parser, default_commands
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.config import plugin_version
from falkit.ledger import Ledger
from falkit.moments import ledger_time

DRAMA_SECTION = (
    b'window.REVIEW_DATA = window.REVIEW_DATA || {};\nwindow.REVIEW_DATA.drama = {"x": 1};\n'
)


def plan_without_a_film(make_file: MakeFile) -> Path:
    """A plan that does not say where its film is, beside a folder that could be the film."""
    loose = [
        {key: value for key, value in each.items() if key != "out"} for each in harbour_requests()
    ]
    return write_plan(make_file, plan(*loose), "loose/plan.json")


class TestWhichFilm:
    def test_the_film_of_the_plan_gets_the_page(self, page: PageRig, film: Film) -> None:
        result = page.run("--plan", str(film.plan_file), "--no-open")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert (film.review / "index.html").is_file()
        assert film.data_file.is_file()

    def test_a_plan_without_a_film_folder_and_no_film_option_is_refused_plainly(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        plan_file = plan_without_a_film(make_file)

        result = page.run("--plan", str(plan_file), "--no-open")

        assert result.status == EXIT_USAGE
        assert "--film" in result.err
        assert "film_folder" in result.err
        assert result.out == ""
        assert not (plan_file.parent / "review").exists()

    def test_the_film_option_names_the_film_when_the_plan_does_not(
        self, page: PageRig, make_file: MakeFile, tmp_path: Path
    ) -> None:
        plan_file = plan_without_a_film(make_file)
        film = tmp_path / "my film"
        film.mkdir()

        result = page.run("--plan", str(plan_file), "--film", str(film), "--no-open")

        assert result.status == EXIT_OK
        assert (film / "review" / "data" / "fal.js").is_file()
        assert not (plan_file.parent / "review").exists()

    def test_the_link_to_the_plan_counts_from_the_review_folder_of_that_film(
        self, page: PageRig, make_file: MakeFile, tmp_path: Path
    ) -> None:
        plan_file = plan_without_a_film(make_file)
        film = tmp_path / "film"
        film.mkdir()
        stand_in = Film(film / "drama" / "export" / "r1" / "plan.json")

        page.run("--plan", str(plan_file), "--film", str(film), "--no-open")

        plan_part = stand_in.section()["plan"]
        assert isinstance(plan_part, dict)
        assert plan_part["file"] == "../../loose/plan.json"

    def test_a_film_option_that_differs_from_the_plans_film_is_refused(
        self, page: PageRig, film: Film, tmp_path: Path
    ) -> None:
        other = tmp_path / "other film"
        other.mkdir()

        result = page.run("--plan", str(film.plan_file), "--film", str(other), "--no-open")

        assert result.status == EXIT_USAGE
        assert "not the film folder the plan names" in result.err
        assert not (other / "review").exists()
        assert not film.review.exists()

    def test_a_film_option_that_is_the_plans_film_is_accepted_however_it_is_spelled(
        self, page: PageRig, film: Film
    ) -> None:
        spelled = film.folder / "drama" / ".." / "."

        result = page.run("--plan", str(film.plan_file), "--film", str(spelled), "--no-open")

        assert (result.status, result.err) == (EXIT_OK, "")

    def test_a_film_folder_that_does_not_exist_is_not_made(
        self, page: PageRig, make_file: MakeFile, tmp_path: Path
    ) -> None:
        plan_file = plan_without_a_film(make_file)
        missing = tmp_path / "no such film"

        result = page.run("--plan", str(plan_file), "--film", str(missing), "--no-open")

        assert result.status == EXIT_USAGE
        assert "does not exist" in result.err
        assert not missing.exists()

    def test_a_plan_that_names_a_folder_that_is_not_there_is_refused(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        plan_file = write_plan(
            make_file,
            plan(*harbour_requests(), contract_version="0.2.0", film_folder="../nowhere"),
            "loose/plan.json",
        )

        result = page.run("--plan", str(plan_file), "--no-open")

        assert result.status == EXIT_USAGE
        assert "does not exist" in result.err

    def test_a_film_folder_written_as_an_absolute_path_in_the_plan_is_read_as_it_stands(
        self, page: PageRig, make_file: MakeFile, tmp_path: Path
    ) -> None:
        film = tmp_path / "away"
        film.mkdir()
        plan_file = write_plan(
            make_file,
            plan(*harbour_requests(), contract_version="0.2.0", film_folder=str(film)),
            "loose/plan.json",
        )

        result = page.run("--plan", str(plan_file), "--no-open")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert (film / "review" / "data" / "fal.js").is_file()


class TestTheGate:
    def test_the_gate_and_what_it_asks_are_written(self, page: PageRig, film: Film) -> None:
        page.write(film, "--gate", "takes-1", "--asks", "Approve the takes\n of act one.")

        assert film.section()["gate"] == {"id": "takes-1", "asks": "Approve the takes of act one."}

    def test_the_whole_gate_message_goes_onto_the_page(
        self, page: PageRig, film: Film, tmp_path: Path
    ) -> None:
        message = tmp_path / "fal-plan.txt"
        message.write_text("fal-plan - harbour\n\nWorst case: $9.60\n", encoding="utf-8")

        page.write(
            film, "--gate", "fal-plan", "--asks", "Approve the plan.", "--message", str(message)
        )

        assert film.section()["gate"] == {
            "id": "fal-plan",
            "asks": "Approve the plan.",
            "message": "fal-plan - harbour\n\nWorst case: $9.60",
        }

    def test_a_message_without_a_gate_is_refused(
        self, page: PageRig, film: Film, tmp_path: Path
    ) -> None:
        message = tmp_path / "fal-plan.txt"
        message.write_text("fal-plan", encoding="utf-8")

        result = page.write(film, "--message", str(message))

        assert result.status == EXIT_USAGE
        assert "--message goes with --gate and --asks" in result.err
        assert not film.data_file.exists()

    def test_without_a_gate_the_section_names_none(self, page: PageRig, film: Film) -> None:
        page.write(film)

        assert "gate" not in film.section()

    @pytest.mark.parametrize(
        "argv",
        [("--gate", "fal-plan"), ("--asks", "Approve."), ("--gate", "fal-plan", "--asks", "  ")],
    )
    def test_a_gate_goes_with_what_it_asks(
        self, page: PageRig, film: Film, argv: tuple[str, ...]
    ) -> None:
        result = page.write(film, *argv)

        assert result.status == EXIT_USAGE
        assert "--gate and --asks go together" in result.err
        assert not film.data_file.exists()


class TestTheSketchPlan:
    def test_a_plan_that_writes_into_the_review_folder_never_replaces_the_takes(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        sketches = harbour_film(
            make_file, [plate(id=shot, out="review/sketches") for shot in ("s01", "s02")]
        )

        result = page.write(sketches)

        assert result.status == EXIT_USAGE
        assert "writes s01, s02 into" in result.err
        assert "`dramakit review page`" in result.err
        assert not sketches.data_file.exists()

    def test_a_plan_of_takes_beside_the_review_folder_is_taken(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        takes = harbour_film(make_file, [plate(id="s01", out="reviewed/plates")])

        assert page.write(takes).status == EXIT_OK


class TestUnreadableInput:
    def test_a_missing_plan_is_a_usage_error(self, page: PageRig, tmp_path: Path) -> None:
        result = page.run("--plan", str(tmp_path / "plan.json"), "--no-open")

        assert result.status == EXIT_USAGE
        assert "not found" in result.err

    def test_a_plan_that_is_not_json_is_a_usage_error(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        plan_file = make_file("film/plan.json", "{not json")

        result = page.run("--plan", str(plan_file), "--no-open")

        assert result.status == EXIT_USAGE
        assert "not valid JSON" in result.err

    def test_a_plan_that_breaks_its_contract_is_a_usage_error(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        plan_file = write_plan(make_file, {"plan_id": "x"}, "film/plan.json")

        result = page.run("--plan", str(plan_file), "--no-open")

        assert result.status == EXIT_USAGE
        assert "plan" in result.err

    def test_nothing_is_written_or_opened_for_input_that_cannot_be_read(
        self, page: PageRig, opened: Opened, make_file: MakeFile
    ) -> None:
        plan_file = make_file("film/plan.json", "{not json")

        page.run("--plan", str(plan_file))

        assert opened.pages == []
        assert not (plan_file.parent / "review").exists()


class TestProblemsThatStopTheDocument:
    @pytest.fixture
    def untidy(self, make_file: MakeFile, put_rows: PutRows) -> Film:
        """A film whose plan links two shots by ids the page cannot use as keys, both called."""
        requests = [
            request(id="s01", out="media/takes/s01", links={"shot_id": "shot one"}),
            request(id="s02", out="media/takes/s02", links={"shot_id": "shot/two"}),
        ]
        film = harbour_film(make_file, requests)
        put_rows(*film.call("s01", 1, minute=1).rows(), *film.call("s02", 1, minute=2).rows())
        return film

    def test_every_problem_is_listed_and_the_run_fails(self, page: PageRig, untidy: Film) -> None:
        result = page.write(untidy)

        assert result.status == EXIT_FAILED
        assert result.out == ""
        lines = [line for line in result.err.splitlines() if line.startswith("  ")]
        assert len(lines) == 2
        assert ("s01 t1" in lines[0], "shot one" in lines[0]) == (True, True)
        assert ("s02 t1" in lines[1], "shot/two" in lines[1]) == (True, True)

    def test_the_json_report_carries_the_problems_instead(
        self, page: PageRig, untidy: Film
    ) -> None:
        result = page.write(untidy, "--json")

        assert result.status == EXIT_FAILED
        shown = document_of(result)
        assert shown["written"] is False
        problems = shown["problems"]
        assert isinstance(problems, list)
        assert len(problems) == 2

    def test_no_file_is_written_and_no_page_is_opened(
        self, page: PageRig, opened: Opened, untidy: Film
    ) -> None:
        page.run("--plan", str(untidy.plan_file))

        assert not untidy.review.exists()
        assert opened.pages == []

    def test_a_plan_id_the_page_cannot_use_as_a_key_is_a_problem(
        self, page: PageRig, make_file: MakeFile
    ) -> None:
        film = harbour_film(make_file, plan_id="my plan")

        result = page.write(film)

        assert result.status == EXIT_FAILED
        assert "plan id" in result.err
        assert not film.review.exists()

    def test_a_review_folder_that_cannot_be_written_is_a_failure_with_its_reason(
        self, page: PageRig, film: Film
    ) -> None:
        film.review.write_text("a file where the folder should be")

        result = page.write(film)

        assert result.status == EXIT_FAILED
        assert "cannot be written" in result.err


class TestOpeningThePage:
    def test_the_page_is_opened_once_unless_told_not_to(
        self, page: PageRig, opened: Opened, film: Film
    ) -> None:
        page.run("--plan", str(film.plan_file))

        assert opened.pages == [film.review / "index.html"]

    def test_no_open_never_calls_the_opener(
        self, page: PageRig, opened: Opened, film: Film
    ) -> None:
        page.run("--plan", str(film.plan_file), "--no-open")

        assert opened.pages == []

    def test_an_opener_that_finds_no_browser_is_a_note_and_not_a_failure(
        self, ledger: Ledger, film: Film
    ) -> None:
        nothing = Opened(works=False)

        result = PageRig(page_command(ledger, nothing), nothing).run("--plan", str(film.plan_file))

        assert result.status == EXIT_OK
        assert "nothing could open the page" in result.err
        assert str(film.review / "index.html") in result.err


class TestWhatTheRunSays:
    def test_one_line_names_the_page_and_counts_what_it_holds(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1, minute=1).rows(), *film.call("s01", 2, minute=2).rows())
        put_rows(*film.call("s02", 1, minute=3).rows())

        result = page.write(film)

        assert result.out == (
            f"{film.review / 'index.html'}: the fal section holds 3 attempts of 2 requests, "
            "2 chosen, 0 needs\n"
        )

    def test_singular_counts_read_as_singular(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        result = page.write(film)

        assert "1 attempt of 1 request, 1 chosen, 0 needs" in result.out

    def test_the_json_report_has_the_counts_and_the_needs(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())
        (film.folder / "media/takes/s01/s01-t1.mp4").unlink()

        shown = document_of(page.write(film, "--json"))

        assert shown["written"] is True
        assert shown["page"] == str(film.review / "index.html")
        assert (shown["attempts"], shown["steps"], shown["chosen"]) == (1, 1, 1)
        assert shown["opened"] is None
        needs = shown["needs"]
        assert isinstance(needs, list)
        assert [need["level"] for need in needs] == ["error"]

    def test_the_json_report_says_whether_the_page_was_opened(
        self, page: PageRig, film: Film
    ) -> None:
        shown = document_of(page.run("--plan", str(film.plan_file), "--json"))

        assert shown["opened"] is True


class TestTheDocumentItself:
    def test_the_time_and_the_writer_are_the_clock_and_the_plugin_version(
        self, page: PageRig, film: Film
    ) -> None:
        page.write(film)

        section = film.section()
        assert section["written_at"] == ledger_time(NOON)
        assert section["writer"] == f"falkit {plugin_version()}"
        assert section["section"] == "fal"

    def test_the_data_file_reads_back_as_the_document_the_page_expects(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())

        page.write(film)

        script = film.data_file.read_text(encoding="utf-8")
        body = script.split("window.REVIEW_DATA.fal = ", 1)[1].removesuffix(";\n")
        assert json.loads(body) == film.section()
        assert script.startswith("window.REVIEW_DATA = window.REVIEW_DATA || {};\n")

    def test_a_second_run_replaces_the_fal_data_and_leaves_the_drama_data_alone(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        drama = film.review / "data" / "drama.js"
        drama.parent.mkdir(parents=True)
        drama.write_bytes(DRAMA_SECTION)
        put_rows(*film.call("s01", 1, minute=1).rows())
        page.write(film)
        first = film.data_file.read_bytes()
        put_rows(*film.call("s02", 1, minute=2).rows())

        page.write(film)

        assert film.data_file.read_bytes() != first
        assert [each["step"] for each in film.attempts()] == ["s01", "s02"]
        assert drama.read_bytes() == DRAMA_SECTION

    def test_a_run_with_nothing_new_writes_the_same_bytes(
        self, page: PageRig, film: Film, put_rows: PutRows
    ) -> None:
        put_rows(*film.call("s01", 1).rows())
        page.write(film)
        first = film.data_file.read_bytes()

        page.write(film)

        assert film.data_file.read_bytes() == first

    def test_the_run_only_reads_the_ledger(
        self, page: PageRig, film: Film, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*film.call("s01", 1).rows())
        before = ledger.path.read_bytes()

        page.write(film)

        assert ledger.path.read_bytes() == before

    def test_the_page_is_the_one_the_plugin_carries(self, page: PageRig, film: Film) -> None:
        page.write(film)

        carried = Path(__file__).resolve().parents[1] / "data" / "review-page" / "index.html"
        assert (film.review / "index.html").read_bytes() == carried.read_bytes()


class TestTheCommandIsRegistered:
    def test_review_page_is_a_command_beside_review(self) -> None:
        parser = build_parser(default_commands())

        shown = parser.parse_args(["review-page", "--plan", "plan.json", "--no-open", "--json"])
        reviewed = parser.parse_args(["review", "toolu_1", "--file", "a.png", "--verdict", "pass"])

        assert (shown.command, shown.no_open, shown.json) == ("review-page", True, True)
        assert reviewed.command == "review"
        assert reviewed.call == "toolu_1"

    def test_the_plan_is_required(self) -> None:
        parser = build_parser(default_commands())

        with pytest.raises(SystemExit) as stopped:
            parser.parse_args(["review-page"])

        assert stopped.value.code == EXIT_USAGE
