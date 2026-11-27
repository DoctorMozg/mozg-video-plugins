"""Graphics math and the title template: where a logo goes, what a .setting becomes."""

from __future__ import annotations

import pytest
from dvrkit.graphics import (
    LOGO_POSITIONS,
    GraphicsError,
    logo_transform,
    read_template,
    slot_values,
    wrap_comp,
)

SETTING = """{
\tTools = ordered() {
\t\tSeriesTitleCard = GroupOperator {
\t\t\tInputs = ordered() {
\t\t\t\tInput1 = InstanceInput {
\t\t\t\t\tSourceOp = "TitleText",
\t\t\t\t\tSource = "StyledText",
\t\t\t\t\tName = "Title",
\t\t\t\t\tDefault = "Title",
\t\t\t\t},
\t\t\t\tInput2 = InstanceInput {
\t\t\t\t\tSourceOp = "SubText",
\t\t\t\t\tSource = "StyledText",
\t\t\t\t\tName = "Subtitle",
\t\t\t\t\tDefault = "Subtitle",
\t\t\t\t}
\t\t\t},
\t\t\tOutputs = {
\t\t\t\tMainOutput1 = InstanceOutput {
\t\t\t\t\tSourceOp = "FinalMerge",
\t\t\t\t\tSource = "Output",
\t\t\t\t}
\t\t\t},
\t\t\tTools = ordered() {
\t\t\t\tTitleText = TextPlus { Inputs = { StyledText = Input { Value = "Title", }, }, },
\t\t\t\tFinalMerge = Merge { Inputs = { }, }
\t\t\t},
\t\t}
\t}
}
"""
# A vendor title publishes its font and style beside the text; writing them crashed Resolve.
VENDOR = SETTING.replace(
    "\t\t\t\t}\n\t\t\t},\n\t\t\tOutputs",
    "\t\t\t\t},\n"
    '\t\t\t\tInput3 = InstanceInput {\n\t\t\t\t\tSourceOp = "TitleText",\n'
    '\t\t\t\t\tSource = "Font",\n\t\t\t\t\tName = "Font",\n\t\t\t\t},\n'
    '\t\t\t\tInput4 = InstanceInput {\n\t\t\t\t\tSourceOp = "TitleText",\n'
    '\t\t\t\t\tSource = "Style",\n\t\t\t\t\tName = "Style",\n\t\t\t\t}\n'
    "\t\t\t},\n\t\t\tOutputs",
)
LOGO = (640, 320)
FRAME = (1920, 1080)


class TestLogoTransform:
    def test_top_right_is_up_and_right_by_the_fitted_size(self) -> None:
        # Fitted to 1920 by 960 (scale 3); 288 px wide is a zoom of 0.15; 48.6 px margin.
        found = logo_transform("top_right", 0.15, LOGO, FRAME)

        assert found.zoom == pytest.approx(0.15)
        assert found.pan == pytest.approx(960 - 48.6 - 144)
        assert found.tilt == pytest.approx((540 - 48.6 - 72) * 1080 / 960)

    @pytest.mark.parametrize(
        ("position", "right", "up"),
        [
            ("top_left", False, True),
            ("top_right", True, True),
            ("bottom_left", False, False),
            ("bottom_right", True, False),
        ],
    )
    def test_each_corner_has_the_signs_of_its_side(
        self, position: str, right: bool, up: bool
    ) -> None:
        found = logo_transform(position, 0.1, LOGO, FRAME)  # type: ignore[arg-type]

        assert (found.pan > 0, found.tilt > 0) == (right, up)

    def test_the_centre_has_no_offset(self) -> None:
        found = logo_transform("center", 0.3, LOGO, FRAME)

        assert (found.pan, found.tilt) == (0, 0)

    def test_a_tall_picture_is_fitted_by_its_height(self) -> None:
        # 200 by 400 fits 540 by 1080: the zoom that makes it 10 percent of the width is not 0.1.
        found = logo_transform("center", 0.1, (200, 400), FRAME)

        assert found.zoom == pytest.approx(192 / 540)

    def test_a_fill_covers_the_frame_so_the_same_width_is_a_smaller_zoom(self) -> None:
        # Fill scales 640 by 320 to 2160 by 1080 (scale 3.375), so 288 px is 288 / 2160.
        found = logo_transform("top_right", 0.15, LOGO, FRAME, "fill")

        assert found.zoom == pytest.approx(288 / 2160)
        assert found.pan == pytest.approx((960 - 48.6 - 144) * 1920 / 2160)
        assert found.tilt == pytest.approx((540 - 48.6 - 72) * 1080 / 1080)

    def test_a_crop_leaves_the_picture_at_its_own_size(self) -> None:
        found = logo_transform("center", 0.15, LOGO, FRAME, "crop")

        assert found.zoom == pytest.approx(288 / 640)

    @pytest.mark.parametrize("size", [0, -0.1, 1.01])
    def test_a_size_outside_the_frame_is_refused(self, size: float) -> None:
        with pytest.raises(ValueError, match="size must be above 0"):
            logo_transform("center", size, LOGO, FRAME)

    def test_an_unknown_position_is_refused(self) -> None:
        with pytest.raises(ValueError, match="position must be one of"):
            logo_transform("middle", 0.1, LOGO, FRAME)  # type: ignore[arg-type]

    def test_the_positions_are_the_contracts(self) -> None:
        assert set(LOGO_POSITIONS) == {
            "top_left",
            "top_right",
            "bottom_left",
            "bottom_right",
            "center",
        }


class TestTemplate:
    def test_the_macro_output_and_slots_are_read_in_order(self) -> None:
        template = read_template(SETTING)

        assert template.macro == "SeriesTitleCard"
        assert template.output_tool == "FinalMerge"
        assert template.slots == (("Input1", "Title"), ("Input2", "Subtitle"))

    def test_font_and_style_inputs_are_not_text_slots(self) -> None:
        assert VENDOR != SETTING
        assert read_template(VENDOR).slots == (("Input1", "Title"), ("Input2", "Subtitle"))

    def test_the_comp_names_the_inner_tool_in_its_saver(self) -> None:
        comp = wrap_comp(read_template(SETTING), 96, 24)

        assert comp.startswith("Composition {")
        assert 'Input = Input { SourceOp = "FinalMerge", Source = "Output", }' in comp
        assert "RenderRange = { 0, 95 }" in comp
        assert "FrameFormat = { Rate = 24, }" in comp
        assert "SeriesTitleCard = GroupOperator" in comp
        assert comp.count("{") == comp.count("}")

    @pytest.mark.parametrize("field", ["Script", "StartRenderScript", "CmdLine", "Expression"])
    def test_a_field_that_runs_code_refuses_the_template(self, field: str) -> None:
        hostile = SETTING.replace('Default = "Title",', f'Default = "Title", {field} = "x",', 1)

        with pytest.raises(GraphicsError, match="can run code"):
            read_template(hostile)

    @pytest.mark.parametrize(
        "text", ["", "not a setting", "{ Tools = ordered() { A = Merge { } } }"]
    )
    def test_something_that_is_no_macro_is_refused(self, text: str) -> None:
        with pytest.raises(GraphicsError):
            read_template(text)

    def test_an_unclosed_tools_block_is_refused(self) -> None:
        with pytest.raises(GraphicsError, match="never closed"):
            read_template(SETTING.rsplit("}", 2)[0])

    def test_the_comp_needs_a_length_and_a_rate(self) -> None:
        with pytest.raises(ValueError, match="1 or more"):
            wrap_comp(read_template(SETTING), 0, 24)


class TestSlotValues:
    def test_the_text_fills_the_first_slot_and_fields_the_others_by_label(self) -> None:
        values = slot_values(read_template(SETTING), "THE LONG ROAD", {"Subtitle": "Episode 3"})

        assert values == {"Input1": "THE LONG ROAD", "Input2": "Episode 3"}

    def test_a_slot_without_a_field_keeps_the_templates_default(self) -> None:
        assert slot_values(read_template(SETTING), "A", {}) == {"Input1": "A"}

    def test_a_field_the_template_lacks_is_refused_with_the_slots_it_has(self) -> None:
        with pytest.raises(GraphicsError, match=r"\['Date'\].*\['Subtitle'\]"):
            slot_values(read_template(SETTING), "A", {"Date": "1 May"})

    @pytest.mark.parametrize("label", ["Font", "Style"])
    def test_font_and_style_cannot_be_written_as_fields(self, label: str) -> None:
        with pytest.raises(GraphicsError, match="no slot named"):
            slot_values(read_template(VENDOR), "A", {label: "junk"})

    def test_the_first_slot_is_not_a_field(self) -> None:
        with pytest.raises(GraphicsError, match="no slot named"):
            slot_values(read_template(SETTING), "A", {"Title": "B"})
