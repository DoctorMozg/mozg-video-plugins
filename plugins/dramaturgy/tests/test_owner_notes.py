"""`dramakit notes`: the owner's words kept as said, and a "no X" in them kept out of the pictures
at once. The replay is the gift-box set, where "no lamp on top" was answered by hiding the lamp.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.keep_out import KeepOut
from dramakit.owner_notes import keep_out_things
from export_docs import plan_of, request
from fixtures_package import MakeSubject, PackageErrors, WritePackage
from jsonschema import Draft202012Validator
from keep_out_docs import GIFT_BOX
from page_docs import ReadSection, RunPage
from page_docs import film as film  # the fixture
from page_docs import page_validator as page_validator  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture
from shipped_docs import run_shipped

Run = Callable[..., tuple[int, str, str]]
OWNER = "Redo, make it bigger, no lamp on top"
INSTEAD = "Above the box there is only empty black darkness."


@pytest.fixture
def run() -> Run:
    def go(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = run_shipped([str(each) for each in argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return go


def read(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


class TestWhatTheOwnerSaid:
    @pytest.mark.parametrize(
        ("words", "things"),
        [
            (OWNER, ["lamp"]),
            ("No neon sign, no crowd.", ["neon sign", "crowd"]),
            ("there is no second person in the left third", ["second person"]),
            ("No, make it bigger", []),
            ("it is no longer needed", []),
            ("make it bigger", []),
        ],
    )
    def test_a_no_names_the_thing_up_to_where_it_is(self, words: str, things: list[str]) -> None:
        assert keep_out_things(words) == things


class TestAddingANote:
    def test_the_words_are_kept_as_said_beside_the_shot_they_are_about(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        status, out, _ = run("notes", "add", package, "--shot", "s02", OWNER, "--instead", INSTEAD)

        [note] = read(package)["owner_notes"]
        assert status == 0
        assert (note["id"], note["shot_id"], note["text"]) == ("n1", "s02", OWNER)
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", note["at"])
        assert "n1" in out

    def test_the_package_with_the_note_still_fits_its_contract(
        self, run: Run, write_package: WritePackage, package_errors: PackageErrors
    ) -> None:
        package = write_package()
        run("notes", "add", package, "--scene", "sc1", OWNER, "--instead", INSTEAD)
        run("notes", "add", package, "--place", "harbour", "bigger")

        document = read(package)
        assert package_errors(document) == []
        assert [each["id"] for each in document["owner_notes"]] == ["n1", "n2"]

    def test_a_no_adds_the_entry_to_what_the_note_is_about_at_once(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        _, out, _ = run("notes", "add", package, "--shot", "s02", OWNER, "--instead", INSTEAD)

        assert read(package)["shots"][1]["keep_out"] == [{"what": "lamp", "instead": INSTEAD}]
        assert "keeps out lamp" in out

    def test_a_note_on_a_place_or_a_scene_keeps_the_thing_out_there(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        run("notes", "add", package, "--place", "harbour", "no crane", "--instead", INSTEAD)
        run("notes", "add", package, "--scene", "sc2", "no gull", "--instead", INSTEAD)

        document = read(package)
        assert document["locations"][0]["keep_out"][0]["what"] == "crane"
        assert document["scenes"][1]["keep_out"][0]["what"] == "gull"

    def test_without_words_for_what_is_there_the_entry_says_the_place_is_plain(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        run("notes", "add", package, "--shot", "s02", OWNER)

        [entry] = read(package)["shots"][1]["keep_out"]
        assert KeepOut(what=entry["what"], instead=entry["instead"]).instead == entry["instead"]
        assert "lamp" not in entry["instead"]

    def test_a_note_with_no_no_in_it_adds_no_entry(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        run("notes", "add", package, "--shot", "s02", "Make the box bigger")

        document = read(package)
        assert "keep_out" not in document["shots"][1]
        assert len(document["owner_notes"]) == 1

    def test_a_thing_already_kept_out_is_not_added_twice(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        run("notes", "add", package, "--shot", "s02", "no lamp", "--instead", INSTEAD)
        run("notes", "add", package, "--shot", "s02", "No LAMP at all")

        assert len(read(package)["shots"][1]["keep_out"]) == 1
        assert len(read(package)["owner_notes"]) == 2

    @pytest.mark.parametrize(
        ("scope", "message"),
        [
            (["--shot", "s99"], "s99 is no shot"),
            (["--scene", "sc9"], "sc9 is no scene"),
            (["--place", "nowhere"], "nowhere is no place"),
        ],
    )
    def test_a_note_about_nothing_in_the_package_is_refused_and_changes_nothing(
        self, run: Run, write_package: WritePackage, scope: list[str], message: str
    ) -> None:
        package = write_package()
        before = package.read_bytes()

        status, _, err = run("notes", "add", package, *scope, OWNER)

        assert status == 2
        assert message in err
        assert package.read_bytes() == before

    def test_a_note_needs_exactly_one_thing_to_be_about(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()

        with pytest.raises(SystemExit) as none:
            run("notes", "add", package, OWNER)
        with pytest.raises(SystemExit) as two:
            run("notes", "add", package, "--shot", "s02", "--scene", "sc1", OWNER)

        assert (none.value.code, two.value.code) == (2, 2)

    def test_a_note_of_blank_words_is_refused(self, run: Run, write_package: WritePackage) -> None:
        status, _, err = run("notes", "add", write_package(), "--shot", "s02", "  ")

        assert status == 2
        assert "words" in err


class TestLiftingAnEntry:
    def test_the_entry_goes_and_the_note_stays_as_a_record(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()
        run("notes", "add", package, "--shot", "s02", OWNER, "--instead", INSTEAD)

        status, _, _ = run("notes", "lift", package, "--shot", "s02", "lamp")

        document = read(package)
        assert status == 0
        assert "keep_out" not in document["shots"][1]
        assert len(document["owner_notes"]) == 1

    def test_an_entry_that_is_not_there_is_refused_with_what_is(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()
        run("notes", "add", package, "--shot", "s02", "no lamp", "--instead", INSTEAD)

        status, _, err = run("notes", "lift", package, "--shot", "s02", "crane")

        assert status == 2
        assert "crane" in err
        assert "lamp" in err


class TestTheReplayOfTheLampSequence:
    def test_one_note_gives_the_entry_and_a_plate_that_no_longer_names_the_lamp(
        self, run: Run, write_package: WritePackage, make_subject: MakeSubject
    ) -> None:
        package = write_package(GIFT_BOX)
        before = plan_of(make_subject, GIFT_BOX)
        assert "lamp" in str(request(before, "harbour-plate")["input"])

        run("notes", "add", package, "--place", "harbour", OWNER, "--instead", INSTEAD)

        edits = {
            "locations[0].keep_out": read(package)["locations"][0]["keep_out"],
            **GIFT_BOX,
        }
        after = request(plan_of(make_subject, edits), "harbour-plate")
        assert "lamp" not in str(after["input"])
        assert INSTEAD in after["input"]["prompt"]
        assert after["keep_out"] == [{"what": "lamp", "instead": INSTEAD}]


class TestTheReworkAndTheReviewPage:
    def test_a_rework_lists_the_notes_added_since_it_began(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package({"brief.film_folder": "Film"})
        run("package", "seal", package)
        run("rework", "begin", package, "--change", "bigger box")
        run("notes", "add", package, "--shot", "s02", OWNER, "--instead", INSTEAD)

        _, diff, _ = run("rework", "diff", package)

        assert f"owner note n1 (shot s02): {OWNER}" in diff

    def test_the_page_lists_each_kept_out_thing_with_where_and_what_is_there(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        edits = {
            "locations[0].keep_out": [{"what": "crane", "instead": INSTEAD}],
            "shots[1].keep_out": [{"what": "lamp", "instead": INSTEAD}],
        }

        run_page(edits=edits)

        assert read_section()["keep_out"] == [
            {"scope": "place", "id": "harbour", "what": "crane", "instead": INSTEAD},
            {"scope": "shot", "id": "s02", "what": "lamp", "instead": INSTEAD},
        ]

    def test_a_package_that_keeps_nothing_out_sends_no_list(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        assert "keep_out" not in read_section()

    def test_the_section_with_the_list_fits_the_page_contract(
        self, run_page: RunPage, read_section: ReadSection, page_validator: Draft202012Validator
    ) -> None:
        run_page(edits={"shots[1].keep_out": [{"what": "lamp", "instead": INSTEAD}]})

        assert list(page_validator.iter_errors(read_section())) == []
