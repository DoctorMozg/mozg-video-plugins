"""dvr-review-page: what it writes into review/, what it refuses and how it says so."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from conform_model_docs import picture_file, sound_file
from dvrkit.optional import install_text
from dvrkit.paths import DATA_DIR
from dvrkit.plugin_info import writer_name
from dvrkit.review_page_cli import PROG, Effects, build_parser, execute, main
from dvrkit.review_page_io import BUNDLED_PAGE, CONTRACT_VERSION
from dvrkit.review_page_validate import check_section
from manifest_docs import shot
from review_page_docs import (
    NOW,
    WRITER,
    Film,
    make_film,
    plan_for,
    qc_report,
    ready,
    write_json,
    write_plan,
    write_render,
)

SCHEMA = DATA_DIR / "contracts" / "review-page.schema.json"


@dataclass
class Opener:
    """Stands in for the browser: remembers the pages it was asked to open."""

    works: bool = True
    pages: list[Path] = field(default_factory=list)

    def __call__(self, page: Path) -> bool:
        self.pages.append(page)
        return self.works


@dataclass(frozen=True)
class Outcome:
    code: int
    out: str
    err: str

    def warnings(self) -> list[str]:
        return [line for line in self.err.splitlines() if "warning" in line]


Run = Callable[..., Outcome]


@pytest.fixture
def opener() -> Opener:
    return Opener()


@pytest.fixture
def run(opener: Opener) -> Run:
    """Runs the command with the clock and the writer fixed and the browser replaced."""

    def go(*argv: str, now: float = NOW) -> Outcome:
        out, err = io.StringIO(), io.StringIO()
        effects = Effects(lambda: now, opener, WRITER)
        code = execute(build_parser().parse_args(argv), effects, out, err)
        return Outcome(code, out.getvalue(), err.getvalue())

    return go


def with_manifest(film: Film, *extra: str) -> list[str]:
    return ["--manifest", str(film.manifest), *extra]


class TestWritingThePage:
    def test_it_writes_the_data_file_and_the_page_and_says_where_with_the_counts(
        self, review_film: Film, run: Run
    ) -> None:
        result = run(*with_manifest(review_film, "--no-open"))

        assert result.code == 0
        assert (review_film.review / "data" / "resolve.js").is_file()
        assert (review_film.review / "index.html").read_bytes() == BUNDLED_PAGE.read_bytes()
        assert result.out == (
            f"{str(review_film.review / 'index.html')!r} written: "
            "1 track, 1 clip, 1 gap, 0 QC rows, 1 need\n"
        )
        assert result.err == ""

    def test_the_document_carries_the_contract_version_the_writer_and_the_time(
        self, review_film: Film, run: Run
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))

        document = review_film.section()
        assert document["contract_version"] == CONTRACT_VERSION
        assert document["section"] == "resolve"
        assert document["written_at"] == "2027-01-15T08:00:00Z"
        assert document["writer"] == WRITER

    def test_the_real_writer_is_this_tool_and_the_version_of_the_plugin(self) -> None:
        effects = Effects.system()

        assert effects.writer == writer_name()
        assert effects.writer is not None
        assert effects.writer.startswith("dvrkit ")

    def test_the_contract_version_it_writes_is_the_one_the_schema_pins(self) -> None:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

        assert schema["properties"]["contract_version"]["const"] == CONTRACT_VERSION

    def test_the_data_file_holds_the_section_as_json_and_fits_the_schema(
        self, review_film: Film, run: Run
    ) -> None:
        film = review_film
        render = write_render(film)
        plan_file = write_plan(film, plan_for(film))
        qc = write_json(
            film.folder / "delivery" / "cut_qc.json", qc_report(render, {"gop": "fail"})
        )

        run(
            *with_manifest(film, "--conform-plan", str(plan_file)),
            "--render",
            str(render),
            "--qc",
            str(qc),
            "--no-open",
        )

        check = check_section(film.section())
        assert check.problems == ()

    def test_every_file_it_links_is_relative_to_review_with_forward_slashes(
        self, review_film: Film, run: Run
    ) -> None:
        film = review_film
        render = write_render(film)
        plan_file = write_plan(film, plan_for(film))
        qc = write_json(film.folder / "delivery" / "cut_qc.json", qc_report(render))

        run(
            *with_manifest(film, "--conform-plan", str(plan_file)),
            "--render",
            str(render),
            "--qc",
            str(qc),
            "--no-open",
        )

        document = film.section()
        links = [document["render"]["file"]] + [
            clip["file"]
            for track in document["timeline"]["tracks"]
            for clip in track["clips"]
            if "file" in clip
        ]
        assert links
        for link in links:
            assert not link.startswith("/")
            assert "\\" not in link
            assert (film.review / link).resolve().is_file()

    def test_a_file_reached_through_a_link_is_linked_by_its_real_place(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        shortcut = tmp_path / "shortcut"
        shortcut.symlink_to(review_film.folder)
        by_link = (
            picture_file(path=str(shortcut / "media" / "s01.mov")),
            sound_file(path=str(shortcut / "media" / "bed.wav")),
        )
        plan_file = write_plan(review_film, plan_for(review_film, media=by_link))

        run(*with_manifest(review_film, "--conform-plan", str(plan_file), "--no-open"))

        tracks = review_film.section()["timeline"]["tracks"]
        assert tracks[0]["clips"][0]["file"] == "../media/s01.mov"

    def test_a_film_given_through_a_link_is_the_film_the_manifest_names(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        shortcut = tmp_path / "shortcut"
        shortcut.symlink_to(review_film.folder)

        result = run(*with_manifest(review_film, "--film", str(shortcut), "--no-open"))

        assert result.code == 0
        assert (review_film.review / "data" / "resolve.js").is_file()

    def test_a_second_run_replaces_the_resolve_data_and_leaves_the_other_sections_alone(
        self, review_film: Film, run: Run
    ) -> None:
        data = review_film.review / "data"
        data.mkdir(parents=True)
        (data / "drama.js").write_text("window.REVIEW_DATA.drama = {};\n", encoding="utf-8")
        run(*with_manifest(review_film, "--no-open"))
        first = review_film.data_text()

        run(*with_manifest(review_film, "--no-open"), now=NOW + 60)

        assert review_film.section()["written_at"] == "2027-01-15T08:01:00Z"
        assert review_film.data_text() != first
        assert (data / "drama.js").read_text(encoding="utf-8") == "window.REVIEW_DATA.drama = {};\n"
        assert sorted(path.name for path in data.iterdir()) == ["drama.js", "resolve.js"]

    def test_with_json_the_result_is_a_document_with_the_page_and_the_counts(
        self, review_film: Film, run: Run
    ) -> None:
        result = run(*with_manifest(review_film, "--no-open", "--json"))

        report = json.loads(result.out)
        assert report["written"] is True
        assert report["page"] == str(review_film.review / "index.html")
        assert report["counts"] == {"tracks": 1, "clips": 1, "gaps": 1, "qc_rows": 0, "needs": 1}
        assert report["needs"][0]["shot"] == "s02"


GATE_REFUSAL = "--gate and --asks go together: the gate and what it asks to approve"


class TestGate:
    def test_the_gate_is_written_right_after_the_writer(self, review_film: Film, run: Run) -> None:
        result = run(
            *with_manifest(review_film, "--gate", "conform", "--asks", "the cut before the build"),
            "--no-open",
        )

        document = review_film.section()
        assert result.code == 0
        assert list(document)[:5] == [
            "contract_version",
            "section",
            "written_at",
            "writer",
            "gate",
        ]
        assert document["gate"] == {"id": "conform", "asks": "the cut before the build"}

    def test_a_section_with_a_gate_still_fits_the_schema(self, review_film: Film, run: Run) -> None:
        run(*with_manifest(review_film, "--gate", "render", "--asks", "the master"), "--no-open")

        assert check_section(review_film.section()).problems == ()

    def test_without_the_options_the_section_has_no_gate_key(
        self, review_film: Film, run: Run
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))

        assert "gate" not in review_film.section()

    def test_what_the_gate_asks_is_folded_to_one_line(self, review_film: Film, run: Run) -> None:
        run(
            *with_manifest(review_film, "--gate", "conform", "--asks", "the cut,\n  then build"),
            "--no-open",
        )

        assert review_film.section()["gate"] == {"id": "conform", "asks": "the cut, then build"}

    def test_a_gate_that_is_no_plain_name_is_refused(self, review_film: Film, run: Run) -> None:
        result = run(*with_manifest(review_film, "--gate", " conform", "--asks", "the cut"))

        assert result.code == 2
        assert "a gate is a plain name" in result.err
        assert not review_film.review.exists()

    def test_the_whole_gate_message_goes_onto_the_page(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        message = tmp_path / "render.txt"
        message.write_text("render - harbour\n\nQC: 6 ok, 1 warning\n", encoding="utf-8")

        run(
            *with_manifest(review_film, "--gate", "render", "--asks", "the master"),
            "--message",
            str(message),
            "--no-open",
        )

        assert review_film.section()["gate"] == {
            "id": "render",
            "asks": "the master",
            "message": "render - harbour\n\nQC: 6 ok, 1 warning",
        }

    def test_a_message_without_a_gate_is_refused(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        message = tmp_path / "render.txt"
        message.write_text("render", encoding="utf-8")

        result = run(*with_manifest(review_film, "--message", str(message)), "--no-open")

        assert result.code == 2
        assert "--message goes with --gate and --asks" in result.err
        assert not review_film.review.exists()

    def test_the_json_report_names_the_gate(self, review_film: Film, run: Run) -> None:
        result = run(
            *with_manifest(review_film, "--gate", "render", "--asks", "the master", "--json"),
            "--no-open",
        )

        assert json.loads(result.out)["gate"] == {"id": "render", "asks": "the master"}

    @pytest.mark.parametrize(
        "options",
        [
            ["--gate", "conform"],
            ["--asks", "the cut"],
            ["--gate", "conform", "--asks", "   "],
            ["--gate", "  ", "--asks", "the cut"],
            ["--gate", "conform", "--asks", ""],
        ],
        ids=["gate only", "asks only", "blank asks", "blank gate", "empty asks"],
    )
    def test_one_without_the_other_is_refused_and_nothing_is_written(
        self, review_film: Film, run: Run, opener: Opener, options: list[str]
    ) -> None:
        result = run(*with_manifest(review_film, *options), "--no-open")

        assert result.code == 2
        assert result.err == f"{PROG}: {GATE_REFUSAL}\n"
        assert not review_film.review.exists()
        assert opener.pages == []


class TestBrowser:
    def test_the_page_is_opened_once_unless_told_not_to(
        self, review_film: Film, run: Run, opener: Opener
    ) -> None:
        run(*with_manifest(review_film))

        assert opener.pages == [review_film.review / "index.html"]

    def test_no_open_never_calls_the_opener(
        self, review_film: Film, run: Run, opener: Opener
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))

        assert opener.pages == []

    def test_a_browser_that_cannot_be_started_is_a_note_and_not_a_failure(
        self, review_film: Film, run: Run, opener: Opener
    ) -> None:
        opener.works = False

        result = run(*with_manifest(review_film))

        assert result.code == 0
        assert "could not be opened" in result.err
        assert (review_film.review / "data" / "resolve.js").is_file()

    def test_a_page_that_was_not_written_is_not_opened(
        self, tmp_path: Path, run: Run, opener: Opener
    ) -> None:
        film = make_film(tmp_path, [ready("bad id", 1)])

        result = run(*with_manifest(film))

        assert result.code == 1
        assert opener.pages == []


class TestFilmFolder:
    def test_a_manifest_that_names_no_film_and_no_film_option_is_refused(
        self, review_film: Film, run: Run
    ) -> None:
        document = json.loads(review_film.manifest.read_text(encoding="utf-8"))
        del document["film_folder"]
        write_json(review_film.manifest, document)

        result = run(*with_manifest(review_film, "--no-open"))

        assert result.code == 2
        assert "names no film_folder" in result.err
        assert not review_film.review.exists()

    def test_the_film_option_stands_in_when_the_manifest_names_none(
        self, review_film: Film, run: Run
    ) -> None:
        document = json.loads(review_film.manifest.read_text(encoding="utf-8"))
        del document["film_folder"]
        write_json(review_film.manifest, document)

        result = run(*with_manifest(review_film, "--film", str(review_film.folder), "--no-open"))

        assert result.code == 0
        assert (review_film.review / "data" / "resolve.js").is_file()

    def test_a_film_option_that_differs_from_the_manifests_folder_is_refused(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        other = tmp_path / "Other"
        other.mkdir()

        result = run(*with_manifest(review_film, "--film", str(other), "--no-open"))

        assert result.code == 2
        assert "is not the one that the manifest" in result.err
        assert not (other / "review").exists()
        assert not review_film.review.exists()

    def test_a_film_folder_that_is_not_there_is_refused(
        self, review_film: Film, run: Run, tmp_path: Path
    ) -> None:
        result = run(*with_manifest(review_film, "--film", str(tmp_path / "Gone"), "--no-open"))

        assert result.code == 2
        assert "does not exist" in result.err


class TestInputsThatCannotBeUsed:
    @pytest.mark.parametrize(
        ("given", "missing"), [("--render", "--qc"), ("--qc", "--render")], ids=["render", "qc"]
    )
    def test_a_render_and_its_qc_report_go_together(
        self, review_film: Film, run: Run, given: str, missing: str
    ) -> None:
        render = write_render(review_film)

        result = run(*with_manifest(review_film, given, str(render), "--no-open"))

        assert result.code == 2
        assert f"{given} needs {missing}" in result.err
        assert not review_film.review.exists()

    def test_a_manifest_that_is_not_there_is_refused_and_named(
        self, review_film: Film, run: Run
    ) -> None:
        result = run(
            "--manifest", str(review_film.folder / "gone.json"), "--film", str(review_film.folder)
        )

        assert result.code == 2
        assert "gone.json" in result.err

    def test_a_manifest_that_is_no_json_is_refused(self, review_film: Film, run: Run) -> None:
        review_film.manifest.write_text("not json", encoding="utf-8")

        result = run(*with_manifest(review_film, "--film", str(review_film.folder), "--no-open"))

        assert result.code == 2
        assert result.err.startswith(f"{PROG}: ")
        assert not review_film.review.exists()

    def test_a_plan_that_is_no_json_is_refused(self, review_film: Film, run: Run) -> None:
        plan = review_film.folder / "resolve" / "conform_plan.json"
        plan.parent.mkdir()
        plan.write_text("{not json", encoding="utf-8")

        result = run(*with_manifest(review_film, "--conform-plan", str(plan), "--no-open"))

        assert result.code == 2
        assert "conform_plan.json" in result.err
        assert not review_film.review.exists()

    def test_a_plan_of_another_manifest_is_refused_with_both_ids(
        self, review_film: Film, run: Run
    ) -> None:
        plan = plan_for(review_film)
        document = json.loads(plan.to_json())
        document["manifest"]["manifest_id"] = "other"
        plan_file = write_json(review_film.folder / "resolve" / "conform_plan.json", document)

        result = run(*with_manifest(review_film, "--conform-plan", str(plan_file), "--no-open"))

        assert result.code == 2
        assert "'other'" in result.err
        assert "'demo'" in result.err

    def test_a_qc_report_that_is_no_platform_report_is_refused_and_the_right_one_named(
        self, review_film: Film, run: Run
    ) -> None:
        render = write_render(review_film)
        qc = write_json(review_film.folder / "delivery" / "cut_qc.json", {"ok": True})

        result = run(
            *with_manifest(review_film, "--render", str(render), "--qc", str(qc), "--no-open")
        )

        assert result.code == 2
        assert "dvr-deliver --platform ID --json" in result.err
        assert not review_film.review.exists()


class TestMissingRender:
    def test_the_section_has_no_render_and_a_need_says_the_file_is_missing(
        self, review_film: Film, run: Run
    ) -> None:
        render = write_render(review_film)
        qc = write_json(review_film.folder / "delivery" / "cut_qc.json", qc_report(render))
        render.unlink()

        result = run(
            *with_manifest(review_film, "--render", str(render), "--qc", str(qc), "--no-open")
        )

        document = review_film.section()
        assert result.code == 0
        assert "render" not in document
        assert any("cut.mp4 is missing" in need["text"] for need in document["needs"])


class TestSchemaCheck:
    def test_a_section_that_does_not_fit_is_not_written_and_each_problem_is_listed(
        self, tmp_path: Path, run: Run
    ) -> None:
        # The manifest is not checked here, so a shot id the page cannot take reaches the schema.
        film = make_film(tmp_path, [ready("bad id", 1), shot("also bad", 2)])

        result = run(*with_manifest(film, "--no-open"))

        assert result.code == 1
        assert not film.review.exists()
        lines = result.err.splitlines()
        assert "nothing was written" in lines[0]
        assert any(line.startswith("  /timeline/tracks/0/clips/0/shot: ") for line in lines)
        assert any(line.startswith("  /needs/0/shot: ") for line in lines)

    def test_with_json_the_problems_are_in_the_report_too(self, tmp_path: Path, run: Run) -> None:
        film = make_film(tmp_path, [ready("bad id", 1)])

        result = run(*with_manifest(film, "--no-open", "--json"))

        report = json.loads(result.out)
        assert result.code == 1
        assert report["written"] is False
        assert report["problems"]

    def test_without_jsonschema_nothing_is_written_and_the_install_line_is_given(
        self, review_film: Film, run: Run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "jsonschema", None)

        result = run(*with_manifest(review_film, "--no-open"))

        assert result.code == 2
        assert not (review_film.review / "data" / "resolve.js").exists()
        assert f"install it with: {install_text('jsonschema')}" in result.err

    def test_a_page_that_fits_the_schema_gives_no_warning(
        self, review_film: Film, run: Run
    ) -> None:
        assert run(*with_manifest(review_film, "--no-open")).warnings() == []

    def test_the_schema_check_finds_a_wrong_contract_version_at_the_root(
        self, review_film: Film, run: Run
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))
        document: dict[str, Any] = review_film.section()
        document["contract_version"] = "9.9.9"

        check = check_section(document)

        assert [problem.split(":")[0] for problem in check.problems] == ["/contract_version"]


class TestCommandLine:
    def test_help_starts_with_the_usage_line_of_the_command(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(["--help"])

        assert stopped.value.code == 0
        assert capsys.readouterr().out.startswith("usage: dvr-review-page ")

    def test_an_unknown_option_ends_the_run_with_status_2(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(["--manifest", "m.json", "--frobnicate"])

        assert stopped.value.code == 2
        assert "unrecognized arguments" in capsys.readouterr().err

    def test_the_manifest_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stopped:
            main([])

        assert stopped.value.code == 2
        assert "--manifest" in capsys.readouterr().err

    def test_main_writes_the_page_and_returns_the_status(
        self, review_film: Film, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["--manifest", str(review_film.manifest), "--no-open"])

        assert code == 0
        assert "written" in capsys.readouterr().out
        assert review_film.section()["writer"] == writer_name()
