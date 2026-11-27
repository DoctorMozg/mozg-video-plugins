"""The sketch plan: a cheap picture of each shot for the review page, the shots new or changed
since the last approval, and never a picture that a take or a plate starts from."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from dramakit.export_model import Export
from dramakit.export_pair import build_exports
from dramakit.export_refs import Folders
from dramakit.export_sketches import EDIT, GENERATE, build_sketch_plan
from dramakit.package import Package
from dramakit.page_changes import Approvals
from dramakit.page_shots import shot_cards
from dramakit.review_page_io import ReviewFolder
from export_docs import NOW, MakeSubject, ids, problem_lines, requests
from fixtures_package import MakePackage, WritePackage

FILM = "HarbourMorning"
PLATE = f"{FILM}/media/plates/harbour-plate-t1.png"

Sketch = Callable[..., Export]


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    """The package in tmp_path, the plan in the film's drama/export/r1 as the skills write it."""
    return Folders(tmp_path, tmp_path / FILM / "drama" / "export" / "r1")


@pytest.fixture
def review(tmp_path: Path) -> ReviewFolder:
    return ReviewFolder.of_film(tmp_path / FILM)


@pytest.fixture
def harbour_film(make_package: MakePackage) -> Callable[..., Package]:
    def make(edits: Mapping[str, object] | None = None) -> Package:
        return make_package({"brief.film_folder": FILM, **(edits or {})})

    return make


@pytest.fixture
def sketch(harbour_film: Callable[..., Package], folders: Folders) -> Sketch:
    def run(edits: Mapping[str, object] | None = None) -> Export:
        return build_sketch_plan(harbour_film(edits), folders)

    return run


def approve(package: Package, review: ReviewFolder, gate: str = "G4") -> None:
    Approvals(review).record(gate, NOW, shot_cards(package, review, {}).cards)


class TestWhichShots:
    def test_before_any_approval_every_generated_shot_is_sketched(self, sketch: Sketch) -> None:
        made = sketch()

        assert made.ok
        assert ids(made) == ["s01", "s02", "s03", "s04"]

    def test_after_an_approval_only_the_new_and_changed_shots_are(
        self, sketch: Sketch, harbour_film: Callable[..., Package], review: ReviewFolder
    ) -> None:
        approve(harbour_film(), review)

        made = sketch(
            {"shots[2].action": "The fisherman waves from the boat.", "shots[3].id": "s05"}
        )

        assert ids(made) == ["s03", "s05"]

    def test_with_nothing_changed_there_is_nothing_to_sketch(
        self, sketch: Sketch, harbour_film: Callable[..., Package], review: ReviewFolder
    ) -> None:
        approve(harbour_film(), review)

        made = sketch()

        assert problem_lines(made) == [
            "shots: no generated shot is new or changed since the last approval"
        ]

    def test_a_shot_that_is_no_generated_take_is_not_sketched(self, sketch: Sketch) -> None:
        made = sketch({"shots[0].origin": "title"})

        assert ids(made) == ["s02", "s03", "s04"]

    def test_an_animated_shot_is_not_sketched_on_fal(self, sketch: Sketch) -> None:
        made = sketch(
            {"shots[1].engine": "animated", "shots[1].animation": {"technique": "motion"}}
        )

        assert ids(made) == ["s01", "s03", "s04"]

    def test_a_shot_with_no_action_is_left_out_and_said(self, sketch: Sketch) -> None:
        made = sketch({"shots[1].action": None})

        assert ids(made) == ["s01", "s03", "s04"]
        assert [(part.path, part.reason) for part in made.left_out] == [
            ("shots[1]", "a shot with no action has nothing to sketch")
        ]


class TestTheRequests:
    def test_a_sketch_is_a_cheap_picture_in_the_review_folder(self, sketch: Sketch) -> None:
        [first, *_] = requests(sketch())

        assert first == {
            "id": "s01",
            "kind": "image",
            "endpoint": GENERATE,
            "input": {
                "prompt": first["input"]["prompt"],
                "aspect_ratio": "9:16",
                "resolution": "1K",
                "num_images": 1,
                "output_format": "png",
            },
            "out": "review/sketches",
        }

    def test_the_prompt_is_the_shot_its_camera_and_the_film_style(self, sketch: Sketch) -> None:
        prompt = requests(sketch())[0]["input"]["prompt"]

        assert prompt.startswith("Mist lies on flat water and the sun clears it;")
        assert "Camera: wide, eye level." in prompt
        assert prompt.endswith("photographed like a calm documentary.")

    def test_the_plan_has_an_id_of_its_own_and_the_film_folder_of_the_plan(
        self, sketch: Sketch
    ) -> None:
        document = sketch().document

        assert document["plan_id"] == "harbour-morning-sketches"
        assert document["film_folder"] == "../../.."

    def test_a_plate_on_disk_is_started_from(self, sketch: Sketch, tmp_path: Path) -> None:
        kept = {"assets[0].source": "user", "assets[0].generated": True, "assets[0].file": PLATE}
        (tmp_path / PLATE).parent.mkdir(parents=True)
        (tmp_path / PLATE).write_bytes(b"picture")

        request = requests(sketch(kept))[0]

        assert request["endpoint"] == EDIT
        assert request["input"]["image_urls"] == [
            "@file:../../../media/plates/harbour-plate-t1.png"
        ]
        assert request["input"]["prompt"].startswith("Image 1 is the location plate of ")

    def test_a_plate_not_on_disk_yet_leaves_words_alone(self, sketch: Sketch) -> None:
        kept = {"assets[0].source": "user", "assets[0].file": PLATE}

        request = requests(sketch(kept))[0]

        assert request["endpoint"] == GENERATE
        assert "image_urls" not in request["input"]


class TestRefusals:
    def test_a_package_that_names_no_film_cannot_be_sketched(
        self, make_package: MakePackage, folders: Folders
    ) -> None:
        made = build_sketch_plan(make_package({"brief.film_folder": None}), folders)

        assert [problem.path for problem in made.problems] == ["brief.film_folder"]
        assert requests(made) == []

    def test_a_ratio_the_endpoint_does_not_draw_is_refused(self, sketch: Sketch) -> None:
        made = sketch({"brief.aspect_ratio": "2.39:1"})

        assert [problem.path for problem in made.problems] == ["brief.aspect_ratio"]


class TestTheCommand:
    def test_the_plan_is_written_and_a_second_is_never_written_over_it(
        self, run_dramakit: Callable[..., tuple[int, str, str]], write_package: WritePackage
    ) -> None:
        package = write_package({"brief.film_folder": FILM})
        out = package.parent / "sketch_plan.json"

        status, said, _ = run_dramakit("package", "export", str(package), "--sketch-plan", str(out))
        again, _, _ = run_dramakit("package", "export", str(package), "--sketch-plan", str(out))

        assert status == 0
        assert "4 requests (4 image)" in said
        assert json.loads(out.read_text(encoding="utf-8"))["plan_id"] == "harbour-morning-sketches"
        assert again == 3


def test_no_export_for_the_takes_cites_the_review_folder(
    make_subject: MakeSubject,
    harbour_film: Callable[..., Package],
    review: ReviewFolder,
    folders: Folders,
) -> None:
    # The sketches and the approvals are on disk, so an export that read them would show it.
    approve(harbour_film(), review)
    (review.root / "sketches").mkdir()
    (review.root / "sketches" / "s01-t1.png").write_bytes(b"picture")

    made = build_exports(make_subject({"brief.film_folder": FILM}), NOW, folders)

    for export in (made.plan, made.manifest):
        assert "review/" not in json.dumps(export.document)
