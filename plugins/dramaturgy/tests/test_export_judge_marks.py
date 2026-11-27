"""The plan tells the physical judge where each face's eyes go and which blockouts hold the set."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.export_eyeline import Gaze
from dramakit.export_judge_marks import mark_eyes
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from dramakit.package_terms import Eyes
from export_docs import Json, MakeSubject, adding, plan_of, request

ISO = "blockouts/harbour/iso.png"
CAMERA = "blockouts/harbour/pier-west.png"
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
# s03 is staged from the view, so its take and the view are drawn from the camera pier-west.
FROM_THE_CAMERA: Json = {**adding("assets", VIEW), "shots[2].place_view": "harbour-pier-view"}


def drawn(tmp_path: Path, *files: str) -> Path:
    folder = tmp_path / "-".join(["film", *(Path(each).stem for each in files)])
    for each in files:
        (folder / each).parent.mkdir(parents=True, exist_ok=True)
        (folder / each).write_bytes(b"\x89PNG\r\n\x1a\n")
    return folder


def exported(make_subject: MakeSubject, folder: Path, edits: Json = FROM_THE_CAMERA) -> Export:
    return plan_of(make_subject, edits, folders=Folders(package=folder, output=folder))


def place_of(export: Export, request_id: str) -> Json:
    place: Json = request(export, request_id)["shows"]["place"]
    return place


class TestBlockouts:
    def test_a_take_from_the_camera_names_both_blockouts(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        export = exported(make_subject, drawn(tmp_path, ISO, CAMERA))

        assert place_of(export, "s03")["blockouts"] == {
            "iso": f"@file:{ISO}",
            "camera": f"@file:{CAMERA}",
        }

    def test_the_view_itself_names_both_and_the_base_plate_only_the_iso(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        export = exported(make_subject, drawn(tmp_path, ISO, CAMERA))

        assert set(place_of(export, "harbour-pier-view")["blockouts"]) == {"iso", "camera"}
        assert place_of(export, "harbour-plate")["blockouts"] == {"iso": f"@file:{ISO}"}

    def test_a_blockout_not_drawn_yet_is_left_out(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        export = exported(make_subject, drawn(tmp_path, ISO))

        assert place_of(export, "s03")["blockouts"] == {"iso": f"@file:{ISO}"}
        assert "blockouts" not in place_of(exported(make_subject, drawn(tmp_path)), "s03")

    def test_the_blockouts_are_never_sent_to_the_generator(
        self, make_subject: MakeSubject, tmp_path: Path
    ) -> None:
        sent = request(exported(make_subject, drawn(tmp_path, ISO, CAMERA)), "s03")["input"]

        assert f"@file:{ISO}" not in str(sent)


class TestEyes:
    def test_a_face_staged_to_the_camera_is_marked_off_the_lens_after_its_face(self) -> None:
        shows: Json = {"people": [{"name": "Ella", "face": "in_frame", "voice": "@ref:l1"}]}

        mark_eyes(shows, [Gaze("Ella", Eyes.OFF_LENS)])

        assert list(shows["people"][0].items()) == [
            ("name", "Ella"),
            ("face", "in_frame"),
            ("eyes", "off_lens"),
            ("voice", "@ref:l1"),
        ]

    @pytest.mark.parametrize("eyes", [Eyes.LENS, Eyes.OFF_LENS])
    def test_only_the_people_a_gaze_names_are_marked(self, eyes: Eyes) -> None:
        shows: Json = {"people": [{"name": "Ella"}, {"name": "Tom"}]}

        mark_eyes(shows, [Gaze("Tom", eyes)])

        assert shows["people"] == [{"name": "Ella"}, {"name": "Tom", "eyes": eyes.value}]

    def test_the_take_and_its_staging_agree(self, make_subject: MakeSubject) -> None:
        edits: Json = {
            "shots[2].staging.subjects[0].eyes": "lens",
            "shots[2].staging.subjects[0].looks_at": None,
        }

        [person] = request(plan_of(make_subject, edits), "s03")["shows"]["people"]

        assert person["eyes"] == "lens"
