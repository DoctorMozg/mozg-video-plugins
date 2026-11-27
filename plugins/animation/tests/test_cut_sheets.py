"""`animkit cut`: a flat ink master on green cut into part sheets: parts picked by seeds, grown over
the shared outline, split at an elbow, capped under a joint, padded, and specs refused by key."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from animkit.app import main
from animkit.cut_sheets import CutSpec, CutSpecError, SheetCutter
from PIL import Image, ImageDraw

# A 120x100 master: a body box x 20-60 and an arm box x 60-110 sharing the outline at x 60.
BODY_FILL = (230, 200, 160)
ARM_FILL = (200, 80, 60)
INK = (30, 20, 20)
GREEN = (0, 255, 0)
BODY_SEED = [40, 50]
ARM_SEED = [85, 47]


@pytest.fixture
def spec(tmp_path: Path) -> dict[str, Any]:
    picture = Image.new("RGB", (120, 100), GREEN)
    draw = ImageDraw.Draw(picture)
    draw.rectangle([20, 20, 60, 80], fill=BODY_FILL, outline=INK, width=3)
    draw.rectangle([60, 35, 110, 60], fill=ARM_FILL, outline=INK, width=3)
    picture.save(tmp_path / "master.png")
    return {
        "master": "master.png",
        "root": "body",
        "parts": [{"id": "arm", "seeds": [ARM_SEED], "pivot": [61, 47]}],
        "paint_order": ["body", "arm"],
        "overlap_px": 2,
    }


def cut(tmp_path: Path, data: dict[str, Any], name: str = "sheets") -> tuple[Path, dict[str, int]]:
    out = tmp_path / name
    counts = SheetCutter().cut(CutSpec.parse(data, tmp_path), out)
    return out, counts


def drawn(sheet: Path) -> np.ndarray:
    rgb = np.asarray(Image.open(sheet).convert("RGB"))
    found: np.ndarray = ~np.all(rgb == GREEN, axis=-1)
    return found


class TestTheSheets:
    def test_each_part_gets_one_sheet_in_paint_order_with_the_shared_outline_on_both(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        out, counts = cut(tmp_path, spec)

        assert sorted(p.name for p in out.iterdir()) == ["01_body.png", "02_arm.png"]
        body, arm = drawn(out / "01_body.png"), drawn(out / "02_arm.png")
        assert body.shape == arm.shape == (100, 120)
        assert body[50, 40]
        assert not arm[50, 40]
        assert arm[47, 85]
        assert not body[47, 85]
        # The outline column at x 60 sits in both, so a turned arm opens no gap at the joint.
        assert body[47, 60]
        assert arm[47, 60]
        assert counts == {"body": int(body.sum()), "arm": int(arm.sum())}

    def test_pad_x_widens_every_sheet_with_green_and_zero_keeps_the_drawing(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        out, _ = cut(tmp_path, spec | {"pad_x": 10})
        padded = drawn(out / "02_arm.png")
        assert padded.shape == (100, 140)
        assert not padded[:, :10].any()
        assert not padded[:, -10:].any()
        assert padded[47, 95]

        flat, _ = cut(tmp_path, spec | {"pad_x": 0}, "flat")
        assert drawn(flat / "02_arm.png")[47, 85]

    def test_no_overlap_keeps_a_part_inside_its_own_side_of_the_outline(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        out, _ = cut(tmp_path, spec | {"overlap_px": 0})

        arm = drawn(out / "02_arm.png")
        assert arm[47, 85]
        assert not arm[47, 55]

    def test_a_split_hands_the_far_side_to_the_forearm_and_a_cap_stays_on_the_body(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        arm = {"id": "arm", "seeds": [ARM_SEED], "pivot": [61, 47], "cap_r": 8,
               "pivot_fore": [85, 47],
               "split": {"id": "forearm", "line": [[85, 30], [85, 65]], "fore_side": [100, 47],
                         "stub_r": 4}}  # fmt: skip
        data = spec | {"parts": [arm], "paint_order": ["body", "arm", "forearm"]}

        out, _ = cut(tmp_path, data)

        upper, fore = drawn(out / "02_arm.png"), drawn(out / "03_forearm.png")
        body = drawn(out / "01_body.png")
        assert upper[47, 75]
        assert not fore[47, 75]
        assert fore[47, 100]
        assert not upper[47, 100]
        assert fore[47, 83]  # the stub reaches back over the elbow
        assert body[47, 66]
        assert not body[47, 75]  # the cap under the shoulder

    def test_an_upper_stub_keeps_the_sleeve_round_the_elbow_pin(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        split = {"id": "forearm", "line": [[85, 30], [85, 65]], "fore_side": [100, 47], "stub_r": 4}
        arm = {"id": "arm", "seeds": [ARM_SEED], "pivot_fore": [85, 47], "split": split}
        data = spec | {"parts": [arm], "paint_order": ["body", "arm", "forearm"]}

        plain, _ = cut(tmp_path, data, "plain")
        round_, _ = cut(tmp_path, data | {"parts": [arm | {"split": split | {"upper_stub_r": 8}}]})

        assert not drawn(plain / "02_arm.png")[47, 90]
        assert drawn(round_ / "02_arm.png")[47, 90]

    def test_keep_largest_drops_a_speck_of_ink_nearest_a_part(
        self, tmp_path: Path, spec: dict[str, Any]
    ) -> None:
        picture = Image.open(tmp_path / "master.png")
        ImageDraw.Draw(picture).rectangle([112, 92, 116, 96], fill=INK)
        picture.save(tmp_path / "master.png")

        kept, _ = cut(tmp_path, spec, "kept")
        dropped, _ = cut(tmp_path, spec | {"keep_largest": True})

        assert drawn(kept / "02_arm.png")[94, 114]
        arm = drawn(dropped / "02_arm.png")
        assert not arm[94, 114]
        assert arm[47, 85]
        assert not drawn(dropped / "01_body.png")[94, 114]  # a speck is on no sheet


class TestRefusals:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"parts": [{"id": "arm", "seeds": [[1, 1]]}]}, r"parts\[0\] arm: seed 1,1 falls on"),
            ({"parts": [{"id": "arm", "seeds": [[500, 1]]}]}, "seed 500,1 is off the 120x100"),
            ({"paint_order": ["body"]}, "paint_order must name each part once: arm, body"),
            ({"parts": [{"id": "body", "seeds": [BODY_SEED]}]}, "used twice: body"),
            ({"colour": "red"}, "the spec has no field colour"),
            ({"ink_luma": 300}, "ink_luma must be a whole number from 0 to 255"),
            ({"keep_largest": 1}, "keep_largest must be true or false"),
            ({"parts": [{"id": "arm", "seeds": []}]}, r"parts\[0\].seeds needs at least one"),
            ({"parts": [{"id": "arm", "seeds": [ARM_SEED], "cap_r": 5}]}, "cap_r needs a pivot"),
            (
                {
                    "parts": [
                        {
                            "id": "arm",
                            "seeds": [ARM_SEED],
                            "split": {
                                "id": "fore",
                                "line": [[1, 1], [2, 2]],
                                "fore_side": [3, 3],
                                "stub_r": 2,
                            },
                        }
                    ]
                },
                "split needs pivot_fore",
            ),
            ({"parts": [{"id": "arm", "seeds": [[1.5, 2]]}]}, r"must be \[x, y\] in whole pixels"),
            ({"master": "none.png"}, "master: .*none.png is not there"),
        ],
    )
    def test_a_wrong_spec_is_refused_naming_its_key(
        self, tmp_path: Path, spec: dict[str, Any], change: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(CutSpecError, match=message):
            cut(tmp_path, spec | change)

    def test_an_existing_folder_is_refused(self, tmp_path: Path, spec: dict[str, Any]) -> None:
        (tmp_path / "sheets").mkdir()

        with pytest.raises(CutSpecError, match="already exists"):
            cut(tmp_path, spec)


def test_the_command_cuts_and_prints_each_part(tmp_path: Path, spec: dict[str, Any]) -> None:
    path = tmp_path / "rig.spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()

    status = main(["cut", str(path), "--out", str(tmp_path / "sheets")], out, err)

    assert status == 0, err.getvalue()
    assert out.getvalue().startswith(
        f"wrote {tmp_path / 'sheets'}: 2 sheet(s) in paint order: body "
    )
