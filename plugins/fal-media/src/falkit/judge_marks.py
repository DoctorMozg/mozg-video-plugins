"""Scale by marked points: the judge marks a prop's top and base and a person's head top (or, with
the head out of frame, a higher named body part) and a lower one on a frame, and the code works out
how large the person is against the prop.

The judge's own answer to the size question stays; a measured fault is added beside it. How well a
judge places points is UNTESTED.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.judge_layout import Layout
from falkit.judge_questions import Severity
from falkit.judge_scale import BODY_PARTS, MAX_RATIO, ScalePair, off_by, severity_of
from falkit.judge_sheet import Sheet, SheetQuestion
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

MARKS_KEY = "scale_marks"
MARKED_SUFFIX = ":marked"
POINTS = ("prop_top", "prop_base", "part_point")
# With the head out of frame a named body part stands in for its top.
TOP_FIELDS = ("head_top", "top_part", "top_point")
FIELDS = ("in", *POINTS, *TOP_FIELDS, "part")
HEAD = "head"
# Under this share of the picture's height a span is a few pixels of a sheet's cell (UNTESTED).
MIN_SPAN = 0.02


def top_share(part: str) -> float:
    """How high the upper mark stands as a share of the person's height; the head top is 1."""
    return 1.0 if part == HEAD else BODY_PARTS[part]


@dataclass(frozen=True)
class Point:
    """A place in a frame as fractions of its width and height from its top left corner."""

    x: float
    y: float

    def as_document(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y}


@dataclass(frozen=True)
class ScaleMarks:
    """The points of one frame; `frame` is the cell or large frame of a take, None for a picture."""

    frame: str | None
    prop_top: Point
    prop_base: Point
    top: Point
    part: str
    part_point: Point
    top_part: str = HEAD

    def as_document(self) -> dict[str, object]:
        body: dict[str, object] = {name: getattr(self, name).as_document() for name in POINTS}
        body["part"] = self.part
        if self.top_part == HEAD:
            body["head_top"] = self.top.as_document()
        else:
            body["top_part"] = self.top_part
            body["top_point"] = self.top.as_document()
        if self.frame is not None:
            body["in"] = self.frame
        return body

    @property
    def prop_span(self) -> float:
        return self.prop_base.y - self.prop_top.y

    @property
    def person_share(self) -> float:
        """The person's whole height as a share of the picture's, from the top mark to the part."""
        return (self.part_point.y - self.top.y) / (top_share(self.top_part) - BODY_PARTS[self.part])


@dataclass(frozen=True)
class Measured:
    """The drawn ratio of the prop to the person and what it makes of it."""

    ratio: float
    off: float
    severity: Severity | None

    def evidence(self, marks: ScaleMarks) -> str:
        where = "" if marks.frame is None else f" in {marks.frame}"
        return (
            f"measured from the marked points{where}: the prop spans {marks.prop_span:.3f} of the "
            f"picture's height, the person {marks.person_share:.3f} ({marks.top_part} to their "
            f"{marks.part})"
        )


def marked_pair(sheet: Sheet) -> ScalePair | None:
    """The first pair of a prop sized by its height against a person, which points can measure."""
    return next(
        (
            q.scale
            for q in sheet.questions
            if q.scale is not None and q.scale.anchor.person and q.scale.target.axis == "height"
        ),
        None,
    )


def marks_lines(sheet: Sheet) -> list[str]:
    """The block of a sheet that asks for the points, or nothing where no pair can be measured."""
    pair = marked_pair(sheet)
    if pair is None:
        return []
    target, anchor = pair.target, pair.anchor
    frame = "" if sheet.layout is None else '"in": "L", '
    where = (
        ""
        if sheet.layout is None
        else '"in" is the cell or large frame the points are in, such as "L" or "2.5"; '
    )
    example = (
        f'"{MARKS_KEY}": {{{frame}"prop_top": {{"x": 0.8, "y": 0.5}}, '
        '"prop_base": {"x": 0.8, "y": 0.7}, "head_top": {"x": 0.3, "y": 0.05}, '
        '"part": "knee", "part_point": {"x": 0.3, "y": 0.26}}'
    )
    return [
        f"scale marks: mark points for the size of {anchor.phrase} against {target.phrase}, and "
        f'the code measures them; give them as "{MARKS_KEY}" in the answer, or leave it out when '
        "they cannot be placed, and answer the size question as asked either way",
        f"  {where}each point is x and y, fractions (0 to 1) of that frame's width and height "
        "from its top left corner",
        f"  prop_top and prop_base: the top and the foot of {target.phrase}, upright",
        f"  head_top: the top of {anchor.phrase}'s head; part: the lowest body part of "
        f"{anchor.phrase} that shows, one of {', '.join(BODY_PARTS)}; part_point: where that part "
        "is, in the same frame",
        f"  when {anchor.phrase}'s head is out of frame, leave head_top out and give top_part: "
        f"the highest body part of {anchor.phrase} that shows, above part, and top_point: where "
        "it is, in the same frame",
        f"  mark only when {target.phrase} and {anchor.phrase} stand at about the same distance "
        "from the camera",
        f"  for example {example}",
    ]


def marks_document(sheet: Sheet) -> dict[str, object] | None:
    pair = marked_pair(sheet)
    if pair is None:
        return None
    return {
        "key": MARKS_KEY,
        "prop": pair.target.name,
        "person": pair.anchor.name,
        "fields": list(FIELDS),
        "parts": list(BODY_PARTS),
    }


def _point(name: str, raw: object) -> tuple[Point | None, list[str]]:
    if (
        not isinstance(raw, Mapping)
        or not is_number(raw.get("x"))
        or not is_number(raw.get("y"))
        or set(raw) - {"x", "y"}
    ):
        said = f"needs x and y, fractions of the frame, got {quoted(raw)}"
        return None, [f"{MARKS_KEY} {name} {said}"]
    x, y = float(raw["x"]), float(raw["y"])
    if not (0 <= x <= 1 and 0 <= y <= 1):
        said = f"must lie between 0 and 1 in x and in y, got {x:g}, {y:g}"
        return None, [f"{MARKS_KEY} {name} {said}"]
    return Point(x, y), []


def _frame(layout: Layout | None, raw: Mapping[str, object]) -> tuple[str | None, list[str]]:
    given = raw.get("in")
    if layout is None:
        if given is not None:
            return None, [f"{MARKS_KEY} in: a picture has no frames, leave it out"]
        return None, []
    if not isinstance(given, str):
        return None, [f'{MARKS_KEY} needs in: the cell or large frame of the take, such as "L"']
    if layout.locate(given) is None:
        return None, [f"{MARKS_KEY} in {quoted(given)} is not a frame of this sheet"]
    return given, []


def read_marks(sheet: Sheet, raw: object) -> tuple[ScaleMarks | None, list[str]]:
    """The judge's marks and every fault in them, each said by what to write."""
    if marked_pair(sheet) is None:
        return None, [
            f"{MARKS_KEY} is for a shot with a person beside a prop sized by its height, and "
            f"{sheet.step.id} has no person beside a prop of that kind: leave it out"
        ]
    if not isinstance(raw, Mapping):
        return None, [f"{MARKS_KEY} must be an object of points, got {quoted(raw)}"]
    problems = [f"{MARKS_KEY} has fields nobody reads: {key}" for key in raw if key not in FIELDS]
    frame, found = _frame(sheet.layout, raw)
    problems += found
    points: dict[str, Point] = {}
    for name in POINTS:
        point, found = _point(name, raw.get(name))
        problems += found
        if point is not None:
            points[name] = point
    top, top_part, found = _top(raw)
    problems += found
    part = raw.get("part")
    if part not in BODY_PARTS:
        problems.append(f"{MARKS_KEY} part must be one of {', '.join(BODY_PARTS)}, got {part!r}")
    elif top_part is not None and top_share(top_part) <= BODY_PARTS[part]:
        problems.append(f"{MARKS_KEY} top_part {top_part} must be higher on the body than {part}")
    if problems or top is None or top_part is None:
        return None, problems
    marks = ScaleMarks(frame, **points, top=top, part=str(part), top_part=top_part)
    found = _order(marks)
    return (None, found) if found else (marks, [])


def _top(raw: Mapping[str, object]) -> tuple[Point | None, str | None, list[str]]:
    """The upper mark: the head top, or a named body part when the head is out of frame."""
    if "head_top" in raw and ("top_part" in raw or "top_point" in raw):
        return (
            None,
            None,
            [f"{MARKS_KEY} gives head_top and top_part: give one, the head's top or a part"],
        )
    if "head_top" in raw or not ("top_part" in raw or "top_point" in raw):
        point, found = _point("head_top", raw.get("head_top"))
        return point, HEAD, found
    named = raw.get("top_part")
    point, found = _point("top_point", raw.get("top_point"))
    if named not in BODY_PARTS:
        found.append(f"{MARKS_KEY} top_part must be one of {', '.join(BODY_PARTS)}, got {named!r}")
        return None, None, found
    return point, str(named), found


def _order(marks: ScaleMarks) -> list[str]:
    problems: list[str] = []
    if marks.prop_span <= 0:
        problems.append(f"{MARKS_KEY} prop_top must be above prop_base")
    elif marks.prop_span < MIN_SPAN:
        problems.append(f"{MARKS_KEY} prop is too short to measure: under {MIN_SPAN:g}")
    span = marks.part_point.y - marks.top.y
    if span <= 0:
        top = "head_top" if marks.top_part == HEAD else "top_point"
        problems.append(f"{MARKS_KEY} {top} must be above part_point")
    elif span < MIN_SPAN:
        problems.append(f"{MARKS_KEY} person is too short to measure: under {MIN_SPAN:g}")
    return problems


def measure(pair: ScalePair, marks: ScaleMarks) -> Measured | None:
    """The prop against the person as drawn; None where the ratio is not one a picture can show."""
    ratio = marks.prop_span / marks.person_share
    if not 0 < ratio <= MAX_RATIO:
        return None
    off = off_by(pair.expected, ratio)
    return Measured(ratio, off, severity_of(off))


def marked_question(pair: ScalePair, measured: Measured) -> SheetQuestion:
    """The question a measured fault is entered under: M1, beside the sheet's own questions."""
    if measured.severity is None:
        raise ValueError("a ratio that holds is no fault to enter")
    return SheetQuestion(
        "M1",
        f"{pair.key}{MARKED_SUFFIX}",
        measured.severity,
        "scale",
        f"The marked points make {pair.target.phrase} drawn {measured.off:g} times off against "
        f"{pair.anchor.phrase}",
        "measured from the points the judge marked",
        scale=pair,
    )


def is_marked(question: SheetQuestion) -> bool:
    return question.scale is not None and question.key.endswith(MARKED_SUFFIX)
