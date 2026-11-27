"""In-betweens of two drawings that share a structure: a first pass an author corrects by hand."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from animkit.errors import AnimError

SVG_NS = "http://www.w3.org/2000/svg"
_NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_HEX = re.compile(r"^#([0-9a-fA-F]{6})$")
MAX_INBETWEENS = 24

# Spacing on a timing chart: even, eased out of the first key and into the last, or bunched
# toward the first or the last drawing.
SPACINGS: dict[str, Callable[[float], float]] = {
    "even": lambda u: u,
    "ease": lambda u: 4 * u**3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2,
    "first": lambda u: u * u,
    "last": lambda u: 1 - (1 - u) ** 2,
}


@dataclass(frozen=True)
class InbetweenRequest:
    first: str
    last: str
    count: int
    spacing: str = "even"


class Inbetweener:
    def drawings(self, request: InbetweenRequest) -> list[str]:
        """The `count` drawings between the two, in order, at the shares the spacing gives."""
        if not 1 <= request.count <= MAX_INBETWEENS:
            raise AnimError(f"count must be 1 to {MAX_INBETWEENS}, got {request.count}")
        curve = SPACINGS.get(request.spacing)
        if curve is None:
            raise AnimError(
                f"spacing must be one of {', '.join(SPACINGS)}, got {request.spacing!r}"
            )
        last = _parsed(request.last, "the last drawing")
        out = []
        for k in range(1, request.count + 1):
            share = curve(k / (request.count + 1))
            drawing = _parsed(request.first, "the first drawing")
            for a, b, where in list(_matched(drawing, last, "drawing")):
                a.attrib.update(
                    {name: _blend(value, b.attrib[name], share, f"{where} @{name}")
                     for name, value in a.attrib.items()}
                )  # fmt: skip
            out.append(_markup(drawing))
        return out


def _parsed(markup: str, what: str) -> ElementTree.Element:
    try:
        return ElementTree.fromstring(f'<g xmlns="{SVG_NS}">{markup}</g>')
    except ElementTree.ParseError as error:
        raise AnimError(f"{what} is not well-formed SVG: {error}") from error


def _matched(
    a: ElementTree.Element, b: ElementTree.Element, where: str
) -> Iterator[tuple[ElementTree.Element, ElementTree.Element, str]]:
    """Walks both trees in step; they must have the same elements, attributes and text."""
    if a.tag != b.tag or set(a.attrib) != set(b.attrib):
        raise AnimError(f"{where}: the drawings differ in element or attribute names here")
    if (a.text or "").strip() != (b.text or "").strip():
        raise AnimError(f"{where}: the drawings carry different text here")
    yield a, b, where
    if len(a) != len(b):
        raise AnimError(f"{where}: the first drawing has {len(a)} elements here, the last {len(b)}")
    for index, (child_a, child_b) in enumerate(zip(a, b, strict=True)):
        tag = child_a.tag.rsplit("}", 1)[-1]
        yield from _matched(child_a, child_b, f"{where} > {tag}[{index}]")


def _blend(a: str, b: str, share: float, where: str) -> str:
    if a == b:
        return a
    hex_a, hex_b = _HEX.match(a), _HEX.match(b)
    if hex_a and hex_b:
        channels = [
            round(
                int(hex_a.group(1)[i : i + 2], 16) * (1 - share)
                + int(hex_b.group(1)[i : i + 2], 16) * share
            )
            for i in (0, 2, 4)
        ]
        return "#" + "".join(f"{c:02x}" for c in channels)
    if _NUMBER.sub("#", a) != _NUMBER.sub("#", b):
        raise AnimError(
            f"{where}: the drawings differ in more than numbers ({a[:40]!r}, {b[:40]!r})"
        )
    numbers_b = [float(n) for n in _NUMBER.findall(b)]
    numbers = iter(
        float(n) * (1 - share) + nb * share
        for n, nb in zip(_NUMBER.findall(a), numbers_b, strict=True)
    )
    return _NUMBER.sub(lambda _: _short(next(numbers)), a)


def _short(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _markup(root: ElementTree.Element) -> str:
    ElementTree.register_namespace("", SVG_NS)
    inner = "".join(ElementTree.tostring(child, encoding="unicode") for child in root)
    return inner.replace(f' xmlns="{SVG_NS}"', "")
