"""The anim-judge sheet: claims from a package, the parts zoomed, the tiles placed, the answer
checked, and a real sheet and record of a rendered take."""

from __future__ import annotations

import io
import json
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit import app
from animkit.errors import AnimError
from animkit.judge import (
    JudgeRecorder,
    JudgeSheetMaker,
    SheetBrief,
    Target,
    checks,
    claims_of,
    post_of,
    subjects,
    targets_of,
    zooms,
)
from animkit.masks import MaskFrame
from animkit.render import SceneRenderer
from animkit.scene import SceneReader
from PIL import Image, ImageStat

LIMB = "<rect width='10' height='40'/>"


@pytest.fixture
def office() -> dict[str, Any]:
    """A world root holding a desk and a boss whose left forearm carries its hand and a mug."""
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1.0,
        "background": "#f4efe6",
        "parts": [
            {"id": "world", "position": [0, 0]},
            {"id": "desk", "parent": "world", "position": [200, 120],
             "art": "<rect width='100' height='20' fill='#c96'/>"},
            {"id": "boss", "parent": "world", "position": [80, 40]},
            {"id": "boss_torso", "parent": "boss", "art": "<rect width='60' height='90'/>"},
            {"id": "boss_arm_l", "parent": "boss_torso", "position": [60, 5], "art": LIMB},
            {"id": "boss_fore_l", "parent": "boss_arm_l", "position": [5, 40], "art": LIMB},
            {"id": "boss_hand_l", "parent": "boss_fore_l", "position": [5, 40],
             "art": "<circle r='6'/>"},
            {"id": "boss_arm_r", "parent": "boss_torso", "position": [0, 5], "art": LIMB},
            {"id": "boss_fore_r", "parent": "boss_arm_r", "position": [5, 40], "art": LIMB},
            {"id": "mug", "parent": "boss_fore_r", "position": [5, 40],
             "art": "<rect width='8' height='10' fill='#fff'/>"},
        ],
        "tracks": [],
    }  # fmt: skip


class TestTargets:
    def test_a_holder_of_several_parts_opens_and_a_figure_stays_whole(
        self, office: dict[str, Any]
    ) -> None:
        assert subjects(SceneReader().parse(office)) == ["desk", "boss"]

    def test_hands_forearms_without_hands_and_shoulders_are_zoomed(
        self, office: dict[str, Any]
    ) -> None:
        _, targets = targets_of(SceneReader().parse(office))
        assert [t.label for t in targets] == [
            "desk",
            "boss",
            "shoulder of boss_arm_l x3",
            "hand of boss_hand_l x3",
            "shoulder of boss_arm_r x3",
            "hand of boss_fore_r x3",
        ]

    def test_a_one_piece_arm_gets_a_tile_at_its_hand_end(self, office: dict[str, Any]) -> None:
        office["parts"] = [p for p in office["parts"] if p["id"] in ("world", "boss",
                           "boss_torso", "boss_arm_l")]  # fmt: skip
        _, targets = targets_of(SceneReader().parse(office))
        ends = [t for t in targets if t.kind == "end"]
        assert [t.label for t in ends] == ["hand end of boss_arm_l x3"]
        assert ends[0].panes == targets[-2].panes


class TestHolders:
    def test_a_root_of_empty_groups_opens_like_one_without_art(
        self, office: dict[str, Any]
    ) -> None:
        office["parts"][0]["art"] = "<g/>"
        assert subjects(SceneReader().parse(office)) == ["desk", "boss"]
        office["parts"][0]["art"] = "<g><g/></g>"
        assert subjects(SceneReader().parse(office)) == ["desk", "boss"]

    def test_art_with_a_drawn_element_keeps_its_holder_closed(self, office: dict[str, Any]) -> None:
        office["parts"][0]["art"] = "<g><rect width='5' height='5'/></g>"
        assert subjects(SceneReader().parse(office)) == ["world"]

    def test_a_picture_counts_as_drawn(self, office: dict[str, Any], tmp_path: Path) -> None:
        Image.new("RGB", (4, 4)).save(tmp_path / "plate.png")
        office["parts"][0]["art"] = "<g/>"
        office["parts"][0]["image"] = "plate.png"
        scene_file = tmp_path / "scene.json"
        scene_file.write_text(json.dumps(office))
        assert subjects(SceneReader().read(scene_file)) == ["world"]

    def test_the_shoulder_dot_grows_with_the_scale_of_the_arm_and_its_ancestors(
        self, office: dict[str, Any]
    ) -> None:
        def radius(scales: dict[str, float]) -> float:
            parts = [{**p, **({"scale": scales[p["id"]]} if p["id"] in scales else {})}
                     for p in office["parts"]]  # fmt: skip
            panes, _ = targets_of(SceneReader().parse({**office, "parts": parts}))
            return next(p.pivot for p in panes if p.pivot)

        plain = radius({})
        assert radius({"boss": 0.1}) == pytest.approx(plain * 10)
        assert radius({"boss": 0.5, "world": 0.5, "boss_arm_l": 0.5}) == pytest.approx(plain * 8)


def frame(boxes: list[tuple[int, int, int, int] | None]) -> MaskFrame:
    """A 100 x 50 mask frame whose panes are white over the given boxes."""
    panes = []
    for box in boxes:
        pixels = bytearray(100 * 50)
        if box is not None:
            for y in range(box[1], box[3]):
                pixels[y * 100 + box[0] : y * 100 + box[2]] = b"\xff" * (box[2] - box[0])
        panes.append(bytes(pixels))
    return MaskFrame(100, 50, tuple(panes))


class TestZooms:
    def test_tiles_are_placed_in_take_pixels_and_the_set_is_left_out(self) -> None:
        targets = [Target("room", (0,), "part"), Target("boss", (1,), "part"),
                   Target("hand", (2,), "hand"), Target("shoulder", (3, 4), "shoulder"),
                   Target("gone", (5,), "hand"), Target("end", (6, 7), "end")]  # fmt: skip
        found = zooms(
            frame([(0, 0, 100, 50), (10, 10, 30, 40), (40, 20, 50, 30), (60, 10, 70, 40),
                   (64, 24, 66, 26), None, (60, 10, 70, 40), (61, 11, 63, 13)]),
            targets, (200, 100),
        )  # fmt: skip
        assert [(z.label, z.zoom) for z in found] == [
            ("boss", 1), ("hand", 3), ("shoulder", 3), ("end", 3)
        ]  # fmt: skip
        boss, hand, shoulder, end = (z.box for z in found)
        # The arm spans x 120 to 140 and y 20 to 80 with its joint near the top left corner.
        assert end[0] < 140 < end[2]
        assert end[1] < 80 < end[3]
        assert end[1] > 50
        assert boss == (16, 14, 65, 87)
        assert hand == (68, 28, 113, 73)
        assert (shoulder[0] + shoulder[2]) / 2 == pytest.approx(130, abs=1)
        assert (shoulder[1] + shoulder[3]) / 2 == pytest.approx(50, abs=1)


class TestChecks:
    def test_a_text_part_at_a_border_is_flagged_with_the_edges_it_touches(self) -> None:
        targets = [Target("slip", (0,), "text"), Target("label", (1,), "text"),
                   Target("note", (2,), "text"), Target("gone", (3,), "text"),
                   Target("boss", (4,), "part")]  # fmt: skip
        found = checks(
            frame([(0, 10, 40, 20), (10, 10, 40, 20), (60, 0, 100, 50), None, (0, 0, 100, 50)]),
            targets,
        )
        assert found == [
            "slip, which carries text, runs past the left edge",
            "note, which carries text, runs past the top and right and bottom edges",
        ]

    def test_text_parts_get_a_mask_pane_and_no_zoom_tile(self, office: dict[str, Any]) -> None:
        office["parts"].append(
            {"id": "sign", "parent": "desk", "position": [0, 0], "art": "<text>HELLO</text>"}
        )
        office["parts"].append(
            {"id": "plain", "parent": "desk", "text": {"content": "Hi", "size": 12}}
        )
        scene = SceneReader().parse(office)
        panes, targets = targets_of(scene)
        texts = [t for t in targets if t.kind == "text"]
        assert [t.label for t in texts] == ["sign", "plain"]
        assert [panes[t.panes[0]].target for t in texts] == ["sign", "plain"]
        assert all(panes[t.panes[0]].solo and not panes[t.panes[0]].subtree for t in texts)
        assert zooms(frame([None] * len(panes)), targets, (200, 100)) == []


class TestClaims:
    def test_the_brief_gives_claims_constraints_legal_lines_and_the_brand(
        self, tmp_path: Path
    ) -> None:
        package = tmp_path / "package.json"
        package.write_text(json.dumps({"brief": {
            "claims": ["Backups every hour"], "constraints": ["Name no country"],
            "legal": [{"id": "terms", "text": "Terms apply."}], "brand": {"name": "Acme"},
        }}))  # fmt: skip
        assert claims_of(package) == (
            "claim: Backups every hour",
            "constraint: Name no country",
            "legal line, shown word for word: Terms apply.",
            "brand, spelled exactly: Acme",
        )

    def test_an_unreadable_package_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(AnimError, match=r"the package .*missing\.json cannot be read"):
            claims_of(tmp_path / "missing.json")


class TestPost:
    @pytest.fixture
    def package(self, tmp_path: Path) -> Path:
        overlays = [
            {"id": "a", "kind": "on_screen_text", "text": "BASED ON\nREAL EVENTS",
             "range_s": {"start_s": 10.0, "end_s": 16.0}, "rendered_in": "post"},
            {"id": "b", "kind": "caption", "text": "early", "range_s": {"start_s": 0, "end_s": 9}},
            {"id": "c", "kind": "logo", "range_s": {"start_s": 12.0, "end_s": 20.0}},
            {"id": "d", "kind": "title", "text": "no range"},
        ]  # fmt: skip
        file = tmp_path / "package.json"
        file.write_text(json.dumps({"overlays": overlays}))
        return file

    def test_overlays_that_overlap_the_take_are_listed_in_take_seconds(self, package: Path) -> None:
        # The take runs 11 to 15 s of the film: a is clipped to it, c starts a second in.
        assert post_of(package, 11.0, 4.0) == (
            "0.00-4.00 s, on_screen_text: BASED ON REAL EVENTS",
            "1.00-4.00 s, logo",
        )

    def test_an_overlay_that_ends_where_the_take_starts_is_left_out(self, package: Path) -> None:
        assert post_of(package, 16.0, 2.0) == ("0.00-2.00 s, logo",)
        assert post_of(package, 20.0, 2.0) == ()

    def test_a_package_without_overlays_has_none(self, tmp_path: Path) -> None:
        file = tmp_path / "package.json"
        file.write_text("{}")
        assert post_of(file, 0.0, 5.0) == ()

    def test_an_unreadable_package_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(AnimError, match=r"the package .*missing\.json cannot be read"):
            post_of(tmp_path / "missing.json", 0.0, 1.0)


class TestSheetFlags:
    def test_at_without_a_package_is_refused(self, tmp_path: Path) -> None:
        argv = ["judge", "sheet", "t.mp4", "--out", str(tmp_path / "s"), "--at", "3"]
        errors = io.StringIO()
        assert app.main(argv, io.StringIO(), errors) == app.EXIT_FAILED
        assert "--at needs --package" in errors.getvalue()


SHEET = {
    "sheet": "AJ-0123456789", "take": "/t.mp4", "duration_s": 2.0, "size": [320, 180],
    "every_s": 0.5, "script": None, "claims": [], "notes": [], "questions": ["Q1", "Q2"],
    "frames": [{"frame": "F1", "t_s": 0.0, "file": "f001.jpg", "zooms": "z001.jpg",
                "tiles": ["boss"]}],
}  # fmt: skip


@pytest.fixture
def sheet(tmp_path: Path) -> Path:
    (tmp_path / "sheet.json").write_text(json.dumps(SHEET))
    return tmp_path


def answer(**changes: object) -> str:
    found = {
        "sheet": "AJ-0123456789",
        "checked": {"Q1": "pass", "Q2": "fail"},
        "findings": [
            {"q": "Q2", "t_s": 0.5, "where": "left sleeve", "what": "a minor seam",
             "severity": "minor", "frame": "F1"},
            {"q": "Q2", "t_s": 1.0, "where": "right hand", "what": "a second hand",
             "severity": "major", "frame": "Z1.1"},
        ],
        "summary": "One doubled hand.",
    }  # fmt: skip
    return json.dumps({**found, **changes})


class TestRecord:
    def test_a_sound_answer_is_kept_with_the_worst_finding_first(self, sheet: Path) -> None:
        verdict = JudgeRecorder().record(sheet, answer())
        assert verdict.lines() == [
            "sheet AJ-0123456789: Q1 pass, Q2 fail",
            "major Q2 at 1.00 s (Z1.1, right hand): a second hand",
            "minor Q2 at 0.50 s (F1, left sleeve): a minor seam",
            "One doubled hand.",
        ]
        assert len(verdict.blocking()) == 1
        assert json.loads((sheet / "verdict.json").read_text())["summary"] == "One doubled hand."

    def test_every_fault_of_a_bad_answer_is_named_at_once(self, sheet: Path) -> None:
        bad = answer(
            sheet="AJ-other",
            checked={"Q1": "pass", "Q3": "fail"},
            findings=[{"q": "Q1", "t_s": 9.0, "where": "x", "what": "y", "severity": "huge",
                       "frame": "Z1.2"}],
        )  # fmt: skip
        with pytest.raises(AnimError) as refused:
            JudgeRecorder().record(sheet, bad)
        message = str(refused.value)
        for fault in ("sheet is 'AJ-other'", "checked.Q2 is None", "checked.Q3 names no question",
                      "severity is 'huge'", "frame is 'Z1.2'", "t_s is 9.0",
                      "under Q1, which is checked pass"):  # fmt: skip
            assert fault in message
        assert not (sheet / "verdict.json").exists()


@requires_tools
class TestJudgeCommands:
    def test_a_rendered_take_gets_a_sheet_and_a_recorded_verdict(
        self, office: dict[str, Any], tmp_path: Path
    ) -> None:
        scene_file = tmp_path / "office.json"
        scene_file.write_text(json.dumps(office))
        take = SceneRenderer().render(SceneReader().read(scene_file), tmp_path / "take.mp4").path
        out = tmp_path / "sheet"
        printed = io.StringIO()
        argv = ["judge", "sheet", str(take), "--scene", str(scene_file), "--out", str(out)]
        assert app.main(argv, printed, io.StringIO()) == app.EXIT_OK

        sheet = json.loads((out / "sheet.json").read_text())
        assert [row["source_frame"] for row in sheet["frames"]] == [0, 12, 23]
        assert [row["t_s"] for row in sheet["frames"]] == [0.0, 0.5, 23 / 24]
        assert sheet["frames"][0]["tiles"][:2] == ["desk", "boss"]
        assert (out / "frames" / "f001.jpg").is_file()
        assert (out / "frames" / "z001.jpg").is_file()
        assert "Q8 other" in (out / "sheet.md").read_text()

        clean = {"sheet": sheet["sheet"], "checked": {f"Q{i}": "pass" for i in range(1, 9)},
                 "findings": [], "summary": "Nothing to stop at."}  # fmt: skip
        reply = tmp_path / "answer.json"
        reply.write_text(json.dumps(clean))
        printed = io.StringIO()
        argv = ["judge", "record", str(out), "--answer", str(reply)]
        assert app.main(argv, printed, io.StringIO()) == app.EXIT_OK
        assert printed.getvalue().endswith("Nothing to stop at.\n")

    def test_a_take_at_a_film_second_lists_its_post_and_facts(
        self, office: dict[str, Any], tmp_path: Path
    ) -> None:
        scene_file = tmp_path / "office.json"
        scene_file.write_text(json.dumps(office))
        take = SceneRenderer().render(SceneReader().read(scene_file), tmp_path / "take.mp4").path
        package = tmp_path / "package.json"
        package.write_text(json.dumps({"overlays": [
            {"id": "a", "kind": "title", "text": "Hello", "range_s": {"start_s": 4.5, "end_s": 7}},
        ]}))  # fmt: skip
        facts = tmp_path / "facts.txt"
        facts.write_text("the Boss has no mouth by design\n\n")
        out = tmp_path / "sheet"
        argv = ["judge", "sheet", str(take), "--out", str(out), "--package", str(package),
                "--at", "4", "--facts", str(facts)]  # fmt: skip
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK

        sheet = json.loads((out / "sheet.json").read_text())
        assert sheet["film_start_s"] == 4.0
        assert sheet["post"] == ["0.50-1.00 s, title: Hello"]
        assert sheet["facts"] == ["the Boss has no mouth by design"]
        text = (out / "sheet.md").read_text()
        assert "This take starts at 4 s of the film." in text
        assert "## Added in post\n\n- 0.50-1.00 s, title: Hello" in text
        assert "## Design facts and rulings\n\n- the Boss has no mouth by design" in text

    def test_text_running_past_the_edge_is_a_check_on_its_frames(
        self, office: dict[str, Any], tmp_path: Path
    ) -> None:
        office["parts"].append(
            {"id": "slip", "parent": "world", "position": [-30, 60],
             "art": "<text font-size='30' y='30'>REFUND</text>"}
        )  # fmt: skip
        scene_file = tmp_path / "office.json"
        scene_file.write_text(json.dumps(office))
        take = SceneRenderer().render(SceneReader().read(scene_file), tmp_path / "take.mp4").path
        out = tmp_path / "sheet"
        argv = ["judge", "sheet", str(take), "--scene", str(scene_file), "--out", str(out)]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK

        rows = json.loads((out / "sheet.json").read_text())["frames"]
        assert rows[0]["checks"] == ["slip, which carries text, runs past the left edge"]
        assert (
            "; check: slip, which carries text, runs past the left edge"
            in (out / "sheet.md").read_text()
        )

    @pytest.mark.parametrize(("step", "indices"), [("0.5", [0, 12, 24, 36, 47]),
                                                   ("0.03", list(range(48)))])  # fmt: skip
    def test_each_frame_is_the_picture_at_its_time(
        self, tmp_path: Path, step: str, indices: list[int]
    ) -> None:
        take = tmp_path / "count.mp4"
        lavfi = "color=black:s=64x64:r=24:d=2,format=gray,geq=lum='N*5'"
        tool = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", lavfi, "-pix_fmt", "yuv420p"]
        subprocess.run([*tool, str(take)], check=True)
        out = tmp_path / "sheet"
        argv = ["judge", "sheet", str(take), "--out", str(out), "--every", step]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK

        rows = json.loads((out / "sheet.json").read_text())["frames"]
        assert [row["source_frame"] for row in rows] == indices
        assert [row["t_s"] for row in rows] == [index / 24 for index in indices]
        for row in rows:
            grey = ImageStat.Stat(Image.open(out / "frames" / row["file"])).mean[0]
            assert grey == pytest.approx(row["t_s"] * 24 * 5, abs=2), row

    def test_a_cut_without_a_scene_gets_frames_and_no_zooms(
        self, office: dict[str, Any], tmp_path: Path
    ) -> None:
        scene_file = tmp_path / "office.json"
        scene_file.write_text(json.dumps(office))
        take = SceneRenderer().render(SceneReader().read(scene_file), tmp_path / "cut.mp4").path
        out = tmp_path / "sheet"
        argv = ["judge", "sheet", str(take), "--out", str(out), "--every", "0.25"]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK

        rows = json.loads((out / "sheet.json").read_text())["frames"]
        assert len(rows) == 5
        assert all(row["zooms"] is None and row["tiles"] == [] for row in rows)
        assert sorted(p.name for p in (out / "frames").iterdir())[0] == "f001.jpg"
        assert not list((out / "frames").glob("z*.jpg"))

    def test_a_variable_rate_cut_uses_the_decoded_frame_timestamps(self, tmp_path: Path) -> None:
        take = tmp_path / "vfr.mp4"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             "testsrc2=size=64x64:rate=24", "-vf", "setpts=N*N",
             "-frames:v", "4", "-fps_mode", "vfr", str(take)],
            check=True, timeout=60,
        )  # fmt: skip
        out = tmp_path / "sheet"

        JudgeSheetMaker().make(take, None, out, SheetBrief(every_s=0.01))

        rows = json.loads((out / "sheet.json").read_text())["frames"]
        assert [(row["source_frame"], row["t_s"]) for row in rows] == [
            (index, index * index / 24) for index in range(4)
        ]

    def test_event_neighbors_and_masks_use_the_same_ntsc_frames(
        self, office: dict[str, Any], tmp_path: Path
    ) -> None:
        rate = Fraction(24000, 1001)
        office["fps"] = str(rate)
        office["parts"].append(
            {"id": "slip", "parent": "world", "position": [100, 60],
             "art": "<text font-size='30' y='30' fill='red'>REFUND</text>"}
        )  # fmt: skip
        office["tracks"] = [
            {"part": "slip", "prop": "x", "keys": [
                {"t": 0, "v": 100, "hold": True},
                {"t": float(7 / rate), "v": -30, "hold": True},
                {"t": float(8 / rate), "v": 100, "hold": True},
            ]},
        ]  # fmt: skip
        scene = SceneReader().parse(office)
        take = SceneRenderer().render(scene, tmp_path / "take.mp4").path
        out = tmp_path / "sheet"

        JudgeSheetMaker().make(take, scene, out, SheetBrief())

        rows = json.loads((out / "sheet.json").read_text())["frames"]
        by_index = {row["source_frame"]: row for row in rows}
        assert set(by_index) >= {0, 6, 7, 8, 9, 23}
        assert by_index[7]["t_s"] == float(7 / rate)
        assert by_index[7]["checks"] == ["slip, which carries text, runs past the left edge"]
        assert by_index[6]["checks"] == by_index[8]["checks"] == []
        image = Image.open(out / "frames" / by_index[7]["file"]).convert("RGB")
        pixels = image.crop((0, 60, 20, 90)).tobytes()
        assert any(
            pixels[index] > 2 * max(pixels[index + 1 : index + 3])
            for index in range(0, len(pixels), 3)
        )

    def test_a_failed_extraction_leaves_no_sheet(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        take = tmp_path / "take.mp4"
        take.write_bytes(b"take")
        out = tmp_path / "review" / "sheet"
        monkeypatch.setattr(
            "animkit.judge.ffprobe",
            lambda _: {"width": 64, "height": 64, "frames": 2, "fps": 24, "duration_s": 0.08},
        )

        def interrupted(_take: Path, folder: Path, *_args: object) -> None:
            (folder / "f001.jpg").write_bytes(b"interrupted")
            raise AnimError("decoder failed")

        maker = JudgeSheetMaker()
        monkeypatch.setattr(maker, "_frames", interrupted)
        with pytest.raises(AnimError, match="decoder failed"):
            maker.make(take, None, out, SheetBrief())
        assert not out.exists()
