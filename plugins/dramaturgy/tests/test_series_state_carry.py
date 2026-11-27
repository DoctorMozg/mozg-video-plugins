"""A state with a plate at the close of its episode: a serial series carries it to the next episode,
a standalone one keeps its plate in the library and starts the next episode in the initial state."""

from __future__ import annotations

import io
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK
from dramakit.package import StoryTime
from dramakit.series_canon import CanonIndex
from fixtures_package import MakeDocument, WritePackage
from series_docs import WriteSeries, typed
from series_docs import write_series as write_series  # the fixture
from test_series_close import (
    before_e02_closed,
    close,
    e02_edits,
    read,
    release,
    run,
)

PLATE_FILE = "plates/noor-oilskin.png"
STATE_PLATE: Json = {
    "id": "noor-oilskin-plate",
    "kind": "character reference",
    "subject_id": "noor",
    "depends_on": ["harbour-plate"],
    "source": "user",
    "generated": True,
    "file": PLATE_FILE,
    "brief": "Noor, the sheet edited for one change only: Bo's yellow oilskin over her torn coat.",
}
NOW = datetime(2026, 11, 9, 9, 0, tzinfo=UTC)
LIBRARY_ID = "noor-oilskin-full"


def with_plate(edits: Json) -> Json:
    delta = {**edits["series_delta"]}
    delta["states_started"] = [{**delta["states_started"][0], "plate": STATE_PLATE["id"]}]
    return {**edits, "series_delta": delta, "assets": lambda old: [*old, STATE_PLATE]}


def make_package(bible_path: Path, folder: str, edits: Json, make_document: MakeDocument) -> Path:
    path = bible_path.parents[1] / "episodes" / folder / "drama" / "package.json"
    path.parent.mkdir(parents=True)
    document = make_document(edits)
    script = document["script"]["file"]
    shipped = Path(__file__).resolve().parents[3] / "contracts" / "production-package" / "examples"
    (path.parent / script).write_text((shipped / script).read_text(encoding="utf-8"))
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def e03_edits(bible_path: Path, package_path: Path) -> Json:
    link = {
        "series_id": "last-ferry",
        "episode": 3,
        "bible": Path(os.path.relpath(bible_path, package_path.parent)).as_posix(),
        "story_time": {"start": {"day": 3}, "end": {"day": 3}},
        "bible_sha": "0" * 64,
    }
    return {"brief.series": link}


@pytest.fixture
def continuity() -> str:
    return "serial"


BOTH = pytest.mark.parametrize("continuity", ["serial", "standalone"])


@pytest.fixture
def bible_path(write_series: WriteSeries, continuity: str) -> Path:
    document = before_e02_closed()
    document["format"]["continuity"] = continuity
    return write_series(document)


@pytest.fixture
def e02(bible_path: Path, make_document: MakeDocument) -> Path:
    probe = bible_path.parents[1] / "episodes" / "e02-storm" / "drama" / "package.json"
    edits = with_plate(e02_edits(bible_path, probe))
    path = make_package(bible_path, "e02-storm", edits, make_document)
    (path.parent / "plates").mkdir()
    (path.parent / PLATE_FILE).write_bytes(b"noor in the oilskin")
    return path


@pytest.fixture
def e03(bible_path: Path, make_document: MakeDocument) -> Path:
    probe = bible_path.parents[1] / "episodes" / "e03-letter" / "drama" / "package.json"
    return make_package(bible_path, "e03-letter", e03_edits(bible_path, probe), make_document)


def closed(bible_path: Path, e02: Path) -> Json:
    assert release(bible_path, e02)[0] == EXIT_OK
    status, _, err = close(bible_path)
    assert status == EXIT_OK, err
    return read(bible_path)


def plate_ids_of(package: Path) -> list[str]:
    return [a["plate_id"] for a in read(package)["assets"] if "plate_id" in a]


class TestTheClose:
    @BOTH
    def test_the_state_plate_joins_the_library_as_an_edit_of_the_parent_plate(
        self, bible_path: Path, e02: Path
    ) -> None:
        plates = {p["id"]: p for p in closed(bible_path, e02)["library"]["plates"]}

        plate = plates[LIBRARY_ID]
        assert (plate["subject"], plate["state"]) == ("noor", "oilskin")
        assert plate["parent_plate"] == "noor-base-front"
        assert len(plate["sha256"]) == 64
        assert (bible_path.parent / plate["file"]).read_bytes() == b"noor in the oilskin"

    @BOTH
    def test_a_state_plate_with_no_file_stops_the_close_and_canon_stays(
        self, bible_path: Path, e02: Path
    ) -> None:
        document = read(e02)
        document["assets"][-1].pop("file")
        document["assets"][-1]["source"] = "generate"
        e02.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(bible_path, e02)
        before = bible_path.read_bytes()

        status, _, err = close(bible_path)

        assert status != EXIT_OK
        assert "noor-oilskin-plate" in err
        assert bible_path.read_bytes() == before


class TestTheNextEpisode:
    def test_a_serial_series_starts_the_subject_in_the_state(
        self, bible_path: Path, e02: Path, e03: Path
    ) -> None:
        closed(bible_path, e02)

        assert run("cast", str(e03))[0] == EXIT_OK

        ids = plate_ids_of(e03)
        assert LIBRARY_ID in ids
        assert "noor-base-front" not in ids

    @pytest.mark.parametrize("continuity", ["standalone"])
    def test_a_standalone_series_starts_every_subject_in_the_initial_state(
        self, bible_path: Path, e02: Path, e03: Path
    ) -> None:
        document = closed(bible_path, e02)

        assert run("cast", str(e03))[0] == EXIT_OK

        ids = plate_ids_of(e03)
        assert "noor-base-front" in ids
        assert LIBRARY_ID not in ids
        assert LIBRARY_ID in {p["id"] for p in document["library"]["plates"]}
        index = CanonIndex(typed(document))
        state = index.state_of("noor", StoryTime(day=3))
        assert state is not None
        assert state.id == "base"

    @BOTH
    def test_the_state_is_still_the_current_one_inside_its_episode_end(
        self, bible_path: Path, e02: Path
    ) -> None:
        document = closed(bible_path, e02)

        state = CanonIndex(typed(document)).state_of("noor", StoryTime(day=2, order=3))

        assert state is not None
        assert state.id == "oilskin"


def film_section(e03: Path) -> Json:
    film = e03.parent
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="review").run(
        ["review", "page", str(e03), "--no-open"], out, err
    )
    assert status == EXIT_OK, err.getvalue()
    text = (film / "review" / "data" / "drama.js").read_text("utf-8")
    body = text.partition("window.REVIEW_DATA.drama = ")[2].rstrip().removesuffix(";")
    section: Json = json.loads(body)
    return section


class TestThePageOfTheNextEpisode:
    def test_a_serial_series_says_the_state_is_carried(
        self, bible_path: Path, e02: Path, e03: Path, tmp_path: Path
    ) -> None:
        closed(bible_path, e02)

        carried = film_section(e03)["film"]["carried"]

        assert carried == [
            {"subject": "noor", "state": "oilskin", "status": "carried", "episode": 2}
        ]

    @pytest.mark.parametrize("continuity", ["standalone"])
    def test_a_standalone_series_says_the_state_is_reverted(
        self, bible_path: Path, e02: Path, e03: Path, tmp_path: Path
    ) -> None:
        closed(bible_path, e02)

        carried = film_section(e03)["film"]["carried"]

        assert carried == [
            {"subject": "noor", "state": "oilskin", "status": "reverted", "episode": 2}
        ]

    def test_an_episode_of_no_series_has_no_such_field(
        self, tmp_path: Path, write_package: WritePackage
    ) -> None:
        plain = write_package({})

        assert "carried" not in film_section(plain)["film"]
