"""Skin colour across the cuts of a bound manifest, on synthetic takes whose skin band and faces
are known: a hue turn, a steady skin, sides that cannot tell, and the command around it."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit.cut_skin import (
    CHROMA_MIN,
    HUE_LIMIT_DEG,
    MIN_FACE_PX,
    Skin,
    SkinCheck,
    execute_skin,
    hue_turn,
)
from dvrkit.faces import FaceBox, Picture
from dvrkit.master_frames import Rgb, Shape
from dvrkit.picture_metrics import lab
from dvrkit.probe import MediaFacts as FileFacts
from dvrkit.probe import ProbeError, Rate, VideoFacts
from manifest_docs import Doc, fake_sha256, manifest, shot

WIDTH, HEIGHT = 64, 36
# Not a grey: the detector must get the picture as BGR, which a grey would not show.
GROUND = (90, 80, 70)
WARM = (200, 150, 120)
# The same skin turned toward red, and a turn too small to report.
RED = (205, 135, 140)
NEAR = (200, 150, 124)
# A grey skin (chroma about 2) and a pale one just over the chroma limit.
GREY = (150, 148, 146)
PALE = (180, 165, 152)
POINTS = ((20.0, 10.0), (30.0, 10.0), (25.0, 14.0), (21.0, 20.0), (29.0, 20.0))
# The box is wider than the picture's band: only its width is judged, the band comes from points.
FACE_PX = 60.0


def face_at(shift: float, width: float = FACE_PX) -> FaceBox:
    points = tuple((x + shift, y) for x, y in POINTS)
    return FaceBox(18 + shift, 6, width, 18, points, 0.9)


def bound(shot_id: str, order: int, scene: str = "sc1", **fields: object) -> Doc:
    """A bound 2 s shot that plays seconds 1 to 3 of its own take."""
    take: Doc = {"status": "ok", "file": f"{shot_id}.mp4", "sha256": fake_sha256()}
    window: Doc = {"in_s": 1.0, "out_s": 3.0, "planned_s": 2}
    return shot(shot_id, order, scene_id=scene, **{**take, **window, **fields})


@dataclass
class Takes:
    """Prober, frame reader and face detector over synthetic takes: each take has a number of
    faces and one skin colour, painted in the band between eyes and mouth."""

    faces: dict[str, int]
    skins: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    # Faces of one frame of a take, by the frame's place among those asked: a lost face.
    flicker: dict[str, list[int]] = field(default_factory=dict)
    missing: set[str] = field(default_factory=set)
    widths: dict[str, float] = field(default_factory=dict)
    asked: list[tuple[str, list[int]]] = field(default_factory=list)
    _current: str = ""
    _frame: int = -1

    def probe(self, path: Path) -> FileFacts:
        if path.stem in self.missing:
            raise ProbeError(f"cannot probe {path.name!r}: no such file")
        video = VideoFacts(width=WIDTH, height=HEIGHT, avg_frame_rate=Rate(24, 1))
        return FileFacts(path=path, kind="video", video=video)

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        wanted = sorted(set(numbers))
        self.asked.append((path.name, wanted))
        self._current = path.stem
        self._frame = -1
        yield iter([(number, self._picture(path.stem)) for number in wanted])

    def _picture(self, take: str) -> Rgb:
        picture = np.full((HEIGHT, WIDTH, 3), GROUND, dtype=np.uint8)
        for face in range(self.faces.get(take, 1)):
            picture[12:18, 20 + 30 * face : 30 + 30 * face] = self.skins.get(take, WARM)
        return picture

    def detect(self, picture: Picture) -> tuple[FaceBox, ...]:
        assert picture.shape == (HEIGHT, WIDTH, 3)
        assert tuple(picture[0, 0]) == GROUND[::-1]
        self._frame += 1
        counts = self.flicker.get(self._current)
        many = counts[self._frame] if counts else self.faces.get(self._current, 1)
        width = self.widths.get(self._current, FACE_PX)
        return tuple(face_at(30.0 * n, width) for n in range(many))


def rows_of(document: Doc, takes: Takes) -> list[Any]:
    return SkinCheck(document, Path("/work"), takes, takes, takes).rows()


def skin(colour: tuple[int, int, int]) -> Skin:
    values = lab(np.array([[colour]], dtype=np.uint8))[0]
    return Skin(float(values[1]), float(values[2]), FACE_PX)


class TestTurns:
    def test_a_steady_skin_across_an_in_scene_cut_is_ok(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}))

        assert (row.kind, row.before, row.after, row.verdict) == ("cut", "a", "b", "ok")
        assert row.faces[0].turn == pytest.approx(0.0)
        assert row.faces[0].before.hue == pytest.approx(skin(WARM).hue, abs=0.01)

    def test_a_synthetic_hue_turn_is_flagged_and_a_small_one_is_not(self) -> None:
        turned = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}, {"b": RED}))
        near = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}, {"b": NEAR}))

        assert abs(hue_turn(skin(WARM), skin(RED))) > HUE_LIMIT_DEG
        assert abs(hue_turn(skin(WARM), skin(NEAR))) < HUE_LIMIT_DEG
        assert (turned[0].verdict, near[0].verdict) == ("turn", "ok")
        assert turned[0].faces[0].turn == pytest.approx(hue_turn(skin(WARM), skin(RED)), abs=0.01)

    def test_two_faces_are_paired_left_to_right(self) -> None:
        takes = Takes({"a": 2, "b": 2}, {"b": RED})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert [face.face for face in row.faces] == [1, 2]
        assert row.verdict == "turn"

    def test_a_hue_turn_wraps_round_the_circle(self) -> None:
        assert hue_turn(Skin(1.0, -0.1, FACE_PX), Skin(1.0, 0.1, FACE_PX)) == pytest.approx(
            11.42, abs=0.01
        )


class TestChroma:
    def test_a_skin_that_goes_grey_is_a_chroma_change_with_its_hue_not_judged(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}, {"b": GREY}))

        assert skin(GREY).chroma < CHROMA_MIN <= skin(WARM).chroma
        assert (row.verdict, row.faces[0].hue_judged) == ("chroma", False)

    def test_a_skin_that_colours_up_is_a_chroma_change_too(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}, {"a": GREY}))

        assert row.verdict == "chroma"

    def test_two_grey_sides_are_ok_whatever_their_hue(self) -> None:
        takes = Takes({}, {"a": GREY, "b": (146, 148, 150)})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert abs(row.faces[0].turn) > HUE_LIMIT_DEG
        assert row.verdict == "ok"

    def test_a_pale_skin_over_the_limit_is_judged_by_its_hue(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({}, {"b": PALE}))

        assert skin(PALE).chroma >= CHROMA_MIN
        assert row.faces[0].hue_judged


class TestCannotTell:
    def test_no_face_reads_cannot_tell(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({"a": 0}))

        assert (row.verdict, row.reason) == ("cannot_tell", "the end of a: no face")

    def test_another_count_of_faces_cannot_be_paired(self) -> None:
        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), Takes({"b": 2}))

        assert row.reason == "the end of a shows 1 face(s) and the start of b 2"

    def test_a_face_lost_in_some_frames_is_read_in_the_frames_that_show_it(self) -> None:
        takes = Takes({"a": 2, "b": 2}, flicker={"a": [2, 1, 2, 1, 0]})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert (row.verdict, len(row.faces)) == ("ok", 2)

    def test_a_side_mostly_without_faces_reads_no_face(self) -> None:
        takes = Takes({}, flicker={"b": [0, 0, 1, 1, 0]})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert row.reason == "the start of b: no face"

    def test_a_take_that_cannot_be_read_leaves_the_other_joints(self) -> None:
        document = manifest([bound("a", 1), bound("b", 2), bound("c", 3)])

        rows = rows_of(document, Takes({}, missing={"a"}))

        assert rows[0].reason == "the end of a: cannot probe 'a.mp4': no such file"
        assert rows[1].verdict == "ok"

    @pytest.mark.parametrize(
        ("widths", "reason"),
        [
            (
                {"a": 49.6},
                "face 1 at the end of a is 49.6 px wide, under 50 px: its hue is not judged",
            ),
            (
                {"b": 30.0},
                "face 1 at the start of b is 30.0 px wide, under 50 px: its hue is not judged",
            ),
        ],
        ids=["end", "start"],
    )
    def test_a_face_too_narrow_to_read_cannot_tell(
        self, widths: dict[str, float], reason: str
    ) -> None:
        takes = Takes({}, {"b": RED}, widths=widths)

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert (row.verdict, row.reason, MIN_FACE_PX) == ("cannot_tell", reason, 50.0)

    def test_a_narrow_face_that_goes_grey_is_still_a_chroma_change(self) -> None:
        takes = Takes({}, {"b": GREY}, widths={"b": 30.0})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert row.verdict == "chroma"

    def test_a_face_as_wide_as_the_limit_is_judged(self) -> None:
        takes = Takes({}, widths={"a": 50.0, "b": 50.0})

        (row,) = rows_of(manifest([bound("a", 1), bound("b", 2)]), takes)

        assert (row.verdict, row.faces[0].before.width_px) == ("ok", 50.0)

    def test_a_shot_without_a_bound_take_cannot_tell(self) -> None:
        document = manifest([bound("a", 1), shot("b", 2)])

        (row,) = rows_of(document, Takes({}))

        assert row.reason == "the start of b: it has no bound take"


class TestJoints:
    def test_half_a_second_at_each_end_of_the_window_is_sampled(self) -> None:
        takes = Takes({})

        rows_of(manifest([bound("a", 1), bound("b", 2, in_s=0.0, out_s=2.0)]), takes)

        assert takes.asked == [("a.mp4", [60, 62, 64, 67, 69]), ("b.mp4", [0, 2, 4, 7, 9])]

    def test_a_cut_between_scenes_is_no_joint_unless_one_continues_the_other(self) -> None:
        apart = manifest([bound("a", 1), bound("b", 2, scene="sc2")])
        joined = manifest([bound("a", 1), bound("b", 2, scene="sc2", continuity_from="a")])

        assert rows_of(apart, Takes({})) == []
        assert [(r.kind, r.before, r.after) for r in rows_of(joined, Takes({}))] == [
            ("continuity", "a", "b")
        ]

    def test_a_continuity_joint_that_is_also_the_cut_is_read_once(self) -> None:
        document = manifest([bound("a", 1), bound("b", 2, continuity_from="a")])

        assert [row.kind for row in rows_of(document, Takes({}))] == ["cut"]

    def test_a_shot_that_reuses_a_take_is_read_in_that_take(self) -> None:
        reused = bound("b", 2, file=None, sha256=None, take_from="a")
        del reused["file"], reused["sha256"]
        takes = Takes({})

        rows_of(manifest([bound("a", 1), reused]), takes)

        assert [name for name, _ in takes.asked] == ["a.mp4", "a.mp4"]


def args_for(bound_path: Path, out: Path | None = None) -> argparse.Namespace:
    return argparse.Namespace(bound=bound_path, out=out)


def run(bound_path: Path, takes: Takes, out: Path | None = None) -> tuple[int, str, str]:
    stdout, stderr = StringIO(), StringIO()
    code = execute_skin(
        args_for(bound_path, out), stdout, stderr, "dvr-manifest", lambda: (takes, takes, takes)
    )
    return code, stdout.getvalue(), stderr.getvalue()


def written(folder: Path, document: Doc) -> Path:
    path = folder / "bound.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestCommand:
    def test_one_line_a_joint_and_a_summary(self, tmp_path: Path) -> None:
        path = written(tmp_path, manifest([bound("a", 1), bound("b", 2)]))

        code, out, err = run(path, Takes({}, {"b": RED}))

        lines = out.splitlines()
        assert (code, err) == (0, "")
        assert lines[0].startswith("cut a to b: face 1 hue ")
        assert lines[0].endswith(f": skin hue turns over {HUE_LIMIT_DEG:g}°")
        assert lines[1] == "1 joint(s): 1 turn, 0 chroma, 0 cannot tell"

    def test_a_chroma_change_names_the_limit_and_leaves_out_the_hue(self, tmp_path: Path) -> None:
        path = written(tmp_path, manifest([bound("a", 1), bound("b", 2)]))

        lines = run(path, Takes({}, {"b": GREY}))[1].splitlines()

        assert lines[0].startswith("cut a to b: face 1 chroma ")
        assert lines[0].endswith(
            f", hue not judged under chroma {CHROMA_MIN:g}: skin chroma crosses {CHROMA_MIN:g}"
        )
        assert lines[1] == "1 joint(s): 0 turn, 1 chroma, 0 cannot tell"

    def test_the_rows_go_to_a_new_json_file(self, tmp_path: Path) -> None:
        path = written(tmp_path, manifest([bound("a", 1), bound("b", 2)]))
        out = tmp_path / "skin.json"

        assert run(path, Takes({"a": 0}), out)[0] == 0

        document = json.loads(out.read_text(encoding="utf-8"))
        assert (document["manifest_id"], document["hue_limit_deg"]) == ("demo", HUE_LIMIT_DEG)
        assert document["joints"] == [
            {
                "kind": "cut",
                "before": "a",
                "after": "b",
                "verdict": "cannot_tell",
                "reason": "the end of a: no face",
                "faces": [],
            }
        ]

    def test_an_existing_out_file_is_kept_and_the_run_fails(self, tmp_path: Path) -> None:
        path = written(tmp_path, manifest([bound("a", 1), bound("b", 2)]))
        out = tmp_path / "skin.json"
        out.write_text("mine", encoding="utf-8")

        code, lines, err = run(path, Takes({}), out)

        assert (code, out.read_text(encoding="utf-8")) == (1, "mine")
        assert lines.endswith("1 joint(s): 0 turn, 0 chroma, 0 cannot tell\n")
        assert err.startswith(f"dvr-manifest: {out} was not written: ")

    def test_a_manifest_that_fails_its_checks_is_refused(self, tmp_path: Path) -> None:
        path = written(tmp_path, manifest([bound("a", 1), bound("a", 2)]))

        code, out, err = run(path, Takes({}))

        assert (code, out) == (2, "")
        assert "fails its checks, so its skin is not read" in err
