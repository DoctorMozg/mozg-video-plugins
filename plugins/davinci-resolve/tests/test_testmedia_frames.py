"""The recipe on real frames: what is drawn, where, and whether any text survives ffmpeg."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from dvrkit.testmedia_kinds import KINDS, Scale
from dvrkit.testmedia_recipe import (
    ADVANCE_BOLD,
    ADVANCE_REGULAR,
    DEFAULT_FONTS,
    HANDHELD_FILL,
    SAFE_FRACTION,
    CardLayout,
    CardText,
    FontPaths,
    escape_option,
    layout_card,
    plan_layout,
    video_graph,
)
from PIL import ImageFont
from testmedia_docs import (
    HOSTILE_TEXTS,
    BoxShelf,
    card_frames,
    drawn_md5,
    plan_of,
    requires_render,
    run_card_graph,
)

NAMES = [kind.name for kind in KINDS]
STEADY_NAMES = [kind.name for kind in KINDS if not kind.handheld]
BRIGHT = 150
SMALL_PLAIN = plan_of("plain-24n1", Scale.SMALL)


@pytest.fixture(scope="module")
def boxes(tmp_path_factory: pytest.TempPathFactory) -> BoxShelf:
    return BoxShelf(tmp_path_factory.mktemp("boxes"))


@pytest.fixture(scope="module")
def plain_card(tmp_path_factory: pytest.TempPathFactory) -> np.ndarray:
    """Every frame of the small plain card, shaped (frames, height, width)."""
    folder = tmp_path_factory.mktemp("plain-card")
    return card_frames(SMALL_PLAIN, plan_layout(SMALL_PLAIN), folder, SMALL_PLAIN.frames)


def real_width(font_path: Path, size: int, text: str) -> float:
    return float(ImageFont.truetype(str(font_path), size).getlength(text))


def graph_reading_text_files(layout: CardLayout, folder: Path) -> str:
    """The small plain graph with each line read from a text file, which needs no escaping."""
    graph = video_graph(SMALL_PLAIN, layout)
    for index, line in enumerate(layout.lines):
        textfile = folder / f"line{index}.txt"
        textfile.write_text(line.text, encoding="utf-8")
        graph = graph.replace(
            f":text={escape_option(line.text)}:",
            f":textfile={escape_option(str(textfile))}:",
            1,
        )
    return graph


@requires_render
class TestEscapeAgainstFfmpeg:
    @pytest.mark.parametrize("text", HOSTILE_TEXTS)
    def test_an_escaped_text_draws_what_a_text_file_with_that_text_draws(
        self, text: str, tmp_path: Path
    ) -> None:
        textfile = tmp_path / "text.txt"
        textfile.write_text(text, encoding="utf-8")

        escaped = drawn_md5(f"text={escape_option(text)}", tmp_path)
        from_file = drawn_md5(f"textfile={escape_option(str(textfile))}", tmp_path)

        assert escaped == from_file

    @pytest.mark.parametrize("text", HOSTILE_TEXTS)
    def test_the_text_is_really_drawn(self, text: str, tmp_path: Path) -> None:
        assert drawn_md5(f"text={escape_option(text)}", tmp_path) != drawn_md5("text=x", tmp_path)

    def test_a_percent_sequence_is_drawn_as_typed_and_not_expanded(self, tmp_path: Path) -> None:
        assert drawn_md5(f"text={escape_option('%{n}')}", tmp_path) != drawn_md5(
            f"text={escape_option('0')}", tmp_path
        )


@requires_render
class TestHostileTextOnAWholeCard:
    @pytest.mark.parametrize("text", HOSTILE_TEXTS)
    def test_a_card_with_the_text_renders_and_shows_it(self, text: str, tmp_path: Path) -> None:
        layout = layout_card(SMALL_PLAIN.size, CardText(text, text))

        with_text = card_frames(SMALL_PLAIN, layout, tmp_path)
        bare = card_frames(SMALL_PLAIN, replace(layout, lines=()), tmp_path)

        assert (with_text != bare).any()

    def test_the_graph_draws_the_same_pixels_whichever_way_the_text_reaches_it(
        self, tmp_path: Path
    ) -> None:
        text = "mix: it's 100% \\ done, ok; [1]=2"
        layout = layout_card(SMALL_PLAIN.size, CardText(text, text))
        graph = graph_reading_text_files(layout, tmp_path)

        expected = run_card_graph(SMALL_PLAIN, layout, graph, tmp_path)

        assert (card_frames(SMALL_PLAIN, layout, tmp_path) == expected).all()


@requires_render
class TestTextFitsTheFrame:
    @pytest.mark.parametrize("name", NAMES)
    @pytest.mark.parametrize("scale", [Scale.FULL, Scale.SMALL])
    def test_all_text_lies_in_the_central_80_percent(
        self, boxes: BoxShelf, name: str, scale: Scale
    ) -> None:
        left, top, right, bottom = boxes.box(name, scale)

        assert min(left, top) >= 0.1
        assert max(right, bottom) <= 0.9

    @pytest.mark.parametrize("name", STEADY_NAMES)
    @pytest.mark.parametrize("scale", [Scale.FULL, Scale.SMALL])
    def test_the_text_is_centred_across_the_frame(
        self, boxes: BoxShelf, name: str, scale: Scale
    ) -> None:
        left, _, right, _ = boxes.box(name, scale)

        assert abs((left + right) / 2 - 0.5) <= 0.01

    @pytest.mark.parametrize("name", NAMES)
    def test_the_block_of_text_starts_in_the_upper_half(self, boxes: BoxShelf, name: str) -> None:
        _, top, _, _ = boxes.box(name, Scale.FULL)

        assert 0.3 <= top <= 0.4

    @pytest.mark.parametrize("name", NAMES)
    @pytest.mark.parametrize("scale", [Scale.FULL, Scale.SMALL])
    def test_no_real_line_is_wider_than_the_safe_part_of_its_box(
        self, name: str, scale: Scale
    ) -> None:
        plan = plan_of(name, scale)
        fill = HANDHELD_FILL if plan.kind.handheld else 1.0
        widest = max(
            real_width(
                DEFAULT_FONTS.bold if line.bold else DEFAULT_FONTS.regular, line.size, line.text
            )
            for line in plan_layout(plan).lines
        )

        assert widest <= SAFE_FRACTION * plan.size[0] * fill

    @pytest.mark.parametrize(
        ("bold", "advance"),
        [(True, ADVANCE_BOLD), (False, ADVANCE_REGULAR)],
        ids=["bold", "regular"],
    )
    def test_the_advance_estimates_are_wider_than_the_real_glyphs_of_ordinary_words(
        self, bold: bool, advance: float
    ) -> None:
        text = "the quick brown fox jumps over the lazy dog"
        path = DEFAULT_FONTS.bold if bold else DEFAULT_FONTS.regular

        assert real_width(path, 100, text) / 100 / len(text) < advance


@requires_render
class TestProgressBar:
    BAR = plan_layout(SMALL_PLAIN).bar

    @pytest.mark.parametrize(
        ("frame", "filled"), [(0, 0), (1, 5), (2, 10), (12, 58), (23, 111), (24, 115)]
    )
    def test_the_bar_fills_from_the_left_one_frame_at_a_time(
        self, plain_card: np.ndarray, frame: int, filled: int
    ) -> None:
        bar = self.BAR
        row = plain_card[frame, bar.y + 1, bar.x : bar.x + bar.width]

        assert (row > BRIGHT).tolist() == [True] * filled + [False] * (bar.width - filled)

    def test_every_row_of_the_bar_is_alike(self, plain_card: np.ndarray) -> None:
        bar = self.BAR
        rows = plain_card[12, bar.y : bar.y + bar.height, bar.x : bar.x + bar.width]

        assert (rows == rows[0]).all()

    def test_the_unfilled_track_is_darker_than_the_filled_part(
        self, plain_card: np.ndarray
    ) -> None:
        bar = self.BAR
        row = plain_card[12, bar.y + 1, bar.x : bar.x + bar.width]

        assert row[:58].min() > row[58:].max() + 100


@requires_render
class TestCardPicture:
    def test_the_same_card_is_drawn_twice_alike(
        self, tmp_path: Path, plain_card: np.ndarray
    ) -> None:
        again = card_frames(SMALL_PLAIN, plan_layout(SMALL_PLAIN), tmp_path, 3)

        assert (again == plain_card[:3]).all()

    def test_the_background_moves_slowly_from_frame_to_frame(self, plain_card: np.ndarray) -> None:
        bar = plan_layout(SMALL_PLAIN).bar
        above_the_bar = plain_card[:, : bar.y - 4, :]
        steps = np.abs(np.diff(above_the_bar, axis=0))

        assert steps.max() <= 3

    def test_fonts_in_a_folder_with_special_characters_draw_the_same_card(
        self, tmp_path: Path, plain_card: np.ndarray
    ) -> None:
        folder = tmp_path / "odd 'dir:x,y;[z]"
        folder.mkdir()
        bold, regular = folder / "b,old.ttf", folder / "r'eg.ttf"
        shutil.copyfile(DEFAULT_FONTS.bold, bold)
        shutil.copyfile(DEFAULT_FONTS.regular, regular)

        odd = card_frames(
            SMALL_PLAIN, plan_layout(SMALL_PLAIN), tmp_path, 1, FontPaths(bold, regular)
        )

        assert (odd == plain_card[:1]).all()
