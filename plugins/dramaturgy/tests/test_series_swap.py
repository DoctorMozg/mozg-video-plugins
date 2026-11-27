"""`dramakit series plates swap`: a sealed package is pointed at another plate of the same
subject, its identity anchors stay, and the requests of the shots that do not show it stay."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.catalog import Catalog
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.export_plan import build_plan
from dramakit.fountain_parser import parse
from dramakit.package_loader import read_package
from dramakit.package_seal import Outcome, seal_package
from dramakit.series_cast import cast_episode
from dramakit.subject import Subject
from dramakit.toolchain import shipped_toolchain
from fixtures_package import MakeDocument
from seal_docs import STUB
from series_docs import WriteSeries
from series_docs import write_series as write_series  # the fixture
from test_series_close import before_e02_closed, e02_edits

NOW = datetime(2026, 11, 6, 14, 0, tzinfo=UTC)
NEW_PLATE = "noor-base-side"
NEW_FILE = "noor-side.png"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    path = write_series(before_e02_closed())
    for plate in read(path)["library"]["plates"]:
        picture = path.parent / plate["file"]
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(plate["id"].encode())
    return path


def add_side_plate(bible_path: Path) -> None:
    side = bible_path.parents[1] / "library" / "noor-side.png"
    side.write_bytes(b"noor from the side")
    words = ["--words", "A redrawn plate."]
    added = ["plates", "add", str(side), "--subject", "noor", "--state", "base", "--view", "side"]
    assert run(*added, *words, "--series", str(bible_path.parents[1]))[0] == EXIT_OK


@pytest.fixture
def package(bible_path: Path, make_document: MakeDocument, examples_dir: Path) -> Path:
    """E02 cast and sealed, with a plate of its own that starts from the sheet of Noor."""
    path = bible_path.parents[1] / "episodes" / "e02-storm" / "drama" / "package.json"
    path.parent.mkdir(parents=True)
    document = make_document(e02_edits(bible_path, path))
    script = document["script"]["file"]
    (path.parent / script).write_text((examples_dir / script).read_text(encoding="utf-8"))
    document["assets"] = [
        {
            "id": "noor-wet",
            "kind": "character reference",
            "subject_id": "noor",
            "brief": "Noor, soaked, on the same plain ground.",
            "depends_on": ["noor-base-front"],
            "source": "generate",
        }
    ]
    document["shots"][1]["characters"].append("noor")
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    cast_episode(path)
    add_side_plate(bible_path)
    assert seal_package(path, STUB).outcome is Outcome.SEALED
    return path


def requests_of(package: Path, catalog: Catalog) -> dict[str, Json]:
    """The video requests of the plan of the package, by shot."""
    document = read(package)
    script = package.parent / document["script"]["file"]
    subject = Subject(read_package(document, str(package)), parse(script.read_text(), "s"), catalog)
    plan: Json = build_plan(subject).document
    return {each["id"]: each["input"] for each in plan["requests"] if each["kind"] == "video"}


def swap(package: Path, old: str = "noor-base-front", new: str = NEW_PLATE) -> tuple[int, str, str]:
    return run("plates", "swap", str(package), "--old", old, "--new", new)


class TestSwap:
    def test_the_plate_is_replaced_where_it_stood_and_its_dependants_follow(
        self, package: Path
    ) -> None:
        before = read(package)

        status, out, _ = swap(package)

        assert status == EXIT_OK
        after = read(package)
        ids = [each["id"] for each in before["assets"]]
        assert [each["id"] for each in after["assets"]] == [
            NEW_PLATE if name == "noor-base-front" else name for name in ids
        ]
        new = next(each for each in after["assets"] if each["id"] == NEW_PLATE)
        assert (new["plate_id"], new["source"], new["subject_id"]) == (NEW_PLATE, "library", "noor")
        wet = next(each for each in after["assets"] if each["id"] == "noor-wet")
        assert wet["depends_on"] == [NEW_PLATE]
        assert f"swapped noor-base-front for {NEW_PLATE}" in out.splitlines()[0]

    def test_the_identity_anchors_and_the_rest_of_the_package_stay(self, package: Path) -> None:
        before = read(package)
        before["characters"][1]["identity_anchors"]["hair"] = "hair the owner fixed by hand"
        package.write_text(json.dumps(before, indent=2), encoding="utf-8")
        seal_package(package, STUB)
        before = read(package)

        swap(package)

        after = read(package)
        for member in ("characters", "locations", "props", "shots", "script", "brief"):
            assert after[member] == before[member]

    def test_a_sealed_package_is_sealed_anew_with_the_hash_of_the_new_file(
        self, package: Path
    ) -> None:
        _, out, _ = swap(package)

        assert ", sealed anew" in out.splitlines()[0]
        hashes = read(package)["tail"]["provenance"]["input_hashes"]
        assert any(name.endswith("noor-side.png") for name in hashes)
        assert seal_package(package, shipped_toolchain()).outcome is Outcome.UNCHANGED

    def test_the_shots_that_show_the_subject_are_listed(self, package: Path) -> None:
        _, out, _ = swap(package)

        listed = out.splitlines()[1]
        assert listed.startswith("shots that show noor: ")
        assert listed != "shots that show noor: none"

    @pytest.mark.parametrize(
        ("old", "new", "message"),
        [
            ("noor-nothing", NEW_PLATE, "has no library plate 'noor-nothing'"),
            ("noor-base-front", "noor-nothing", "has no plate 'noor-nothing'"),
            ("noor-base-front", "bo-base-front", "shows bo"),
            ("noor-base-front", "noor-base-front", "cannot be swapped for itself"),
        ],
    )
    def test_a_swap_that_cannot_be_made_changes_nothing(
        self, package: Path, old: str, new: str, message: str
    ) -> None:
        before = package.read_bytes()

        status, _, err = swap(package, old, new)

        assert status == EXIT_USAGE
        assert message in err
        assert package.read_bytes() == before

    def test_a_retired_plate_is_no_plate_to_swap_to(self, package: Path, bible_path: Path) -> None:
        retired = ["plates", "retire", NEW_PLATE, "--words", "Rejected.", "--series"]
        assert run(*retired, str(bible_path.parents[1]))[0] == EXIT_OK
        before = package.read_bytes()

        status, _, err = swap(package)

        assert status == EXIT_USAGE
        assert f"the plate {NEW_PLATE} is retired" in err
        assert package.read_bytes() == before


class TestTheExportAfterASwap:
    def test_only_the_shots_that_show_the_subject_change_their_request(
        self, package: Path, shipped_catalog: Catalog
    ) -> None:
        before = requests_of(package, shipped_catalog)

        swap(package)
        after = requests_of(package, shipped_catalog)

        shown = {name for name in before if before[name] != after[name]}
        assert shown == {"s02"}
        assert NEW_FILE in json.dumps(after["s02"])
        assert NEW_FILE not in json.dumps(before["s02"])
