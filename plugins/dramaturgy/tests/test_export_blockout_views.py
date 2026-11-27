"""A view drawn over a camera of its place's floor plan starts from that camera's blockout."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from export_docs import Json, MakeSubject, adding, plan_of, request

BLOCKOUT = "blockouts/harbour/pier-west.png"
VIEW: Json = {
    "id": "harbour-pier-view",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The pier from its west end.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {
        "side": "a",
        "size": "medium",
        "angle": "eye",
        "faces": "the pier",
        "plan_camera": "pier-west",
    },
}
OVER_A_CAMERA = adding("assets", VIEW)


@pytest.fixture
def package_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "film"
    (folder / BLOCKOUT).parent.mkdir(parents=True)
    (folder / BLOCKOUT).write_bytes(b"\x89PNG\r\n\x1a\n")
    return folder


def exported(make_subject: MakeSubject, folder: Path | None, edits: Json = OVER_A_CAMERA) -> Export:
    folders = None if folder is None else Folders(package=folder, output=folder)
    return plan_of(make_subject, edits, folders=folders)


def notes_of(export: Export) -> list[str]:
    return [note.text for note in export.notes if note.path == "assets[2]"]


class TestAViewOverADrawnBlockout:
    def test_the_blockout_is_image_1_before_the_place_plate(
        self, make_subject: MakeSubject, package_folder: Path
    ) -> None:
        sent = request(exported(make_subject, package_folder), "harbour-pier-view")["input"]

        assert sent["image_urls"] == [f"@file:{BLOCKOUT}", "@ref:harbour-plate"]

    def test_the_prompt_keeps_the_blockout_camera_and_layout_and_takes_only_surfaces_after(
        self, make_subject: MakeSubject, package_folder: Path
    ) -> None:
        prompt = request(exported(make_subject, package_folder), "harbour-pier-view")["input"][
            "prompt"
        ]

        assert prompt.startswith(
            "Image 1 is a grey-box blockout of this place, drawn from its floor plan. Keep its "
            "camera, its framing and the position, size, facing and count of everything in it"
        )
        assert (
            "Use Image 2 only for the materials, fittings, colours and light of this place, "
            "never for its layout or camera." in prompt
        )
        assert "The camera stands on side a" not in prompt

    def test_it_keeps_the_portrait_of_the_film_where_a_reference_is_drawn_landscape(
        self, make_subject: MakeSubject, package_folder: Path, tmp_path: Path
    ) -> None:
        over = request(exported(make_subject, package_folder), "harbour-pier-view")["input"]
        unblocked = request(exported(make_subject, tmp_path), "harbour-pier-view")["input"]

        assert (over["aspect_ratio"], unblocked["aspect_ratio"]) == ("9:16", "16:9")


class TestAViewWithoutItsBlockout:
    def test_a_blockout_not_drawn_yet_leaves_the_view_to_words_with_a_note(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        export = exported(make_subject, tmp_path)

        sent = request(export, "harbour-pier-view")["input"]
        assert sent["image_urls"] == ["@ref:harbour-plate"]
        assert sent["prompt"].startswith("The camera stands on side a")
        (note,) = notes_of(export)
        assert note.endswith("`dramakit blockout render <package> --place harbour` draws it")

    def test_a_run_that_reads_no_folder_looks_for_no_blockout(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, None)

        assert request(export, "harbour-pier-view")["input"]["image_urls"] == ["@ref:harbour-plate"]
        assert notes_of(export) == []

    def test_a_view_with_no_plan_camera_is_drawn_as_before(
        self, make_subject: MakeSubject, package_folder: Path
    ) -> None:
        plain = {**VIEW, "place_view": {**VIEW["place_view"], "plan_camera": None}}

        export = exported(make_subject, package_folder, adding("assets", plain))

        assert request(export, "harbour-pier-view")["input"]["image_urls"] == ["@ref:harbour-plate"]
