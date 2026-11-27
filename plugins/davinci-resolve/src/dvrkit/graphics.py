"""Graphics on a timeline: where a logo sits, and the Fusion comp a title template becomes.

Pan and Tilt of a timeline item count in timeline pixels at the size the item is fitted to the
frame, so the placement needs the fitted size of the picture, not its own (measured in the sandbox
project on 2026-11-06 with a 640 by 320 PNG on a 1920 by 1080 timeline; Tilt is positive upward).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

from dvrkit.errors import ResolveError

if TYPE_CHECKING:
    from dvrkit.conform_values import Fit

logger = logging.getLogger("dvrkit.graphics")

LogoPosition = Literal["top_left", "top_right", "bottom_left", "bottom_right", "center"]
LOGO_POSITIONS: tuple[str, ...] = get_args(LogoPosition)
# The gap between a logo and the frame edges, as a fraction of the frame height.
LOGO_MARGIN = 0.045
# Fields of a comp that run code; a template with one is refused, not edited.
SCRIPT_FIELD = re.compile(r"\b(?:\w*Script\w*|CmdLine|Expression)\s*=")
TOOL_HEAD = re.compile(r"^\t{2}(\w+) = GroupOperator \{", re.MULTILINE)
OUTPUT_TOOL = re.compile(r"MainOutput1 = InstanceOutput \{\s*SourceOp = \"(\w+)\"")
INSTANCE_INPUT = re.compile(r"^\t{4}(\w+) = InstanceInput \{\n((?:\t{5}.*\n)*)", re.MULTILINE)
INPUT_NAME = re.compile(r'^\t{5}Name = "([^"]*)",', re.MULTILINE)
# A macro also publishes Font and Style; junk written there failed renders and crashed Resolve
# (2026-11-19), so only a StyledText input is a text slot.
TEXT_SOURCE = re.compile(r'^\t{5}Source = "StyledText",', re.MULTILINE)
TOOLS_OPEN = "Tools = ordered() {"
MACRO_NAME_LIMIT = 100


class GraphicsError(ResolveError):
    """A graphic cannot be placed: the template is unsafe or malformed, or a size is absurd."""


@dataclass(frozen=True)
class Transform:
    """What a timeline item is set to: Pan and Tilt in timeline pixels, one zoom for both axes."""

    pan: float
    tilt: float
    zoom: float


@dataclass(frozen=True)
class Template:
    """A title template read from its `.setting`: the macro, the tool its output comes from and
    its text slots in order, each as the input id Resolve lists and the label the template gives."""

    macro: str
    output_tool: str
    slots: tuple[tuple[str, str], ...]
    body: str


def logo_transform(
    position: LogoPosition,
    size: float,
    picture: tuple[int, int],
    frame: tuple[int, int],
    fit: Fit = "fit",
) -> Transform:
    """Pan, Tilt and zoom that put a picture `size` of the frame's width wide at `position`;
    `fit` is how the timeline scales a picture of another size to the frame."""
    if position not in LOGO_POSITIONS:
        raise ValueError(f"position must be one of {LOGO_POSITIONS}, got {position!r}")
    if not 0 < size <= 1:
        raise ValueError(f"size must be above 0 and at most 1, got {size!r}")
    if min(picture) < 1 or min(frame) < 1:
        raise ValueError(f"picture and frame need sizes of 1 or more, got {picture} and {frame}")
    (pw, ph), (fw, fh) = picture, frame
    # fit scales to lie inside the frame, fill to cover it, crop leaves the picture as it is.
    scale = {"fit": min(fw / pw, fh / ph), "fill": max(fw / pw, fh / ph), "crop": 1.0}[fit]
    fitted_w, fitted_h = pw * scale, ph * scale
    wide = size * fw
    high = wide * ph / pw
    margin = LOGO_MARGIN * fh
    # Where the centre of the logo lies, from the centre of the frame, upward and rightward.
    dx = {"left": -1, "right": 1}.get(position.rsplit("_", 1)[-1], 0) * (fw / 2 - margin - wide / 2)
    dy = {"top": 1, "bottom": -1}.get(position.split("_", 1)[0], 0) * (fh / 2 - margin - high / 2)
    return Transform(dx * fw / fitted_w, dy * fh / fitted_h, wide / fitted_w)


def read_template(setting: str) -> Template:
    """The macro of a `.setting` text, refused when any field of it runs code."""
    if not isinstance(setting, str) or TOOLS_OPEN not in setting:
        raise GraphicsError("the template is not a Fusion .setting: it has no Tools block")
    found = SCRIPT_FIELD.search(setting)
    if found:
        raise GraphicsError(
            f"the template holds a field that can run code ({found.group(0).strip()!r}), "
            "so it is not used"
        )
    macro = TOOL_HEAD.search(setting)
    output = OUTPUT_TOOL.search(setting)
    if macro is None or output is None:
        raise GraphicsError("the template has no macro (GroupOperator) with a MainOutput1")
    slots = _text_slots(setting)
    if not slots:
        raise GraphicsError(f"the template macro {macro.group(1)} publishes no text slot")
    return Template(macro.group(1), output.group(1), slots, _tools_body(setting))


def _text_slots(setting: str) -> tuple[tuple[str, str], ...]:
    slots = []
    for slot_id, body in INSTANCE_INPUT.findall(setting):
        name = INPUT_NAME.search(body)
        if name is not None and TEXT_SOURCE.search(body):
            slots.append((slot_id, name.group(1)))
    return tuple(slots)


def _tools_body(setting: str) -> str:
    start = setting.index(TOOLS_OPEN) + len(TOOLS_OPEN)
    depth, at = 1, start
    while depth and at < len(setting):
        depth += {"{": 1, "}": -1}.get(setting[at], 0)
        at += 1
    if depth:
        raise GraphicsError("the template's Tools block is never closed")
    return setting[start : at - 1].rstrip().rstrip(",")


def wrap_comp(template: Template, frames: int, rate: int) -> str:
    """A whole composition that ImportFusionComp takes: the macro and a Saver on its output tool.

    The Saver has to name the inner tool; one that names the group's own output renders nothing
    ("No frame available for MediaOut1", measured 2026-11-06).
    """
    if frames < 1 or rate < 1:
        raise ValueError(f"frames and rate need 1 or more, got {frames} and {rate}")
    last = frames - 1
    return (
        "Composition {\n"
        f"\tCurrentTime = 0,\n\tRenderRange = {{ 0, {last} }},\n\tGlobalRange = {{ 0, {last} }},\n"
        f"\tTools = ordered() {{{template.body},\n"
        "\t\tMediaOut1 = Saver {\n\t\t\tInputs = {\n"
        '\t\t\t\tIndex = Input { Value = "0", },\n'
        f'\t\t\t\tInput = Input {{ SourceOp = "{template.output_tool}", '
        'Source = "Output", }\n'
        "\t\t\t},\n\t\t}\n\t},\n"
        "\tFrames = {\n\t},\n\tPrefs = {\n\t\tComp = {\n"
        f"\t\t\tFrameFormat = {{ Rate = {rate}, }},\n"
        f"\t\t\tUnsorted = {{ GlobalEnd = {last} }}\n\t\t}}\n\t}},\n}}\n"
    )


def slot_values(template: Template, text: str, fields: Mapping[str, str]) -> dict[str, str]:
    """The text of each slot by input id: the first slot takes `text`, the others take `fields`
    by their label; a field the template does not have is refused."""
    labels = {label for _, label in template.slots[1:]}
    unknown = sorted(set(fields) - labels)
    if unknown:
        raise GraphicsError(
            f"the template has no slot named {unknown}; its other slots are {sorted(labels)}"
        )
    values = {template.slots[0][0]: text}
    for slot_id, label in template.slots[1:]:
        if label in fields:
            values[slot_id] = fields[label]
    return values
