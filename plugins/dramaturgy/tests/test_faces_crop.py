"""The `faces crop` command: what it writes and adds, and what it refuses before it writes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.package_loader import load_package
from dramakit.package_seal import Outcome, seal_package
from dramakit.package_terms import View
from dramakit.panel_grid import Box, PixelSize
from faces_docs import (
    GRID,
    PLATES,
    ROW_OF_VIEWS,
    SHEET_ID,
    STUB,
    Answer,
    FakeTools,
    Run,
    WriteSheet,
    crop_arguments,
    plate_names,
)
from faces_docs import fake_tools as fake_tools  # the fixture
from faces_docs import run_faces as run_faces  # the fixture
from faces_docs import write_sheet as write_sheet  # the fixture
from seal_docs import sha256_of, stored
from seal_docs import write_whole as write_whole  # the fixture used by write_sheet

FOUR = ["front", "three_quarter_left", "three_quarter_right", "profile_left"]
FOUR_FILES = sorted(f"{SHEET_ID}-{name}.png" for name in FOUR)


@pytest.fixture
def refused(run_faces: Run, write_sheet: WriteSheet) -> Run:
    """Runs the command on a fresh package and checks that the refusal left everything as it was."""

    def run(*arguments: str, edits: Json | None = None) -> Answer:
        package = write_sheet(edits=edits)
        before = package.read_bytes()
        answer = run_faces(str(package), *arguments)
        assert package.read_bytes() == before
        assert plate_names(package) == []
        return answer

    return run


def asset_ids(package: Path) -> list[str]:
    return [asset["id"] for asset in stored(package)["assets"]]


class TestWhatIsCut:
    def test_each_named_panel_goes_to_the_plates_of_the_film_under_the_name_of_its_view(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, err) == (EXIT_OK, "")
        assert plate_names(package) == FOUR_FILES

    def test_the_panels_are_taken_in_reading_order_each_less_the_edge_of_its_cell(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        run_faces(*crop_arguments(write_sheet()))

        assert [box for _, box, _ in fake_tools.crops] == [
            Box(2, 2, 196, 196),
            Box(202, 2, 196, 196),
            Box(402, 2, 196, 196),
            Box(602, 2, 196, 196),
        ]

    def test_an_empty_entry_skips_its_panel_wherever_it_stands(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        package = write_sheet()

        run_faces(*crop_arguments(package, views=",profile_right,,,,,front,"))

        assert [box.x for _, box, _ in fake_tools.crops] == [202, 402]
        assert plate_names(package) == [f"{SHEET_ID}-front.png", f"{SHEET_ID}-profile_right.png"]

    def test_a_sheet_of_one_panel_is_cut_whole_less_its_edge(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        status, _, _ = run_faces(*crop_arguments(write_sheet(), views="front", grid="1x1"))

        assert status == EXIT_OK
        assert [box for _, box, _ in fake_tools.crops] == [Box(8, 4, 784, 392)]

    def test_the_sheet_is_the_file_of_its_asset_counted_from_the_package(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        package = write_sheet()

        run_faces(*crop_arguments(package))

        assert {source for source, _, _ in fake_tools.crops} == {
            package.parent.resolve() / "Refs" / "fisherman-faces.png"
        }


class TestWhatIsAdded:
    def test_an_asset_for_each_view_comes_right_behind_the_sheet(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()

        run_faces(*crop_arguments(package))

        assert asset_ids(package) == [
            "harbour-plate",
            SHEET_ID,
            *(f"{SHEET_ID}-{name}" for name in FOUR),
        ]

    def test_an_asset_says_whose_face_it_is_what_view_and_where_it_came_from(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()

        run_faces(*crop_arguments(package))

        assert stored(package)["assets"][4] == {
            "id": f"{SHEET_ID}-three_quarter_right",
            "kind": "face view",
            "subject_id": "fisherman",
            "depends_on": [SHEET_ID],
            "source": "user",
            "file": f"{PLATES}/{SHEET_ID}-three_quarter_right.png",
            "generated": True,
            "view": "three_quarter_right",
        }

    def test_the_package_reads_back_with_the_views_as_face_views_of_the_character(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()

        run_faces(*crop_arguments(package))

        views = [asset for asset in load_package(package).assets if asset.is_face_view]
        assert [(asset.subject_id, asset.view) for asset in views] == [
            ("fisherman", View.FRONT),
            ("fisherman", View.THREE_QUARTER_LEFT),
            ("fisherman", View.THREE_QUARTER_RIGHT),
            ("fisherman", View.PROFILE_LEFT),
        ]

    def test_nothing_else_in_the_package_changes(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(unsealed=True)
        before = stored(package)

        run_faces(*crop_arguments(package))

        after = stored(package)
        before["assets"] = after["assets"] = None
        assert after == before

    def test_a_film_folder_above_the_package_file_gives_names_that_climb_to_it(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(edits={"brief.film_folder": ".."})

        status, _, _ = run_faces(*crop_arguments(package, views="front,,,,,,,", grid=GRID))

        assert status == EXIT_OK
        assert stored(package)["assets"][2]["file"] == f"../{PLATES}/{SHEET_ID}-front.png"
        assert (package.parent.parent / PLATES / f"{SHEET_ID}-front.png").is_file()

    def test_a_package_file_in_a_layout_json_cannot_write_again_is_said_to_change(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(unsealed=True)
        package.write_text(package.read_text(encoding="utf-8").replace("\n", "\n\n", 3))

        _, out, _ = run_faces(*crop_arguments(package))

        assert "now in the usual layout" in out


class TestWhatIsSaid:
    def test_each_file_is_listed_with_its_view_and_its_size_in_pixels(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        _, out, _ = run_faces(*crop_arguments(write_sheet(unsealed=True)))

        assert out.splitlines() == [
            "harbour-morning: cut 4 face views out of fisherman-ref",
            *(f"  {name}: {PLATES}/{SHEET_ID}-{name}.png (196x196)" for name in FOUR),
        ]

    def test_one_view_is_counted_in_the_singular(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        _, out, _ = run_faces(*crop_arguments(write_sheet(), views="front,,,,,,,"))

        assert out.splitlines()[0] == "harbour-morning: cut 1 face view out of fisherman-ref"

    def test_json_gives_the_same_facts(self, run_faces: Run, write_sheet: WriteSheet) -> None:
        _, out, _ = run_faces(*crop_arguments(write_sheet()), "--json")

        report = json.loads(out)
        assert (report["package_id"], report["sheet"], report["resealed"]) == (
            "harbour-morning",
            SHEET_ID,
            True,
        )
        assert report["views"][0] == {
            "view": "front",
            "asset": f"{SHEET_ID}-front",
            "file": f"{PLATES}/{SHEET_ID}-front.png",
            "width": 196,
            "height": 196,
        }


class TestSealing:
    def test_a_sealed_package_is_sealed_anew_with_the_hash_of_each_new_file(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()

        _, out, _ = run_faces(*crop_arguments(package))

        hashes = stored(package)["tail"]["provenance"]["input_hashes"]
        front = package.parent / PLATES / f"{SHEET_ID}-front.png"
        assert hashes[f"{PLATES}/{SHEET_ID}-front.png"] == sha256_of(front)
        assert "was made again" in out

    def test_the_new_seal_is_the_one_a_seal_command_would_write(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()
        run_faces(*crop_arguments(package))

        assert seal_package(package, STUB).outcome is Outcome.UNCHANGED

    def test_a_package_that_was_not_sealed_is_not_sealed_by_the_crop(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(unsealed=True)

        _, out, _ = run_faces(*crop_arguments(package))

        assert "provenance" not in stored(package)["tail"]
        assert "was made again" not in out


class TestWhatIsRefused:
    """Each refusal leaves the package file as it was and the plates folder empty."""

    def test_a_sheet_the_package_does_not_have_is_refused_with_the_assets_it_has(
        self, refused: Run
    ) -> None:
        status, _, err = refused("--asset", "nobody", "--grid", GRID, "--views", ROW_OF_VIEWS)

        assert status == EXIT_USAGE
        assert "no asset 'nobody'; its assets are harbour-plate, fisherman-ref" in err

    def test_a_sheet_that_has_no_file_is_refused_as_one_still_to_be_drawn(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(edits={"assets[1].file": None, "assets[1].source": "generate"})
        before = package.read_bytes()

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes()) == (EXIT_USAGE, before)
        assert "has no file; a sheet that is still to be drawn" in err

    def test_a_sheet_whose_file_is_not_on_disk_is_refused(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()
        (package.parent / "Refs" / "fisherman-faces.png").unlink()

        status, _, err = run_faces(*crop_arguments(package))

        assert status == EXIT_USAGE
        assert "was not found at" in err

    def test_a_picture_of_a_place_has_no_face_to_cut(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(edits={"assets[0].source": "user", "assets[0].file": "Refs/x.png"})
        (package.parent / "Refs" / "x.png").write_bytes(b"x")

        status, _, err = run_faces(
            str(package), "--asset", "harbour-plate", "--grid", "1x1", "--views", "front"
        )

        assert status == EXIT_USAGE
        assert "does not show a character" in err

    def test_a_view_is_not_cut_again(self, run_faces: Run, write_sheet: WriteSheet) -> None:
        package = write_sheet()
        run_faces(*crop_arguments(package))

        status, _, err = run_faces(
            str(package),
            "--asset",
            f"{SHEET_ID}-front",
            "--grid",
            "1x1",
            "--views",
            "front",
        )

        assert status == EXIT_USAGE
        assert "is a view already" in err

    @pytest.mark.parametrize("grid", ["2", "2x", "0x4", "11x1", "two", ""])
    def test_a_grid_that_is_not_rows_x_columns_is_refused(self, refused: Run, grid: str) -> None:
        status, _, err = refused("--asset", SHEET_ID, "--grid", grid, "--views", ROW_OF_VIEWS)

        assert status == EXIT_USAGE
        assert "grid" in err

    @pytest.mark.parametrize(
        ("views", "message"),
        [
            ("front,profile_left", "2 entries"),
            ("front,left,,,,,,", "unknown view 'left'"),
            ("front,front,,,,,,", "'front' is named for more than one panel"),
            (",,,,,,,", "no panel would be cut"),
            ("", "1 entry"),
        ],
    )
    def test_views_that_do_not_fit_the_grid_are_refused(
        self, refused: Run, views: str, message: str
    ) -> None:
        status, _, err = refused("--asset", SHEET_ID, "--grid", GRID, "--views", views)

        assert status == EXIT_USAGE
        assert message in err

    def test_a_sheet_smaller_than_its_grid_is_refused(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        package = write_sheet()
        fake_tools.sheet = PixelSize(30, 30)

        status, _, err = run_faces(*crop_arguments(package))

        assert status == EXIT_USAGE
        assert "too small for a 2x4 grid" in err
        assert plate_names(package) == []

    def test_a_film_folder_that_is_not_named_is_refused(self, refused: Run) -> None:
        status, _, err = refused(
            "--asset", SHEET_ID, "--grid", GRID, "--views", ROW_OF_VIEWS,
            edits={"brief.film_folder": None},
        )  # fmt: skip

        assert status == EXIT_USAGE
        assert "names no folder" in err

    def test_a_film_folder_that_is_not_there_is_refused(self, refused: Run) -> None:
        status, _, err = refused(
            "--asset", SHEET_ID, "--grid", GRID, "--views", ROW_OF_VIEWS,
            edits={"brief.film_folder": "no-such-film"},
        )  # fmt: skip

        assert status == EXIT_USAGE
        assert "does not exist" in err

    def test_an_asset_with_the_name_of_a_view_is_refused(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(edits={"assets[0].id": f"{SHEET_ID}-front"})
        before = package.read_bytes()

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes()) == (EXIT_USAGE, before)
        assert f"an asset '{SHEET_ID}-front' already" in err
        assert plate_names(package) == []

    def test_a_file_that_exists_is_refused_before_any_other_is_written(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()
        taken = package.parent / PLATES / f"{SHEET_ID}-profile_left.png"
        taken.parent.mkdir(parents=True)
        taken.write_bytes(b"keep me")
        before = package.read_bytes()

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes(), plate_names(package)) == (
            EXIT_USAGE,
            before,
            [taken.name],
        )
        assert taken.read_bytes() == b"keep me"
        assert "exists already, and a crop never replaces a file" in err

    def test_a_link_in_the_way_counts_as_a_file(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet()
        link = package.parent / PLATES / f"{SHEET_ID}-front.png"
        link.parent.mkdir(parents=True)
        link.symlink_to(package.parent / "nowhere.png")

        status, _, err = run_faces(*crop_arguments(package))

        assert status == EXIT_USAGE
        assert "never replaces a file" in err

    def test_an_id_longer_than_the_contract_allows_is_refused(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        package = write_sheet(edits={"assets[1].id": "s" * 125})

        status, _, err = run_faces(
            str(package), "--asset", "s" * 125, "--grid", "1x1", "--views", "front"
        )

        assert status == EXIT_USAGE
        assert "longer than the 128 characters" in err

    def test_a_package_that_is_not_there_is_refused(self, run_faces: Run, tmp_path: Path) -> None:
        status, _, err = run_faces(*crop_arguments(tmp_path / "missing.json"))

        assert status == EXIT_USAGE
        assert "missing.json" in err


class TestWhatIsTakenBack:
    def test_a_crop_that_fails_takes_back_the_files_already_cut(
        self, run_faces: Run, write_sheet: WriteSheet, fake_tools: FakeTools
    ) -> None:
        package = write_sheet()
        before = package.read_bytes()
        fake_tools.failing_crop = 3

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes(), plate_names(package)) == (EXIT_USAGE, before, [])
        assert "not a picture" in err

    def test_a_package_that_cannot_be_written_takes_back_every_file(
        self,
        run_faces: Run,
        write_sheet: WriteSheet,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        package = write_sheet()
        before = package.read_bytes()

        def refuse(*_: object) -> bool:
            raise OSError("the disk is full")

        monkeypatch.setattr("dramakit.faces_crop.write_package_file", refuse)

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes(), plate_names(package)) == (EXIT_USAGE, before, [])
        assert "disk is full" in err

    def test_a_seal_that_cannot_be_made_adds_nothing(
        self, run_faces: Run, write_sheet: WriteSheet
    ) -> None:
        # The harbour plate names a file that is not there, so the package cannot be sealed.
        package = write_sheet(edits={"assets[0].source": "user", "assets[0].file": "gone.png"})
        before = package.read_bytes()

        status, _, err = run_faces(*crop_arguments(package))

        assert (status, package.read_bytes(), plate_names(package)) == (EXIT_USAGE, before, [])
        assert "cannot be sealed with the new views" in err


class TestPublicInputs:
    def test_an_empty_sheet_id_is_refused(self, run_faces: Run, write_sheet: WriteSheet) -> None:
        package = write_sheet()

        status, _, err = run_faces(str(package), "--asset", " ", "--grid", GRID, "--views", "a")

        assert status == EXIT_USAGE
        assert "the id of the sheet" in err
