"""`animkit stage cards`: an alpha take cut down to card frames with their feet point, centred and
mirrored about the feet on request, with an optional paper edge."""

from __future__ import annotations

import io
import json
import logging
import subprocess
from pathlib import Path

import numpy as np
import pytest
from anim_rig import requires_tools
from animkit.app import main
from animkit.errors import AnimError
from animkit.stage_cards import PAPER_EDGE, CardMaker, CardOptions, paper_edge
from PIL import Image

# A 3-frame take of 80x60 with a 10x20 figure that steps right 4 px a frame; feet at its foot.
PAGE = (80, 60)
FEET = (25.0, 50.0)


def figure_at(step: int) -> Image.Image:
    picture = Image.new("RGBA", PAGE, (0, 0, 0, 0))
    left = 20 + 4 * step
    picture.paste(Image.new("RGBA", (10, 20), (180, 60, 40, 255)), (left, 30))
    return picture


@pytest.fixture
def take(tmp_path: Path) -> Path:
    frames = tmp_path / "frames"
    frames.mkdir()
    for step in range(3):
        figure_at(step).save(frames / f"f{step:03d}.png")
    path = tmp_path / "walk.mov"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-framerate", "24", "-i", str(frames / "f%03d.png"),
         "-c:v", "png", "-pix_fmt", "rgba", str(path)],
        check=True,
    )  # fmt: skip
    return path


def options(take: Path, out: Path, **changes: object) -> CardOptions:
    fields: dict[str, object] = {"take": take, "out": out, "feet": FEET, "scale": 1.0}
    return CardOptions(**(fields | changes))  # type: ignore[arg-type]


def alpha(folder: Path, name: str = "f001.png") -> np.ndarray:
    return np.asarray(Image.open(folder / name).convert("RGBA"))[..., 3]


@requires_tools
class TestTheCards:
    def test_the_frames_crop_to_what_any_frame_draws_with_the_feet_in_card_pixels(
        self, take: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "card"

        made = CardMaker().make(options(take, out))

        # The figure spans x 20 to 37 and y 30 to 49 over the take, plus 2 px each side.
        assert (made.count, made.width, made.height) == (3, 22, 24)
        assert made.feet == (7.0, 22.0)
        assert json.loads((out / "meta.json").read_text(encoding="utf-8")) == {
            "frames": 3, "w": 22, "h": 24, "feet": [7.0, 22.0]
        }  # fmt: skip
        assert sorted(p.name for p in out.glob("*.png")) == ["f001.png", "f002.png", "f003.png"]
        assert alpha(out)[2:22, 2:12].min() == 255
        assert alpha(out)[:, 12:].max() == 0

    def test_centred_feet_put_the_feet_in_the_middle_column_and_mirror_flips_about_them(
        self, take: Path, tmp_path: Path
    ) -> None:
        plain, flipped = tmp_path / "plain", tmp_path / "flipped"

        centred = CardMaker().make(options(take, plain, centre_feet=True))
        mirrored = CardMaker().make(options(take, flipped, centre_feet=True, mirror=True))

        assert centred.feet[0] == centred.width / 2
        assert mirrored.feet == centred.feet
        assert np.array_equal(alpha(flipped), alpha(plain)[:, ::-1])

    def test_a_paper_edge_rings_the_figure_and_widens_the_crop(
        self, take: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "edged"

        made = CardMaker().make(options(take, out, edge=3))

        assert (made.width, made.height) == (28, 30)
        picture = np.asarray(Image.open(out / "f001.png").convert("RGBA"))
        assert tuple(picture[15, 3]) == (*PAPER_EDGE, 255)
        assert picture[15, 1, 3] == 0

    def test_feet_off_the_card_are_warned_of(
        self, take: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="animkit.stage_cards"):
            CardMaker().make(options(take, tmp_path / "card", feet=(25.0, 90.0)))

        assert [r.getMessage() for r in caplog.records] == [
            "the feet (7.0, 62.0) fall outside the 22x24 card"
        ]

    def test_the_command_prints_what_it_wrote(self, take: Path, tmp_path: Path) -> None:
        out, err = io.StringIO(), io.StringIO()
        new = tmp_path / "card"

        status = main(
            ["stage", "cards", str(take), "--out", str(new), "--feet", "25", "50", "--scale", "1"],
            out,
            err,
        )

        assert status == 0, err.getvalue()
        assert out.getvalue() == f"wrote {new}: 3 frame(s) of 22x24, feet at (7, 22)\n"


class TestRefusals:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"scale": 0}, "--scale must be above 0 and at most 1"),
            ({"scale": 1.5}, "--scale must be above 0 and at most 1"),
            ({"edge": -1}, "--edge must be 0 or more pixels"),
            ({"mirror": True}, "--mirror needs --centre-feet"),
        ],
    )
    def test_options_out_of_range_are_refused(
        self, tmp_path: Path, changes: dict[str, object], message: str
    ) -> None:
        take = tmp_path / "walk.mov"
        take.write_bytes(b"x")

        with pytest.raises(AnimError, match=message):
            options(take, tmp_path / "card", **changes)

    def test_a_missing_take_and_an_existing_folder_are_refused(self, tmp_path: Path) -> None:
        with pytest.raises(AnimError, match="the take is not there"):
            options(tmp_path / "none.mov", tmp_path / "card")
        take = tmp_path / "walk.mov"
        take.write_bytes(b"x")
        with pytest.raises(AnimError, match="already exists"):
            options(take, tmp_path)

    @requires_tools
    def test_a_take_that_draws_nothing_is_refused_and_writes_nothing(self, tmp_path: Path) -> None:
        blank = tmp_path / "blank.png"
        Image.new("RGBA", PAGE, (0, 0, 0, 0)).save(blank)
        take = tmp_path / "blank.mov"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(blank), "-c:v", "png", str(take)],
            check=True,
        )

        with pytest.raises(AnimError, match="draws nothing opaque"):
            CardMaker().make(options(take, tmp_path / "card"))
        assert not (tmp_path / "card").exists()

    def test_a_paper_edge_under_one_pixel_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least 1 pixel"):
            paper_edge(np.zeros((4, 4, 4), np.uint8), 0)
