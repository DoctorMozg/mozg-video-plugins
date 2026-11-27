"""Checks a cutout rig before it is animated: pivots and joints on the art, full mouth and eye sets,
colours from the palette, and arms that rest raised. Bounds come from the SVG geometry, control
points included."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from animkit.lipsync import BASIC_MOUTHS, MOUTHS
from animkit.scene_model import Part, Scene

Matrix = tuple[float, float, float, float, float, float]
SVG_NS = "http://www.w3.org/2000/svg"
# A pivot or joint this close outside the drawn bounds still counts as on the art.
MARGIN = 2.0
_NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TRANSFORM = re.compile(r"(matrix|translate|scale|rotate)\s*\(([^)]*)\)")
_HEX = re.compile(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b")
# How many numbers each path command takes per repeat.
_ARITY = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}

Box = tuple[float, float, float, float]
# A character's upper arm, named with its side and maybe its owner: arm_l, boss_upper_arm_right,
# l_arm. A lone `arm` (a lamp's) is no body part, and a forearm bends at the elbow; neither counts.
ARM = re.compile(
    r"^(?:\w+_)?(?<!fore_)(?<!lower_)"
    r"(?:(?:upper_?)?arm_(?:l|r|left|right)|(?:l|r|left|right)_(?:upper_?)?arm)$"
)
# One field report (2026-11-18). On 101 scenes (2026-11-19) every arm raised 42 to 72 degrees was
# flagged and misplaced pivots gave false hits; arms of 18 to 40 degrees are UNTESTED.
REST_LIMIT_DEG = 25.0
# Shoulder art past an arm's pivot by this share of the pivot's reach from the torso's middle,
# within a quarter of the torso's height of it, reads as a sleeve stub drawn into the torso.
STUB_SHARE = 0.5
# An arm or leg whose art box is more than this many times its parent's holds more than its limb.
# 24 part sheets on 6 AI-art rigs (misc-002, 2026-11-19, n=24): the 2 contaminated limbs measured
# 2.4 and 3.9 times the torso, clean limbs 1.6 or less; 671 hung parts in 148 scene files of
# 2026-11-19 (limbs only) peaked at 0.96.
LIMB_PARENT_RATIO = 2.0
LIMB = re.compile(
    r"^(?:\w+_)?(?<!fore_)(?<!lower_)(?:(?:upper_?)?(?:arm|leg))_(?:l|r|left|right)$"
    r"|^(?:l|r|left|right)_(?:upper_?)?(?:arm|leg)$"
)


@dataclass(frozen=True)
class Finding:
    part: str
    message: str

    def line(self) -> str:
        return f"part {self.part}: {self.message}"


class RigChecker:
    def __init__(self, palette: Sequence[str] = ()) -> None:
        self._palette = {_full_hex(colour) for colour in palette}

    def findings(self, scene: Scene) -> list[Finding]:
        found: list[Finding] = []
        boxes = {part.id: _art_box(part) for part in scene.parts}
        by_id = {part.id: part for part in scene.parts}
        for part in scene.parts:
            found += self._placement(part, boxes)
            found += self._fidelity(part, boxes)
            found += self._sets(part)
            found += self._colours(part)
            if ARM.search(part.id):
                found += _rest(part, by_id)
                found += _stub(part, by_id, boxes)
        return found

    @staticmethod
    def _placement(part: Part, boxes: dict[str, Box | None]) -> Iterator[Finding]:
        box = boxes[part.id]
        if box is not None and not _inside(part.pivot, box):
            yield Finding(part.id, f"pivot {_pair(part.pivot)} lies outside its art, {_span(box)}")
        parent_box = None if part.parent is None else boxes[part.parent]
        if (
            parent_box is not None
            and part.parent is not None
            and not _inside(part.position, parent_box)
        ):
            yield Finding(
                part.id,
                f"hangs at {_pair(part.position)}, off the art of its parent {part.parent}, "
                f"{_span(parent_box)}",
            )

    @staticmethod
    def _fidelity(part: Part, boxes: dict[str, Box | None]) -> Iterator[Finding]:
        box = boxes[part.id]
        parent_box = None if part.parent is None else boxes.get(part.parent)
        if box is None or parent_box is None or not LIMB.search(part.id):
            return
        parent_area = _area(parent_box)
        if parent_area > 0 and _area(box) > LIMB_PARENT_RATIO * parent_area:
            yield Finding(
                part.id,
                f"its art, {_span(box)}, is {_area(box) / parent_area:.1f} times the area of "
                f"{part.parent}; a part sheet that holds more than its limb (a torso fragment, a "
                "distorted limb) draws like this, so redraw the sheet",
            )

    @staticmethod
    def _sets(part: Part) -> Iterator[Finding]:
        drawn = set(part.swaps)
        if drawn & set(MOUTHS):
            missing = [mouth for mouth in BASIC_MOUTHS if mouth not in drawn]
            if missing:
                yield Finding(
                    part.id, f"its mouth set lacks {', '.join(missing)} (A to F are needed)"
                )
        if "open" in drawn and "closed" not in drawn:
            yield Finding(part.id, "has an open drawing but no closed one to blink with")

    def _colours(self, part: Part) -> Iterator[Finding]:
        if not self._palette:
            return
        markup = " ".join([part.art or "", *part.swaps.values()])
        stray = sorted({_full_hex(c) for c in _HEX.findall(markup)} - self._palette)
        if stray:
            yield Finding(part.id, f"uses {', '.join(stray)}, not in the palette")


def _rest(part: Part, by_id: dict[str, Part]) -> Iterator[Finding]:
    """An arm whose art reaches away from straight down, after the static turns above it."""
    box = _art_box(part)
    if box is None:
        return
    # A limb drawn from its shoulder points from the pivot to the middle of its art.
    px, py = part.pivot
    dx, dy = (box[0] + box[2]) / 2 - px, (box[1] + box[3]) / 2 - py
    if math.hypot(dx, dy) <= MARGIN:
        return
    turn = math.degrees(math.atan2(-dx, dy))
    chain: Part | None = part
    while chain is not None:
        turn += chain.rotate
        chain = by_id.get(chain.parent) if chain.parent is not None else None
    turn = (turn + 180) % 360 - 180
    if abs(turn) > REST_LIMIT_DEG:
        lowered = round(part.rotate - turn)
        yield Finding(
            part.id,
            f"rests {abs(turn):.0f} degrees from hanging, as an A-pose from a sheet does; "
            f'lower it with "rotate": {lowered} (import --rest {part.id}={lowered}), and key '
            "gestures from there",
        )


def _stub(part: Part, by_id: dict[str, Part], boxes: dict[str, Box | None]) -> Iterator[Finding]:
    """Torso art that sticks out past the arm's shoulder, which shows once the arm is lowered."""
    parent = by_id.get(part.parent) if part.parent is not None else None
    box = None if parent is None else boxes[parent.id]
    if parent is None or box is None:
        return
    middle = (box[0] + box[2]) / 2
    x, y = part.position
    reach = abs(x - middle)
    band = (box[3] - box[1]) / 4
    near = [qx for qx, qy in _part_points(parent) if abs(qy - y) <= band]
    if not near or reach <= MARGIN:
        return
    past = max(near) - x if x > middle else x - min(near)
    if past > max(MARGIN, STUB_SHARE * reach):
        yield Finding(
            part.id,
            f"the art of {parent.id} reaches {past:.0f} px past this arm's shoulder at "
            f"{_pair(part.position)}, like a sleeve drawn into it; it shows once the arm is "
            "lowered, "
            f"so clip {parent.id} at the shoulder",
        )


def _part_points(part: Part) -> list[tuple[float, float]]:
    markup = "".join([part.art or "", *part.swaps.values()])
    if not markup.strip():
        return []
    return list(_points(ElementTree.fromstring(f'<g xmlns="{SVG_NS}">{markup}</g>')))


def _art_box(part: Part) -> Box | None:
    """The bounds of the part's art, or of all its drawings when it has only swaps."""
    boxes = [
        box for markup in [part.art or "", *part.swaps.values()] if (box := markup_box(markup))
    ]
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def markup_box(markup: str) -> Box | None:
    if not markup.strip():
        return None
    root = ElementTree.fromstring(f'<g xmlns="{SVG_NS}">{markup}</g>')
    points = list(_points(root))
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _points(node: ElementTree.Element) -> Iterator[tuple[float, float]]:
    """Corner and control points of each shape, mapped through the element's transform list.
    An element under a transform that cannot be read (skew) is not measured."""
    for child in node:
        transform = child.get("transform")
        if transform is None:
            yield from _shape_points(child)
            continue
        matrix = _matrix(transform)
        if matrix is not None:
            a, b, c, d, e, f = matrix
            yield from ((a * x + c * y + e, b * x + d * y + f) for x, y in _shape_points(child))


def _matrix(transform: str) -> Matrix | None:
    """The six numbers of an SVG transform list, or None when it holds anything but
    matrix, translate, scale and rotate."""
    text = transform.strip()
    result: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    pos = 0
    while pos < len(text):
        match = _TRANSFORM.match(text, pos)
        if match is None:
            return None
        numbers = [float(n) for n in _NUMBER.findall(match.group(2))]
        step = _transform_step(match.group(1), numbers)
        if step is None:
            return None
        result = _compose(result, step)
        pos = match.end()
        while pos < len(text) and text[pos] in " ,":
            pos += 1
    return result


def _transform_step(name: str, n: list[float]) -> Matrix | None:
    if name == "matrix" and len(n) == 6:
        return (n[0], n[1], n[2], n[3], n[4], n[5])
    if name == "translate" and len(n) in (1, 2):
        return (1.0, 0.0, 0.0, 1.0, n[0], n[1] if len(n) == 2 else 0.0)
    if name == "scale" and len(n) in (1, 2):
        return (n[0], 0.0, 0.0, n[-1], 0.0, 0.0)
    if name == "rotate" and len(n) in (1, 3):
        cos, sin = math.cos(math.radians(n[0])), math.sin(math.radians(n[0]))
        cx, cy = (n[1], n[2]) if len(n) == 3 else (0.0, 0.0)
        return (cos, sin, -sin, cos, cx - cos * cx + sin * cy, cy - sin * cx - cos * cy)
    return None


def _compose(m: Matrix, k: Matrix) -> Matrix:
    """The matrix that applies k first, then m."""
    a, b, c, d, e, f = m
    p, q, r, s, t, u = k
    return (
        a * p + c * q,
        b * p + d * q,
        a * r + c * s,
        b * r + d * s,
        a * t + c * u + e,
        b * t + d * u + f,
    )


def _shape_points(child: ElementTree.Element) -> Iterator[tuple[float, float]]:
    tag = child.tag.rsplit("}", 1)[-1]
    a = {name: _first_number(value) for name, value in child.attrib.items()}
    if tag == "rect":
        x, y = a.get("x", 0.0), a.get("y", 0.0)
        yield from ((x, y), (x + a.get("width", 0.0), y + a.get("height", 0.0)))
    elif tag in ("circle", "ellipse"):
        rx = a.get("r", a.get("rx", 0.0))
        ry = a.get("r", a.get("ry", 0.0))
        cx, cy = a.get("cx", 0.0), a.get("cy", 0.0)
        yield from ((cx - rx, cy - ry), (cx + rx, cy + ry))
    elif tag == "line":
        yield from ((a.get("x1", 0.0), a.get("y1", 0.0)), (a.get("x2", 0.0), a.get("y2", 0.0)))
    elif tag in ("polyline", "polygon"):
        numbers = [float(n) for n in _NUMBER.findall(child.get("points", ""))]
        yield from zip(numbers[0::2], numbers[1::2], strict=False)
    elif tag == "path":
        yield from _path_points(child.get("d", ""))
    elif tag == "g":
        yield from _points(child)


def _path_points(d: str) -> Iterator[tuple[float, float]]:
    x = y = start_x = start_y = 0.0
    command = ""
    tokens = _PATH_TOKEN.findall(d)
    i = 0
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
            if command in "Zz":
                x, y = start_x, start_y
                continue
        arity = _ARITY.get(command.lower(), 0)
        if not arity or i + arity > len(tokens):
            return
        args = [float(t) for t in tokens[i : i + arity]]
        i += arity
        relative = command.islower()
        kind = command.lower()
        if kind == "h":
            x = x + args[0] if relative else args[0]
        elif kind == "v":
            y = y + args[0] if relative else args[0]
        else:
            # An arc's radii and flags are not points; only its end is.
            if kind == "a":
                pairs = [(args[5], args[6])]
            else:
                pairs = list(zip(args[0::2], args[1::2], strict=True))
            for px, py in pairs:
                point = (x + px, y + py) if relative else (px, py)
                yield point
            x, y = (x + pairs[-1][0], y + pairs[-1][1]) if relative else pairs[-1]
            if kind == "m":
                start_x, start_y = x, y
                command = "l" if relative else "L"
        yield x, y


def _first_number(value: str) -> float:
    match = _NUMBER.search(value)
    return float(match.group()) if match else 0.0


def _inside(point: tuple[float, float], box: Box) -> bool:
    x, y = point
    return box[0] - MARGIN <= x <= box[2] + MARGIN and box[1] - MARGIN <= y <= box[3] + MARGIN


def _area(box: Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _full_hex(colour: str) -> str:
    colour = colour.lower()
    if len(colour) == 4:
        return "#" + "".join(c * 2 for c in colour[1:])
    return colour


def _pair(point: tuple[float, float]) -> str:
    return f"({point[0]:g}, {point[1]:g})"


def _span(box: Box) -> str:
    return f"x {box[0]:g} to {box[2]:g}, y {box[1]:g} to {box[3]:g}"
