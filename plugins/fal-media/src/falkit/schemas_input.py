"""The input schema of one endpoint, with its age, read by field path."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from falkit.config import STALE_AFTER_DAYS
from falkit.schemas_index import require_endpoint
from falkit.text import quoted
from falkit.validate import is_number, is_whole, require_day

Node = Mapping[str, object]

# `name`, `name[]` for the items of an array, and `a.b[].c` to go deeper.
_PATH = re.compile(r"[^.\[\]]+(?:\[\])?(?:\.[^.\[\]]+(?:\[\])?)*")
_NAME = re.compile(r"[^.\[\]]+")
_ARRAY = "[]"
# fal states such pairs only in prose, e.g. music's seed "Can only be used with composition_plan".
_ONLY_WITH = re.compile(r"(?:only be used with|used only in conjunction with) (\w+)", re.IGNORECASE)


def _require_path(path: object) -> str:
    if not isinstance(path, str) or not _PATH.fullmatch(path):
        raise ValueError(
            f"path must be field names joined by dots, with [] after an array, got {quoted(path)}"
        )
    return path


def as_list(value: object) -> list[object]:
    """The value if it is a list, else an empty one, so a malformed keyword reads as absent."""
    return value if isinstance(value, list) else []


def branches(node: Node) -> list[Node]:
    """The shapes listed in a node's `anyOf` and `oneOf`; a nullable field has null among them."""
    listed = [*as_list(node.get("anyOf")), *as_list(node.get("oneOf"))]
    return [branch for branch in listed if isinstance(branch, Mapping)]


def type_names(node: Node) -> tuple[str, ...]:
    """The JSON types a shape declares with `type`, which is one name or a list of names."""
    declared = node.get("type")
    names = [declared] if isinstance(declared, str) else as_list(declared)
    return tuple(name for name in names if isinstance(name, str))


def leaves(node: Node) -> list[Node]:
    """The shapes a field may take: the node itself, or the shapes inside its anyOf and oneOf."""
    options = branches(node)
    if not options:
        return [node]
    return [leaf for option in options for leaf in leaves(option)]


def _children(node: Node, name: str) -> list[Node]:
    found = [
        properties[name]
        for leaf in leaves(node)
        if isinstance(properties := leaf.get("properties"), Mapping) and name in properties
    ]
    return [child for child in found if isinstance(child, Mapping)]


def _items(node: Node) -> list[Node]:
    found = [leaf.get("items") for leaf in leaves(node)]
    return [item for item in found if isinstance(item, Mapping)]


def _names(nodes: list[Node]) -> list[str]:
    """The fields the shapes list, once each; a name that no path can spell is left out."""
    listed = [
        name
        for node in nodes
        for leaf in leaves(node)
        if isinstance(properties := leaf.get("properties"), Mapping)
        for name in properties
    ]
    return [
        name
        for name in dict.fromkeys(listed)
        if _NAME.fullmatch(name) and any(_children(node, name) for node in nodes)
    ]


def _collect(nodes: list[Node], prefix: str, found: list[str]) -> None:
    for name in _names(nodes):
        path = f"{prefix}{name}"
        children = [child for node in nodes for child in _children(node, name)]
        found.append(path)
        _collect(children, f"{path}.", found)
        items = [item for child in children for item in _items(child)]
        if items:
            found.append(f"{path}{_ARRAY}")
            _collect(items, f"{path}{_ARRAY}.", found)


@dataclass(frozen=True)
class InputSchema:
    """The object a queue submit takes, its $refs inlined, with the day it was pinned."""

    endpoint: str
    fetched_on: date
    age_days: int
    schema: Node

    def __post_init__(self) -> None:
        require_endpoint(self.endpoint)
        require_day(self.fetched_on, "fetched_on")
        if not is_whole(self.age_days):
            raise ValueError(f"age_days must be a whole number, got {self.age_days!r}")
        if not isinstance(self.schema.get("properties"), Mapping):
            raise ValueError("schema must be an object schema with properties")

    @property
    def is_stale(self) -> bool:
        return self.age_days > STALE_AFTER_DAYS

    @property
    def properties(self) -> tuple[str, ...]:
        """The names of the fields the submit takes."""
        found = self.schema["properties"]
        return tuple(found) if isinstance(found, Mapping) else ()

    @property
    def ordered_properties(self) -> tuple[str, ...]:
        """The fields in the order of fal's own form (`x-fal-order-properties`), the rest after."""
        listed = [
            name
            for name in as_list(self.schema.get("x-fal-order-properties"))
            if name in self.properties
        ]
        return tuple(dict.fromkeys([*listed, *self.properties]))

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(str(name) for name in as_list(self.schema.get("required")))

    def paths(self) -> tuple[str, ...]:
        """Every field path below the root, a field before those inside it, in document order."""
        found: list[str] = []
        _collect([self.schema], "", found)
        return tuple(found)

    def has_field(self, path: str) -> bool:
        return bool(self._nodes(path))

    def is_required(self, path: str) -> bool:
        """Whether the object that holds the field lists it under `required`, in any shape."""
        step, holders = self._holders(path)
        return any(
            step in as_list(leaf.get("required")) for node in holders for leaf in leaves(node)
        )

    def is_always_required(self, path: str) -> bool:
        """Whether every object shape that may hold the field lists it; a variant may go without."""
        step, holders = self._holders(path)
        shapes = [
            leaf
            for node in holders
            for leaf in leaves(node)
            if isinstance(leaf.get("properties"), Mapping)
        ]
        return bool(shapes) and all(step in as_list(leaf.get("required")) for leaf in shapes)

    def description(self, path: str) -> str:
        """What the endpoint says the field is for; empty if it says nothing, as fal wrote it."""
        texts = (node.get("description") for node in self._nodes(path))
        return next((text for text in texts if isinstance(text, str) and text.strip()), "")

    def needs(self, field: str) -> str | None:
        """The sibling field a top-level field is only taken with, as its description says."""
        found = _ONLY_WITH.search(self.description(field))
        if found is None or found.group(1) not in self.properties:
            return None
        return found.group(1)

    def types(self, path: str) -> tuple[str, ...]:
        """The JSON types the field may take, in the order of the document; null if nullable."""
        names = [name for shape in self.alternatives(path) for name in type_names(shape)]
        return tuple(dict.fromkeys(names))

    def defaults(self, path: str) -> tuple[object, ...]:
        """What the endpoint assumes when the field is left out; empty if it states nothing."""
        return tuple(node["default"] for node in self._nodes(path) if "default" in node)

    def alternatives(self, path: str) -> tuple[Node, ...]:
        """The shapes a field may take, null included; empty if the field does not exist."""
        return tuple(leaf for node in self._nodes(path) for leaf in leaves(node))

    def values(self, path: str) -> tuple[object, ...]:
        """Every value the field lists with `enum` or `const`, whichever shape lists it."""
        found: list[object] = []
        for shape in self.alternatives(path):
            found.extend(as_list(shape.get("enum")))
            if "const" in shape:
                found.append(shape["const"])
        return tuple(found)

    def limits(self, path: str, keyword: str) -> tuple[float, ...]:
        """The numbers a keyword such as `maximum` holds, one for each shape that states it."""
        stated = [shape.get(keyword) for shape in self.alternatives(path)]
        return tuple(number for number in stated if is_number(number))

    def _holders(self, path: str) -> tuple[str, list[Node]]:
        """The last step of a path and the nodes of the object that holds it."""
        parent, _, step = _require_path(path).rpartition(".")
        return step, self._nodes(parent) if parent else [self.schema]

    def _nodes(self, path: str) -> list[Node]:
        nodes: list[Node] = [self.schema]
        for step in _require_path(path).split("."):
            name = step.removesuffix(_ARRAY)
            nodes = [child for node in nodes for child in _children(node, name)]
            if step.endswith(_ARRAY):
                nodes = [item for node in nodes for item in _items(node)]
        return nodes
