"""`dvr-review-page --refresh` and the hook that runs it: the page follows the manifest, keeps an
open gate and never opens a browser."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping

import pytest
from dvrkit.review_page_cli import rebuild
from dvrkit.review_page_io import ReviewFolder, run_refresh_hook
from review_page_docs import Film
from test_review_page_cli import Opener, Run, with_manifest
from test_review_page_cli import opener as opener  # the fixture
from test_review_page_cli import run as run  # the fixture

LATER = 1_800_000_000.0


class TestRefreshCommand:
    def test_it_rebuilds_the_section_and_opens_nothing(
        self, review_film: Film, run: Run, opener: Opener
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))

        result = run(*with_manifest(review_film, "--refresh"), now=LATER)

        assert (result.code, result.err) == (0, "")
        assert opener.pages == []
        assert "gate" not in review_film.section()

    def test_an_open_gate_stays_until_it_is_closed(self, review_film: Film, run: Run) -> None:
        run(*with_manifest(review_film, "--gate", "conform", "--asks", "the cut", "--no-open"))

        run(*with_manifest(review_film, "--refresh"), now=LATER)
        assert review_film.section()["gate"] == {"id": "conform", "asks": "the cut"}

        run(*with_manifest(review_film, "--refresh", "--close-gate"), now=LATER)
        assert "gate" not in review_film.section()

    def test_it_takes_no_gate(self, review_film: Film, run: Run) -> None:
        result = run(*with_manifest(review_film, "--refresh", "--gate", "g", "--asks", "x"))

        assert result.code == 2
        assert "--refresh writes no gate" in result.err
        assert not review_film.review.exists()

    def test_close_gate_needs_refresh(self, review_film: Film, run: Run) -> None:
        result = run(*with_manifest(review_film, "--close-gate"))

        assert result.code == 2
        assert "--close-gate goes with --refresh" in result.err

    def test_every_write_leaves_the_entry_at_the_root_of_the_film(
        self, review_film: Film, run: Run
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))

        assert (review_film.folder / "review.html").is_file()


class TestRefreshHook:
    @pytest.fixture
    def counted(self) -> list[Mapping[str, object]]:
        return []

    def run_hook(self, film: Film, counted: list[Mapping[str, object]]) -> int:
        def counting(folder: ReviewFolder, args: Mapping[str, object]) -> None:
            counted.append(args)
            rebuild(folder, args)

        payload = json.dumps({"cwd": str(film.folder.parent), "tool_name": "Bash"}).encode()
        return run_refresh_hook("resolve", counting, io.BytesIO(payload))

    def test_an_edited_manifest_is_refreshed_once_and_an_identical_call_does_nothing(
        self, review_film: Film, run: Run, counted: list[Mapping[str, object]]
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))
        assert self.run_hook(review_film, counted) == 0
        assert counted == []

        text = review_film.manifest.read_text(encoding="utf-8")
        review_film.manifest.write_text(text + "\n", encoding="utf-8")
        assert self.run_hook(review_film, counted) == 0
        assert self.run_hook(review_film, counted) == 0

        assert len(counted) == 1

    def test_a_broken_manifest_does_not_block_and_is_logged_once(
        self, review_film: Film, run: Run, counted: list[Mapping[str, object]]
    ) -> None:
        run(*with_manifest(review_film, "--no-open"))
        review_film.manifest.write_text("{ not json", encoding="utf-8")

        assert self.run_hook(review_film, counted) == 0
        assert self.run_hook(review_film, counted) == 0

        assert len(counted) == 1
        log = (review_film.review / "refresh.log").read_text(encoding="utf-8")
        assert log.startswith("resolve: ")
        assert len(log.splitlines()) == 1
