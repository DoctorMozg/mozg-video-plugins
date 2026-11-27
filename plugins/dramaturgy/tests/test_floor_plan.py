"""The floor plan of a place is read from the package with its pieces and cameras."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from dramakit.fields import Fields
from dramakit.floor_plan import PieceKind, PlanPoint
from dramakit.package_loader import load_package, read_package
from dramakit.place_view import read_place_view


class TestReadingTheFloorPlan:
    def test_the_example_harbour_reads_with_its_pieces_and_its_camera(
        self, examples_dir: Path
    ) -> None:
        package = load_package(examples_dir / "harbour-morning.json")

        [harbour] = package.locations
        plan = harbour.floor_plan
        assert plan is not None
        assert (plan.width_m, plan.depth_m) == (30, 20)
        fisherman = next(piece for piece in plan.pieces if piece.kind is PieceKind.PERSON)
        assert (fisherman.of, fisherman.z_m, fisherman.facing_deg) == ("fisherman", 0.6, 90)
        pier = next(piece for piece in plan.pieces if piece.id == "pier")
        assert (pier.z_m, pier.facing_deg, pier.of) == (0.0, 0.0, None)
        camera = plan.camera("pier-west")
        assert camera is not None
        assert camera.at == PlanPoint(x_m=11, y_m=8, z_m=1.6)
        assert plan.camera("nowhere") is None

    def test_a_place_without_a_plan_reads_as_none(self, examples_dir: Path) -> None:
        document = json.loads((examples_dir / "harbour-morning.json").read_text(encoding="utf-8"))
        del document["locations"][0]["floor_plan"]

        [harbour] = read_package(document, "edited", needs=None).locations

        assert harbour.floor_plan is None

    def test_a_view_names_the_camera_of_the_plan_it_is_drawn_from(self, examples_dir: Path) -> None:
        document = json.loads((examples_dir / "harbour-morning.json").read_text(encoding="utf-8"))
        edited = copy.deepcopy(document)
        plate = next(a for a in edited["assets"] if a["id"] == "harbour-plate")
        plate["place_view"] = {
            "side": "a",
            "size": "wide",
            "angle": "eye",
            "faces": "the harbour mouth",
            "plan_camera": "pier-west",
        }

        package = read_package(edited, "edited", needs=None)

        [view] = [a.place_view for a in package.assets if a.place_view is not None]
        assert view.plan_camera == "pier-west"


class TestWritingAViewBack:
    def test_the_camera_of_a_view_survives_its_json(self) -> None:
        shown = {
            "side": "b",
            "size": "close",
            "angle": "low",
            "faces": "the door",
            "plan_camera": "porch-east",
        }

        assert read_place_view(Fields(shown, "view")).as_json() == shown
