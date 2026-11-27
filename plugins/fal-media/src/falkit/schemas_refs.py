"""Inlines the local $refs of a JSON schema, so a reader meets plain nested objects only."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from urllib.parse import unquote

from falkit.schemas_index import SchemaDataError
from falkit.text import quoted
from falkit.validate import require_whole

LOG = logging.getLogger(__name__)

# The input of one endpoint inlines to a few hundred nodes; far more means a fan-out in disguise.
MAX_NODES = 20_000
_REF = "$ref"


def pointer_parts(ref: object) -> list[str]:
    """The keys a local `#/a/b` reference walks, with the pointer and the URI escapes undone."""
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise SchemaDataError(
            f"only a local reference like '#/components/schemas/Name' is followed, "
            f"got {quoted(ref)}"
        )
    # RFC 6901 undoes `~1` before `~0`, so that `~01` reads as `~1` and not as `/`.
    return [unquote(part).replace("~1", "/").replace("~0", "~") for part in ref[2:].split("/")]


class Dereferencer:
    """Copies a part of a document with each local $ref replaced by what it points at."""

    def __init__(self, document: Mapping[str, object], max_nodes: int = MAX_NODES) -> None:
        if not isinstance(document, Mapping):
            raise ValueError(f"document must be an object, got {quoted(document)}")
        self._document = document
        self._max_nodes = require_whole(max_nodes, "max_nodes", 1)

    def resolve(self, node: object) -> object:
        """A fresh copy of `node`; a reference that loops, dangles or leaves the document raises."""
        return _Expansion(self._document, self._max_nodes).copy(node)


class _Expansion:
    """One run of the copy: the budget left and the references being followed right now."""

    def __init__(self, document: Mapping[str, object], budget: int) -> None:
        self._document = document
        self._budget = budget
        self._left = budget
        self._following: list[str] = []

    def copy(self, node: object) -> object:
        self._spend()
        if isinstance(node, Mapping):
            if _REF in node:
                return self._follow(node)
            return {key: self.copy(value) for key, value in node.items()}
        if isinstance(node, list):
            return [self.copy(item) for item in node]
        return node

    def _spend(self) -> None:
        self._left -= 1
        if self._left < 0:
            LOG.warning("a schema expands to more than %d nodes; giving up", self._budget)
            raise SchemaDataError(
                f"the schema expands to more than {self._budget} nodes once its references are "
                "inlined"
            )

    def _follow(self, node: Mapping[str, object]) -> object:
        ref = node[_REF]
        if isinstance(ref, str) and ref in self._following:
            loop = " -> ".join([*self._following[self._following.index(ref) :], ref])
            LOG.warning("the reference %s leads back to itself", ref)
            raise SchemaDataError(f"the reference {quoted(ref)} leads back to itself: {loop}")
        target = self._lookup(ref)
        self._following.append(str(ref))
        try:
            inlined = self.copy(target)
        finally:
            self._following.pop()
        beside = {key: self.copy(value) for key, value in node.items() if key != _REF}
        # fal writes a description and examples beside a reference; they are kept, none is lost.
        if beside and isinstance(inlined, dict):
            return {**inlined, **beside}
        return inlined

    def _lookup(self, ref: object) -> object:
        found: object = self._document
        for part in pointer_parts(ref):
            if isinstance(found, Mapping) and part in found:
                found = found[part]
            elif isinstance(found, list) and part.isascii() and part.isdecimal():
                found = self._item(found, int(part), ref)
            else:
                raise SchemaDataError(
                    f"the reference {quoted(ref)} points at nothing: there is no {quoted(part)}"
                )
        return found

    @staticmethod
    def _item(items: list[object], index: int, ref: object) -> object:
        if index >= len(items):
            raise SchemaDataError(
                f"the reference {quoted(ref)} points at nothing: there is no item {index}"
            )
        return items[index]
