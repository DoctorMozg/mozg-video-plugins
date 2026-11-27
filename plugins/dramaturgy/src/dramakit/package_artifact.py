"""What a reviewer reads of a package: the package without its tail, and the lines of its script."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import PurePath

from dramakit.allowance import Allowance, read_allowance
from dramakit.fields import Fields
from dramakit.fountain_clean import BYTE_ORDER_MARK
from dramakit.package_places import ABSENT, canonical_path, document_place, script_place
from dramakit.quoted_text import quote_form
from dramakit.text import require_str

# The tail holds the findings of earlier reviews, which a reviewer must not take as evidence.
TAIL = "tail"


def script_lines(text: str) -> tuple[str, ...]:
    """The lines of a script file as a place counts them: the first one is line 1."""
    body = require_str(text, "the script text").removeprefix(BYTE_ORDER_MARK)
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # A closing line break ends the last line; it does not start another one.
    if lines[-1] == "":
        lines.pop()
    return tuple(lines)


def _strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, Mapping):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


@dataclass(frozen=True)
class Artifact:
    """The decoded package file without its tail, and the lines of the script file it names."""

    view: Mapping[str, object]
    # None where the script file is not read, which differs from a script file that is empty.
    script: tuple[str, ...] | None
    # The names the script file goes by in a place such as `harbour.fountain:12`.
    names: frozenset[str]

    @classmethod
    def of(cls, document: object, script_text: str | None) -> Artifact:
        if not isinstance(document, Mapping):
            raise ValueError(f"a package is a JSON object, got {type(document).__name__}")
        view = {key: value for key, value in document.items() if key != TAIL}
        lines = None if script_text is None else script_lines(script_text)
        return cls(view, lines, _names_of(view))

    @cached_property
    def digest(self) -> str:
        """The sha256 of what a reviewer reads: the package without its tail and the script lines.
        A finding records it, so that a later decision can tell whether the package changed since.
        """
        text = json.dumps(
            {"view": self.view, "script": self.script}, sort_keys=True, ensure_ascii=False
        )
        return hashlib.sha256(text.encode()).hexdigest()

    @cached_property
    def allowances(self) -> tuple[Allowance, ...]:
        """What the brief allows, as the owner recorded it; none where the brief has none."""
        brief = self.view.get("brief")
        if not isinstance(brief, Mapping):
            return ()
        return Fields(brief, "brief").items("allowances", read_allowance)

    @property
    def lines(self) -> tuple[str, ...]:
        return self.script or ()

    @property
    def script_read(self) -> bool:
        return self.script is not None

    @cached_property
    def texts(self) -> tuple[str, ...]:
        """Every text of the package, every script line and every script paragraph in
        `quote_form`; a paragraph is there for a quote that runs over a line break.
        """
        paragraphs = "\n".join(self.lines).split("\n\n")
        return tuple(quote_form(text) for text in (*_strings(self.view), *self.lines, *paragraphs))

    def contains(self, text: str) -> bool:
        """Whether a text in `quote_form` is part of any text of the artifact."""
        return any(text in each for each in self.texts)

    def under(self, path: str) -> list[str] | None:
        """The texts below a place in `quote_form`, or None where the path names no place."""
        place = script_place(path)
        if place is not None:
            name, number = place
            if name in self.names and 1 <= number <= len(self.lines):
                return [quote_form(self.lines[number - 1])]
            return None
        node = document_place(self.view, path)
        return None if node is ABSENT else [quote_form(text) for text in _strings(node)]

    def canonical(self, path: str) -> str:
        """The path with each position written as the id of the item there; see `canonical_path`."""
        return canonical_path(path, self.view)


def _names_of(view: Mapping[str, object]) -> frozenset[str]:
    script = view.get("script")
    name = script.get("file") if isinstance(script, Mapping) else None
    if not isinstance(name, str) or not name:
        return frozenset()
    return frozenset({name, PurePath(name).name})
