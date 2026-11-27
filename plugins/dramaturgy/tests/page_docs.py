"""Setup for the tests of `dramakit review page`: a film whose package names it, a run of the
command, and the drama section read back the way the page reads it."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fixtures_package import WritePackage
from jsonschema import Draft202012Validator
from review_cli_docs import NOW, Run

FILM = "HarbourMorning"
SCHEMA = Path(__file__).resolve().parents[1] / "data" / "contracts" / "review-page.schema.json"

Section = dict[str, Any]
WriteFilm = Callable[..., Path]
RunPage = Callable[..., tuple[int, str, str]]
ReadSection = Callable[[], Section]


@pytest.fixture
def film(tmp_path: Path) -> Path:
    return tmp_path / FILM


@pytest.fixture
def write_film(write_package: WritePackage) -> WriteFilm:
    """The harbour package with edits (see `make_document`), its brief naming the film folder."""

    def write(edits: Mapping[str, object] | None = None) -> Path:
        return write_package({"brief.film_folder": FILM, **(edits or {})})

    return write


@pytest.fixture
def run_page(run_review: Run, write_film: WriteFilm) -> RunPage:
    """Runs `dramakit review page --no-open` on the package given, else on a fresh harbour film
    with `edits`; the status, stdout and stderr."""

    def run(
        *argv: str | Path,
        package: Path | None = None,
        edits: Mapping[str, object] | None = None,
        now: datetime = NOW,
    ) -> tuple[int, str, str]:
        target = package or write_film(edits)
        return run_review("page", target, "--no-open", *argv, now=now)

    return run


@pytest.fixture
def read_section(film: Path) -> ReadSection:
    def read() -> Section:
        head, _, body = (film / "review" / "data" / "drama.js").read_text("utf-8").partition("\n")
        assert head == "window.REVIEW_DATA = window.REVIEW_DATA || {};"
        prefix = "window.REVIEW_DATA.drama = "
        assert body.startswith(prefix)
        assert body.endswith(";\n")
        section: Section = json.loads(body[len(prefix) : -2])
        return section

    return read


@pytest.fixture(scope="session")
def page_validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(SCHEMA.read_text("utf-8")))


def shot_of(section: Section, shot_id: str) -> Section:
    found: list[Section] = [shot for shot in section["shots"] if shot["id"] == shot_id]
    [shot] = found
    return shot
