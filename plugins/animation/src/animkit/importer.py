"""Turns layered art into a scene of parts: named SVG groups become parts in their hierarchy;
`assemble` is shared with the raster importers."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from pathlib import Path

from animkit.errors import AnimError
from animkit.rig import SVG_NS, markup_box

LOG = logging.getLogger(__name__)

INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
SWAPS_SUFFIX = "_swaps"
_SKIPPED = {"metadata", "title", "desc", "namedview"}
_NOT_ID = re.compile(r"[^a-z0-9_-]+")
_NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)")


@dataclass
class Draft:
    id: str
    parent: str | None
    art: list[str] = field(default_factory=list)
    swaps: dict[str, str] = field(default_factory=dict)
    pivot: tuple[float, float] | None = None


@dataclass(frozen=True)
class ImportOptions:
    fps: int = 24
    duration_s: float = 4.0
    background: str | None = None
    # (target, source) pairs: the target part is drawn as the source, flipped left to right.
    mirrors: tuple[tuple[str, str], ...] = ()
    # (part, degrees) pairs: the part's own rotate, a rest pose its keyed turns add to.
    rests: tuple[tuple[str, float], ...] = ()


class SvgImporter:
    """Each named group is a part; loose shapes at the top become a part called `base`."""

    def scene(self, source: Path, options: ImportOptions) -> dict[str, object]:
        try:
            root = ElementTree.parse(source).getroot()
        except (OSError, ElementTree.ParseError) as error:
            raise AnimError(f"{source} cannot be read as SVG: {error}") from error
        if _tag(root) != "svg":
            raise AnimError(f"{source} is not an SVG document; its root is <{_tag(root)}>")
        drafts: list[Draft] = []
        loose = Draft("base", None)
        defs = [_markup(node) for node in root if _tag(node) == "defs"]
        for node in root:
            self._walk(node, loose, drafts, top=True)
        if loose.art:
            drafts.insert(0, loose)
        if defs and drafts:
            # Gradients and clips are found by id anywhere on the page, so one copy serves all.
            drafts[0].art.insert(0, "".join(defs))
        return assemble(drafts, _size(root, source), options, source)

    def _walk(
        self, node: ElementTree.Element, owner: Draft, drafts: list[Draft], top: bool
    ) -> None:
        tag = _tag(node)
        namespace = node.tag[1:].split("}")[0] if node.tag.startswith("{") else ""
        if tag in _SKIPPED or tag == "defs" or namespace not in ("", SVG_NS):
            return
        name = _name(node)
        if tag == "g" and name is not None:
            if "transform" in node.attrib:
                raise AnimError(
                    f"group {name} carries a transform; apply it to the shapes first "
                    "(in Inkscape, Object > Ungroup and group again, or Path > Object to Path)"
                )
            swapping = name.endswith(SWAPS_SUFFIX)
            own_id = part_id(name.removesuffix(SWAPS_SUFFIX) if swapping else name)
            draft = Draft(own_id, None if top else owner.id, pivot=_pivot_attribute(node, name))
            drafts.append(draft)
            for child in node:
                if swapping and _tag(child) == "g" and _name(child) is not None:
                    label = str(_name(child)).removeprefix(f"{own_id}_")
                    draft.swaps[label] = "".join(_markup(n) for n in child)
                elif _is_pivot_marker(child):
                    draft.pivot = _marker_centre(child)
                else:
                    self._walk(child, draft, drafts, top=False)
            return
        owner.art.append(_markup(node))


def assemble(
    drafts: list[Draft], size: tuple[float, float], options: ImportOptions, source: Path
) -> dict[str, object]:
    """The scene of the drafts in paint order, with no tracks yet."""
    if not drafts:
        raise AnimError(f"{source} has no shapes to make parts of")
    ids = [draft.id for draft in drafts]
    doubled = sorted({name for name in ids if ids.count(name) > 1})
    if doubled:
        raise AnimError(f"{source} names more than one group {', '.join(doubled)}")
    for target, original in options.mirrors:
        _mirror(drafts, target, original, size[0])
    LOG.info("imported %d parts from %s", len(drafts), source)
    # H.264 takes even sides only, and a scene may later get a background.
    width, height = (max(2, round(side / 2) * 2) for side in size)
    return {
        "scene_version": 2,
        "size": [width, height],
        "fps": options.fps,
        "duration_s": options.duration_s,
        "stepping": "twos",
        **({"background": options.background} if options.background else {}),
        "parts": _rested([_draft_part(draft, z) for z, draft in enumerate(drafts)], options.rests),
        "tracks": [],
    }


def _mirror(drafts: list[Draft], target: str, original: str, width: float) -> None:
    """Draws `target` as `original` flipped about the middle of its parent's art (the page's
    for a top-level part), so a bad off-hand limb from a part sheet is replaced by the good one."""
    by_id = {draft.id: draft for draft in drafts}
    source = by_id.get(original)
    if source is None:
        raise AnimError(f"--mirror {target}={original}: there is no part {original} to mirror")
    if target == original:
        raise AnimError(f"--mirror {target}={original}: a part cannot mirror itself")
    if target not in by_id:
        by_id[target] = Draft(target, source.parent)
        drafts.insert(drafts.index(source) + 1, by_id[target])
    draft = by_id[target]
    parent = by_id.get(draft.parent) if draft.parent is not None else None
    box = None if parent is None else markup_box("".join(parent.art))
    middle = width / 2 if box is None else (box[0] + box[2]) / 2
    flip = f'<g transform="matrix(-1 0 0 1 {round(2 * middle, 2):g} 0)">'
    draft.art = [flip + "".join(source.art) + "</g>"] if source.art else []
    draft.swaps = {label: flip + markup + "</g>" for label, markup in source.swaps.items()}
    if source.pivot is not None:
        draft.pivot = (2 * middle - source.pivot[0], source.pivot[1])
    LOG.info("%s is %s mirrored about x %g", target, original, middle)


def _rested(
    parts: list[dict[str, object]], rests: tuple[tuple[str, float], ...]
) -> list[dict[str, object]]:
    by_id = {part["id"]: part for part in parts}
    for name, degrees in rests:
        if name not in by_id:
            raise AnimError(f"--rest {name}={degrees:g}: there is no part {name}")
        by_id[name]["rotate"] = degrees
        LOG.info("%s rests turned %g degrees", name, degrees)
    return parts


def _draft_part(draft: Draft, z: int) -> dict[str, object]:
    art = "".join(draft.art)
    box = markup_box(art + "".join(draft.swaps.values()))
    pivot = draft.pivot
    if pivot is None:
        pivot = (0.0, 0.0) if box is None else ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    pivot = (round(pivot[0], 2), round(pivot[1], 2))
    # Art keeps the page's coordinates, so a part placed at its own pivot sits where it was drawn.
    part: dict[str, object] = {"id": draft.id, "parent": draft.parent, "pivot": list(pivot),
                               "position": list(pivot), "z": z}  # fmt: skip
    if art:
        part["art"] = art
    if draft.swaps:
        part["swaps"] = draft.swaps
    return part


def _tag(node: ElementTree.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def _name(node: ElementTree.Element) -> str | None:
    return node.get(INKSCAPE_LABEL) or node.get("id")


def part_id(name: str) -> str:
    cleaned = _NOT_ID.sub("_", name.strip().lower()).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"part_{cleaned}"
    return cleaned[:64]


def _pivot_attribute(node: ElementTree.Element, name: str) -> tuple[float, float] | None:
    raw = node.get("data-pivot")
    if raw is None:
        return None
    numbers = [float(n) for n in _NUMBER.findall(raw)]
    if len(numbers) != 2:
        raise AnimError(f"group {name}: data-pivot must be two numbers, x,y, got {raw!r}")
    return numbers[0], numbers[1]


def _is_pivot_marker(node: ElementTree.Element) -> bool:
    return is_pivot_name(_name(node) or "")


def is_pivot_name(name: str) -> bool:
    name = name.strip().lower()
    return name == "pivot" or name.endswith(("-pivot", "_pivot", " pivot"))


def _marker_centre(node: ElementTree.Element) -> tuple[float, float]:
    box = markup_box(_markup(node))
    if box is None:
        raise AnimError(f"the pivot marker {_name(node)} has no measurable shape")
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _markup(node: ElementTree.Element) -> str:
    """The element as SVG text, without editor attributes or namespace declarations."""
    copy = ElementTree.fromstring(ElementTree.tostring(node))
    for element in copy.iter():
        for key in [k for k in element.attrib if k.startswith("{")]:
            del element.attrib[key]
    ElementTree.register_namespace("", SVG_NS)
    text = ElementTree.tostring(copy, encoding="unicode")
    return re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", text)


def _size(root: ElementTree.Element, source: Path) -> tuple[float, float]:
    """The page in the art's own units: the viewBox when there is one, else width and height."""
    box = [float(n) for n in _NUMBER.findall(root.get("viewBox", ""))]
    if len(box) == 4:
        if box[0] or box[1]:
            raise AnimError(
                f"{source} has a viewBox starting at ({box[0]:g}, {box[1]:g}); "
                "move the drawing so the page starts at 0,0"
            )
        width, height = box[2], box[3]
    else:
        sides = [_NUMBER.findall(root.get(name, "")) for name in ("width", "height")]
        if not all(sides) or "%" in root.get("width", ""):
            raise AnimError(f"{source} gives neither a viewBox nor width and height")
        width, height = float(sides[0][0]), float(sides[1][0])
    return width, height
