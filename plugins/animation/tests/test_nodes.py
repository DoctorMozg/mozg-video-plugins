"""The parent links that 2D parts and 3D objects share."""

from __future__ import annotations

import pytest
from animkit.nodes import NodeTree
from animkit.scene_model import SceneError

CHAIN = {"body": None, "arm": "body", "hand": "arm", "paper": "hand", "lamp": None}


class TestAValidTree:
    def test_it_checks_and_names_each_nodes_ancestors_nearest_first(self) -> None:
        tree = NodeTree(CHAIN, "part")

        tree.check()

        assert tree.ancestors("paper") == ["hand", "arm", "body"]
        assert tree.ancestors("lamp") == []

    def test_it_orders_every_node_after_its_parent_whatever_the_file_order(self) -> None:
        tree = NodeTree(
            {"paper": "hand", "hand": "arm", "lamp": None, "arm": "body", "body": None}, "object"
        )

        order = tree.ordered()

        assert order == ["body", "arm", "hand", "paper", "lamp"]


class TestARefusedTree:
    @pytest.mark.parametrize(
        ("parents", "message"),
        [
            ({"arm": "body"}, "part arm names parent body, which is not a part"),
            ({"arm": "arm"}, "parts form a loop: arm > arm"),
            ({"a": "c", "b": "a", "c": "b"}, "parts form a loop: a > c > b > a"),
        ],
        ids=["missing parent", "itself", "loop"],
    )
    def test_it_names_the_node_and_the_link(
        self, parents: dict[str, str | None], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            NodeTree(parents, "part").check()

    def test_the_noun_is_the_files_own(self) -> None:
        with pytest.raises(
            SceneError, match="object cup names parent tray, which is not an object"
        ):
            NodeTree({"cup": "tray"}, "object").check()
