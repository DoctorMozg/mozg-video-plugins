"""`animkit migrate`: a version 1 scene rewritten to the node rule of version 2."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from animkit import app
from animkit.migrate import FileMigration, SceneMigration, StageMigration
from animkit.scene import SceneReader
from animkit.scene_model import SceneError
from animkit.stage_model import StageReader
from stage_builders import save_stage, stage_folder

ART = '<rect width="4" height="4"/>'


def v1(**extra: object) -> dict[str, Any]:
    scene: dict[str, Any] = {
        "scene_version": 1,
        "size": [320, 180],
        "fps": 24,
        "duration_s": 2,
        "parts": [
            {"id": "base", "at": [100, 50], "rotate": 10, "scale": 2, "art": ART},
            {"id": "arm", "parent": "base", "art": ART},
        ],
    }
    scene.update(extra)
    return scene


def migrated(scene: dict[str, Any]) -> dict[str, Any]:
    return SceneMigration().run(scene).document


def keys(*values: float) -> list[dict[str, float]]:
    return [{"t": float(i), "v": v} for i, v in enumerate(values)]


class TestTheParts:
    def test_at_becomes_position_and_a_part_without_one_stays_without(self) -> None:
        parts = migrated(v1())["parts"]

        assert parts[0]["position"] == [100, 50]
        assert "at" not in parts[0]
        assert "position" not in parts[1]

    def test_the_file_given_is_left_as_it_was(self) -> None:
        scene = v1()

        migrated(scene)

        assert scene == v1()


class TestTheKeys:
    @pytest.mark.parametrize(
        ("prop", "given", "held"),
        [("x", (0, 30), [100, 130]), ("y", (-5, 5), [45, 55]), ("rotate", (0, -20), [10, -10]),
         ("scale", (1, 1.5), [2, 3]), ("opacity", (0, 1), [0, 1])],
    )  # fmt: skip
    def test_each_key_holds_the_value_rest_and_change_made(
        self, prop: str, given: tuple[float, ...], held: list[float]
    ) -> None:
        scene = v1(tracks=[{"part": "base", "prop": prop, "keys": keys(*given)}])

        done = migrated(scene)

        assert [key["v"] for key in done["tracks"][0]["keys"]] == held

    def test_a_follow_track_and_the_camera_keep_their_values(self) -> None:
        tracks = [
            {"part": "arm", "prop": "rotate", "follow": {"part": "base", "lag_s": 0.1}},
            {"part": "camera", "prop": "x", "keys": keys(0, 40)},
        ]

        done = migrated(v1(tracks=tracks))

        assert done["tracks"] == tracks
        assert done["scene_version"] == 2

    def test_a_move_holds_its_values_and_a_scale_drift_grows_with_the_rest(self) -> None:
        actions = [
            {"do": "move", "part": "base", "prop": "x", "from": 0, "to": 50, "start": 0, "end": 1,
             "hold_drift": 4},
            {"do": "move", "part": "base", "prop": "scale", "from": 1, "to": 2, "start": 0,
             "end": 1, "hold_drift": 0.1},
            {"do": "move", "part": "camera", "prop": "x", "from": 0, "to": 9, "start": 0, "end": 1},
        ]  # fmt: skip

        done = migrated(v1(actions=actions))["actions"]

        assert (done[0]["from"], done[0]["to"], done[0]["hold_drift"]) == (100, 150, 4)
        assert (done[1]["from"], done[1]["to"], done[1]["hold_drift"]) == (2, 4, 0.2)
        assert (done[2]["from"], done[2]["to"]) == (0, 9)


class TestARefusal:
    def test_a_file_already_at_version_2_is_refused(self) -> None:
        with pytest.raises(SceneError, match="only a scene_version 1 file is migrated, got 2"):
            migrated(v1(scene_version=2))


class TestTheCommand:
    @pytest.fixture
    def old(self, tmp_path: Path) -> Path:
        path = tmp_path / "shot.json"
        path.write_text(json.dumps(v1(tracks=[{"part": "base", "prop": "x", "keys": keys(0, 30)}])))
        return path

    def run(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = app.main(["migrate", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    def test_it_rewrites_the_file_keeps_version_1_beside_it_and_the_result_reads(
        self, old: Path
    ) -> None:
        before = old.read_text()

        status, out, _ = self.run(str(old))

        assert status == 0
        assert (old.parent / "shot.v1.json").read_text() == before
        assert SceneReader().read(old).parts[0].position == (100, 50)
        assert out.splitlines()[-1].endswith(
            "version 1 kept as " + str(old.parent / "shot.v1.json")
        )

    @pytest.mark.parametrize("failure", ["write_text", "replace"])
    def test_interrupted_migration_preserves_source(
        self, old: Path, monkeypatch: pytest.MonkeyPatch, failure: str
    ) -> None:
        before = old.read_bytes()

        def fail(path: Path, *args: object, **kwargs: object) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(Path, failure, fail)
        with pytest.raises(OSError, match="disk full"):
            FileMigration(old).run()
        assert old.read_bytes() == before
        assert set(old.parent.iterdir()) <= {old, FileMigration(old).kept}
        if FileMigration(old).kept.exists():
            assert FileMigration(old).kept.read_bytes() == before

    def test_a_dry_run_lists_the_changes_and_writes_nothing(self, old: Path) -> None:
        before = old.read_text()

        status, out, _ = self.run(str(old), "--dry-run")

        assert status == 0
        assert "tracks[0] (base.x): keys now hold the value" in out
        assert old.read_text() == before
        assert not (old.parent / "shot.v1.json").exists()

    def test_a_kept_file_already_there_is_never_overwritten(self, old: Path) -> None:
        (old.parent / "shot.v1.json").write_text("mine")

        status, _, err = self.run(str(old))

        assert status == 1
        assert "shot.v1.json is already there" in err
        assert (old.parent / "shot.v1.json").read_text() == "mine"

    def test_a_reader_refuses_version_1_and_names_the_command(self, old: Path) -> None:
        with pytest.raises(SceneError, match=r"got 1; `animkit migrate FILE` rewrites it"):
            SceneReader().read(old)


def stage_v1(*objects: dict[str, Any]) -> dict[str, Any]:
    return {"stage_version": 1, "objects": list(objects)}


def moved(stage: dict[str, Any]) -> dict[str, dict[str, Any]]:
    objects: list[dict[str, Any]] = StageMigration().run(stage).document["objects"]  # type: ignore[assignment]
    return {item["id"]: item for item in objects}


BASE = {"id": "table", "kind": "box", "size": [1.6, 0.75, 0.9]}


class TestAStage:
    def test_at_and_lift_become_a_position_and_the_turns_one_rotate(self) -> None:
        table = moved(stage_v1(BASE | {"at": [1, 2], "lift": 0.1, "faces": 30, "pitch": 5}))[
            "table"
        ]

        assert (table["position"], table["rotate"]) == ([1, 0.1, 2], [5, 30, 0])
        assert not {"at", "lift", "faces", "pitch"} & table.keys()

    @pytest.mark.parametrize(
        ("side", "position"),
        [("left", [-0.1, 0.0, 0.3]), ("right", [0.1, 0.0, 0.3]), ("back", [0.3, 0.0, -0.1]),
         ("front", [0.3, 0.0, 0.1])],
    )  # fmt: skip
    def test_an_against_offset_lands_on_the_axes_of_its_side(
        self, side: str, position: list[float]
    ) -> None:
        crate = {"id": "crate", "kind": "box", "size": [0.4, 0.4, 0.4], "against": "table",
                 "side": side, "offset": [0.3, 0.1]}  # fmt: skip

        done = moved(stage_v1(BASE | {"at": [0, 0]}, crate))["crate"]

        assert (done["against"], done["position"]) == ("table", position)

    def test_keys_split_into_channels_and_a_child_shrinks_by_its_supports_scale(self) -> None:
        cup = {"id": "cup", "kind": "cylinder", "size": [0.1, 0.1, 0.1], "on": "table",
               "offset": [0.4, 0.2], "lift": 0.2, "scale": 1.0,
               "keys": [{"t": 1, "offset": [0.8, 0], "lift": 0, "faces": 90,
                         "scale": 3}]}  # fmt: skip

        done = moved(stage_v1(BASE | {"at": [0, 0], "scale": 2}, cup))["cup"]

        assert (done["position"], done["scale"]) == ([0.2, 0.1, 0.1], 0.5)
        assert done["keys"] == [{"t": 1, "x": 0.4, "y": 0.0, "z": 0.0, "yaw": 90, "scale": 1.5}]

    def test_a_card_turned_by_a_number_stops_facing_the_camera(self) -> None:
        card = {"id": "card", "kind": "card", "image": "a.png", "height": 1, "at": [0, 0]}

        done = moved(stage_v1(card | {"faces": 15}, card | {"id": "other"}))

        assert (done["card"]["faces"], done["card"]["rotate"]) == (None, [0, 15, 0])
        assert "faces" not in done["other"]

    def test_a_pivot_off_the_base_centre_moves_the_position_to_it(self) -> None:
        lever = BASE | {"at": [1, 0], "faces": 90, "pivot": [0.5, 0, 0]}

        done = moved(stage_v1(lever))["table"]

        # The back edge, 0.45 m behind the base centre, turned a quarter to the left of it.
        assert done["position"] == pytest.approx([0.55, 0, 0])

    def test_the_notes_name_each_child_and_a_support_that_turns(self) -> None:
        crate = {"id": "crate", "kind": "box", "size": [0.4, 0.4, 0.4], "on": "table"}

        notes = StageMigration().run(stage_v1(BASE | {"at": [0, 0], "faces": 20}, crate)).notes

        assert notes == (
            "crate: now a child of table",
            "crate: table turns, and crate now turns with it",
        )

    def test_a_stage_already_at_version_2_is_refused(self) -> None:
        with pytest.raises(SceneError, match="only a stage_version 1 file is migrated, got 2"):
            StageMigration().run({"stage_version": 2, "objects": []})

    def test_the_command_rewrites_a_stage_file_that_then_reads(self, tmp_path: Path) -> None:
        path = save_stage(tmp_path, v1_stage(tmp_path))

        status = app.main(["migrate", str(path)], io.StringIO(), io.StringIO())

        assert status == 0
        crate = StageReader().read(path).objects[1]
        assert (crate.place.parent, crate.place.rests, crate.place.side) == (
            "house",
            "against",
            "left",
        )
        assert json.loads(path.with_name(f"{path.stem}.v1.json").read_text())["stage_version"] == 1


def v1_stage(folder: Path) -> dict[str, Any]:
    """The builder stage written back in the version 1 shape."""
    stage = stage_folder(folder)
    stage["stage_version"] = 1
    stage["objects"][0]["at"] = [0, 0]
    puppet = stage["objects"][3]
    x, _, z = puppet.pop("position")
    puppet["at"] = [x, z]
    return stage
