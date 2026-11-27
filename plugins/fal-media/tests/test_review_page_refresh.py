"""`falkit review-page --refresh` and the hook that runs it: the page follows the plan, keeps an
open gate, never opens a browser and never costs a call."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping

import pytest
from fal_page_docs import Film, PageRig
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.review_page_cli import rebuild
from falkit.review_page_io import ReviewFolder, run_refresh_hook


class TestRefreshCommand:
    def test_it_rebuilds_the_section_and_opens_nothing(self, page: PageRig, film: Film) -> None:
        page.write(film)

        result = page.run("--plan", str(film.plan_file), "--refresh")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert page.opened.pages == []
        assert "gate" not in film.section()

    def test_an_open_gate_stays_until_it_is_closed(self, page: PageRig, film: Film) -> None:
        page.write(film, "--gate", "fal-plan", "--asks", "Approve the plan")

        page.run("--plan", str(film.plan_file), "--refresh")
        assert film.section()["gate"] == {"id": "fal-plan", "asks": "Approve the plan"}

        page.run("--plan", str(film.plan_file), "--refresh", "--close-gate")
        assert "gate" not in film.section()

    @pytest.mark.parametrize("options", [("--gate", "g", "--asks", "x"), ("--message", "m.txt")])
    def test_it_takes_no_gate(self, page: PageRig, film: Film, options: tuple[str, ...]) -> None:
        result = page.run("--plan", str(film.plan_file), "--refresh", *options)

        assert result.status == EXIT_USAGE
        assert "--refresh writes no gate" in result.err
        assert not film.review.exists()

    def test_close_gate_needs_refresh(self, page: PageRig, film: Film) -> None:
        result = page.write(film, "--close-gate")

        assert result.status == EXIT_USAGE
        assert "--close-gate goes with --refresh" in result.err

    def test_every_write_leaves_the_entry_at_the_root_of_the_film(
        self, page: PageRig, film: Film
    ) -> None:
        page.write(film)

        assert (film.folder / "review.html").is_file()


def payload(film: Film) -> io.BytesIO:
    return io.BytesIO(json.dumps({"cwd": str(film.folder.parent), "tool_name": "Bash"}).encode())


class TestRefreshHook:
    @pytest.fixture
    def counted(self, page: PageRig, monkeypatch: pytest.MonkeyPatch) -> list[Mapping[str, object]]:
        monkeypatch.setattr("falkit.review_page_cli.ReviewPageCommand", lambda: page.command)
        return []

    def run_hook(self, film: Film, counted: list[Mapping[str, object]]) -> int:
        def counting(folder: ReviewFolder, args: Mapping[str, object]) -> None:
            counted.append(args)
            rebuild(folder, args)

        return run_refresh_hook("fal", counting, payload(film))

    def test_an_edited_plan_is_refreshed_once_and_an_identical_call_does_nothing(
        self, page: PageRig, film: Film, counted: list[Mapping[str, object]]
    ) -> None:
        page.write(film)
        assert self.run_hook(film, counted) == 0
        assert counted == []

        film.plan_file.write_text(film.plan_file.read_text(encoding="utf-8") + "\n")
        assert self.run_hook(film, counted) == 0
        assert self.run_hook(film, counted) == 0

        assert len(counted) == 1
        assert page.opened.pages == []

    def test_a_broken_plan_does_not_block_and_is_logged_once(
        self, page: PageRig, film: Film, counted: list[Mapping[str, object]]
    ) -> None:
        page.write(film)
        film.plan_file.write_text("{ not json", encoding="utf-8")

        assert self.run_hook(film, counted) == 0
        assert self.run_hook(film, counted) == 0

        assert len(counted) == 1
        log = (film.review / "refresh.log").read_text(encoding="utf-8")
        assert log.startswith("fal: ")
        assert len(log.splitlines()) == 1
