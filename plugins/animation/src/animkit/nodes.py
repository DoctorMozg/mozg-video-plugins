"""The node rule a 2D scene and a 3D stage share: each node names an optional parent and moves,
turns and scales with it, as world = parent.world * T(anchor + position) * R * S * T(-pivot).
"""

from __future__ import annotations

from collections.abc import Mapping

from animkit.scene_model import SceneError


class NodeTree:
    """The parent links of one file's nodes; `noun` names a node in messages (part, object)."""

    def __init__(self, parents: Mapping[str, str | None], noun: str) -> None:
        self._parents = dict(parents)
        self._noun = noun

    def check(self) -> None:
        """Refuses a parent that is no node of the file, and parents that form a loop."""
        article = "an" if self._noun[0] in "aeiou" else "a"
        for node, parent in self._parents.items():
            if parent is not None and parent not in self._parents:
                raise SceneError(
                    f"{self._noun} {node} names parent {parent}, "
                    f"which is not {article} {self._noun}"
                )
        for node in self._parents:
            seen = [node]
            parent = self._parents[node]
            while parent is not None:
                if parent in seen:
                    raise SceneError(f"{self._noun}s form a loop: {' > '.join([*seen, parent])}")
                seen.append(parent)
                parent = self._parents[parent]

    def ancestors(self, node: str) -> list[str]:
        """The parent, its parent and so on up to a root; call after check."""
        found: list[str] = []
        parent = self._parents[node]
        while parent is not None:
            found.append(parent)
            parent = self._parents[parent]
        return found

    def ordered(self) -> list[str]:
        """Every node after its parent, in file order otherwise; call after check."""
        order: list[str] = []
        done: set[str] = set()

        def visit(node: str) -> None:
            if node in done:
                return
            parent = self._parents[node]
            if parent is not None:
                visit(parent)
            done.add(node)
            order.append(node)

        for node in self._parents:
            visit(node)
        return order
