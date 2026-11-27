"""`dramakit series adopt`: a finished package proposed group by group, and nothing in canon until
the owner confirms each group."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.series_adopt import GROUPS, PROPOSAL_FILE
from dramakit.series_loader import load_bible
from fixtures_package import SuiteExample
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 10, 0, tzinfo=UTC)
WORDS = "Yes, the fisherman and his harbour belong to the series."


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def series(bible_path: Path) -> str:
    return str(bible_path.parents[1])


@pytest.fixture
def package(suite_example: SuiteExample, tmp_path: Path) -> Path:
    path = tmp_path / "harbour-morning" / "package.json"
    path.parent.mkdir()
    path.write_text(json.dumps(suite_example("production-package", "harbour-morning")))
    return path


@pytest.fixture
def ledger(suite_example: SuiteExample, tmp_path: Path) -> Path:
    """The example export, with the two plate files written and their sha256 recorded."""
    document = suite_example("generation-ledger", "harbour-morning")
    folder = tmp_path / "plan"
    for entry in document["entries"]:
        for file in entry.get("files", []):
            if file["path"].endswith(".png"):
                (folder / file["path"]).parent.mkdir(parents=True, exist_ok=True)
                (folder / file["path"]).write_bytes(file["path"].encode())
                file["sha256"] = hashlib.sha256(file["path"].encode()).hexdigest()
    path = folder / "ledger.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def adopt(package: Path, series: str, *more: str) -> tuple[int, str, str]:
    return run("adopt", str(package), "--day", "3", "--series", series, *more)


def confirm(series: str, group: str, words: str = WORDS) -> tuple[int, str, str]:
    return run("adopt", "confirm", "--group", group, "--words", words, "--series", series)


class TestPropose:
    def test_the_harbour_proposes_its_cast_places_props_and_facts_and_canon_stays(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        before = bible_path.read_bytes()

        status, out, _ = adopt(package, series)

        assert status == EXIT_OK
        assert bible_path.read_bytes() == before
        proposal = read(bible_path.parent / PROPOSAL_FILE)
        groups = proposal["groups"]
        assert [each["id"] for each in groups["cast"]] == ["fisherman", "narrator"]
        assert [each["id"] for each in groups["places"]] == ["harbour"]
        assert [each["id"] for each in groups["props"]] == ["boat"]
        assert [each["id"] for each in groups["facts"]] == ["f1", "f2", "f3"]
        assert "plates" not in groups
        assert groups["facts"][0] == {
            "id": "f1",
            "subject": "the fisherman",
            "subject_id": "fisherman",
            "kind": "at",
            "value": "the fisherman is on the pier",
            "story_time": {"day": 3},
            "source": "episode",
            "episode": 4,
            "superseded_by": "f2",
        }
        assert groups["episode"] == [
            {
                "number": 4,
                "status": "closed",
                "story_time": {"start": {"day": 3}, "end": {"day": 3}},
                "folder": "../../harbour-morning",
                "package": {
                    "file": "../../harbour-morning/package.json",
                    "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
                },
            }
        ]
        assert proposal["confirmed"] == []
        assert out.splitlines()[1:6] == [
            "  cast: fisherman, narrator",
            "  places: harbour",
            "  props: boat",
            "  plates: none",
            "  facts: f1, f2, f3",
        ]

    def test_a_place_keeps_its_floor_plan_in_the_proposal(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        planned = read(package)["locations"][0]["floor_plan"]

        adopt(package, series)

        [place] = read(bible_path.parent / PROPOSAL_FILE)["groups"]["places"]
        assert place["floor_plan"] == planned

    def test_the_ledger_gives_the_plates_of_the_generated_assets(
        self, bible_path: Path, series: str, package: Path, ledger: Path
    ) -> None:
        adopt(package, series, "--ledger", str(ledger))

        plates = read(bible_path.parent / PROPOSAL_FILE)["groups"]["plates"]
        assert [(each["id"], each["subject"], each["state"], each["view"]) for each in plates] == [
            ("harbour-plate", "harbour", "base", "location plate"),
            ("fisherman-ref", "fisherman", "base", "character reference"),
        ]
        assert plates[0]["file"] == "../../plan/generated/harbour-plate.png"
        assert plates[0]["sha256"] == hashlib.sha256(b"generated/harbour-plate.png").hexdigest()

    def test_a_view_of_a_place_keeps_its_side_size_and_angle_in_the_proposal(
        self, bible_path: Path, series: str, package: Path, ledger: Path
    ) -> None:
        view = {"side": "b", "size": "wide", "angle": "high", "faces": "the harbour mouth"}
        document = read(package)
        document["assets"][0]["place_view"] = view
        package.write_text(json.dumps(document), encoding="utf-8")

        adopt(package, series, "--ledger", str(ledger))

        plates = read(bible_path.parent / PROPOSAL_FILE)["groups"]["plates"]
        assert plates[0]["place_view"] == view
        assert "place_view" not in plates[1]

    def test_a_supplied_asset_brings_its_own_file(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        document = read(package)
        document["assets"][0].update(source="user", file="plates/harbour.png")
        package.write_text(json.dumps(document), encoding="utf-8")
        (package.parent / "plates").mkdir()
        (package.parent / "plates" / "harbour.png").write_bytes(b"the harbour")

        adopt(package, series)

        plates = read(bible_path.parent / PROPOSAL_FILE)["groups"]["plates"]
        assert [(each["id"], each["file"]) for each in plates] == [
            ("harbour-plate", "../../harbour-morning/plates/harbour.png")
        ]
        assert plates[0]["sha256"] == hashlib.sha256(b"the harbour").hexdigest()

    def test_a_plate_file_changed_since_the_ledger_is_left_out(
        self, bible_path: Path, series: str, package: Path, ledger: Path
    ) -> None:
        (ledger.parent / "generated" / "harbour-plate.png").write_bytes(b"another picture")

        _, out, _ = adopt(package, series, "--ledger", str(ledger))

        plates = read(bible_path.parent / PROPOSAL_FILE)["groups"]["plates"]
        assert [each["id"] for each in plates] == ["fisherman-ref"]
        assert (
            "left out: plate harbour-plate: its file has changed since the ledger recorded it"
            in out
        )

    def test_the_cut_keeps_only_the_facts_of_beats_that_play(
        self,
        bible_path: Path,
        series: str,
        package: Path,
        suite_example: SuiteExample,
        tmp_path: Path,
    ) -> None:
        manifest = suite_example("assembly-manifest", "generated-short")
        for shot in manifest["shots"][2:]:
            shot.update(status="missing", fallback="skip")
        cut = tmp_path / "bound.json"
        cut.write_text(json.dumps(manifest), encoding="utf-8")

        _, out, _ = adopt(package, series, "--cut", str(cut))

        facts = read(bible_path.parent / PROPOSAL_FILE)["groups"]["facts"]
        assert [each["id"] for each in facts] == ["f1"]
        assert "superseded_by" not in facts[0]
        assert "left out: fact f2: its beat b2 plays no shot in the cut" in out

    def test_an_episode_already_closed_is_refused(self, series: str, package: Path) -> None:
        status, _, err = adopt(package, series, "--episode", "2")

        assert status == EXIT_USAGE
        assert "episode 2 of last-ferry is closed already" in err

    def test_a_package_without_a_day_is_refused(self, series: str, package: Path) -> None:
        status, _, err = run("adopt", str(package), "--series", series)

        assert status == EXIT_USAGE
        assert "adopt PACKAGE needs --day" in err


class TestConfirm:
    def test_a_confirm_without_words_is_refused_and_canon_stays(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        adopt(package, series)
        before = bible_path.read_bytes()

        no_words = run("adopt", "confirm", "--group", "cast", "--series", series)
        empty_words = confirm(series, "cast", words="  ")

        assert no_words[0] == empty_words[0] == EXIT_USAGE
        assert "adopt confirm needs --group and the owner's --words" in no_words[2]
        assert "the owner's words are empty" in empty_words[2]
        assert bible_path.read_bytes() == before

    def test_a_confirm_moves_one_group_into_canon_once(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        adopt(package, series)

        status, out, _ = confirm(series, "cast")
        again = confirm(series, "cast")

        assert status == EXIT_OK
        assert out == "confirmed the cast into the canon of last-ferry\n"
        bible = load_bible(bible_path)
        assert [each.id for each in bible.cast] == ["noor", "bo", "vera", "fisherman", "narrator"]
        assert [each.id for each in bible.places] == ["deck", "wheelhouse"]
        assert read(bible_path)["log"][-1]["command"] == (
            "dramakit series adopt confirm --group cast"
        )
        assert read(bible_path.parent / PROPOSAL_FILE)["confirmed"] == ["cast"]
        assert again[0] == EXIT_USAGE
        assert "the cast of the adoption are in canon already" in again[2]

    def test_facts_wait_for_their_subjects(self, series: str, package: Path) -> None:
        adopt(package, series)

        status, _, err = confirm(series, "facts")

        assert status == EXIT_USAGE
        assert "the facts name boat, fisherman, not in canon yet" in err

    def test_every_group_confirmed_in_order_puts_the_harbour_in_canon(
        self, bible_path: Path, series: str, package: Path, ledger: Path
    ) -> None:
        adopt(package, series, "--ledger", str(ledger))

        for group in GROUPS:
            assert confirm(series, group)[0] == EXIT_OK

        bible = load_bible(bible_path)
        assert {"fisherman", "narrator", "harbour", "boat"} <= set(bible.subjects)
        assert {"f1", "f2", "f3"} <= set(bible.facts_by_id)
        assert [plate.id for plate in bible.library.plates[-2:]] == [
            "harbour-plate",
            "fisherman-ref",
        ]
        episode = bible.episode(4)
        assert episode is not None
        assert episode.status.value == "closed"
        assert len(read(bible_path)["log"]) == 3 + len(GROUPS)

    def test_a_second_adoption_leaves_out_what_canon_holds(
        self, bible_path: Path, series: str, package: Path
    ) -> None:
        adopt(package, series)
        confirm(series, "cast")

        _, out, _ = adopt(package, series, "--episode", "5")

        groups = read(bible_path.parent / PROPOSAL_FILE)["groups"]
        assert "cast" not in groups
        assert "left out: fisherman: canon has it already, as it stands" in out
