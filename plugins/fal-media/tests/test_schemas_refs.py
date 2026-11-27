"""Inlining of local $refs: what is followed, what is kept, and what is refused."""

from __future__ import annotations

import copy
import logging
from collections.abc import Mapping

import pytest
from falkit.schemas_index import SchemaDataError
from falkit.schemas_refs import MAX_NODES, Dereferencer, pointer_parts

Doc = dict[str, object]

DEFS: Doc = {
    "defs": {
        "Name": {"type": "string", "minLength": 1},
        "Size": {"type": "object", "properties": {"width": {"$ref": "#/defs/Whole"}}},
        "Whole": {"type": "integer", "minimum": 1},
        "a/b": {"type": "boolean"},
        "c~d": {"type": "null"},
        "with space": {"type": "number"},
    },
    "list": ["zero", {"deep": 1}],
}


def resolve(node: object, document: Mapping[str, object] | None = None, **options: int) -> object:
    return Dereferencer(DEFS if document is None else document, **options).resolve(node)


class TestPointerParts:
    @pytest.mark.parametrize(
        ("ref", "parts"),
        [
            ("#/components/schemas/Name", ["components", "schemas", "Name"]),
            ("#/a", ["a"]),
            ("#/a~1b/c~0d", ["a/b", "c~d"]),
            ("#/a~01", ["a~1"]),
            ("#/a~10", ["a/0"]),
            ("#/a%20b", ["a b"]),
            ("#/a%2Fb/c", ["a/b", "c"]),
            ("#/a%7Eb", ["a~b"]),
            ("#/", [""]),
            ("#//a", ["", "a"]),
            ("#/a/", ["a", ""]),
        ],
    )
    def test_the_keys_are_what_the_pointer_and_the_uri_escapes_spell(
        self, ref: str, parts: list[str]
    ) -> None:
        assert pointer_parts(ref) == parts

    @pytest.mark.parametrize(
        "ref",
        [
            "#",
            "",
            "other.json#/a",
            "https://example.com/x.json#/a",
            "/a/b",
            "#a/b",
            " #/a",
            None,
            5,
            ["#/a"],
            {"$ref": "#/a"},
        ],
    )
    def test_anything_but_a_local_pointer_is_refused(self, ref: object) -> None:
        with pytest.raises(SchemaDataError, match=r"only a local reference like"):
            pointer_parts(ref)

    def test_the_refused_reference_is_shown(self) -> None:
        with pytest.raises(SchemaDataError, match=r"got 'other\.json#/a'"):
            pointer_parts("other.json#/a")


class TestCopy:
    @pytest.mark.parametrize("node", [None, True, 0, 1.5, "text", [], {}, [1, [2, {"a": None}]]])
    def test_a_node_without_references_comes_back_equal(self, node: object) -> None:
        assert resolve(node) == node

    def test_the_copy_shares_nothing_with_the_node(self) -> None:
        node = {"a": [{"b": 1}], "c": {"d": 2}}

        result = resolve(node)

        assert result is not node
        assert result["a"] is not node["a"]  # type: ignore[index]
        assert result["a"][0] is not node["a"][0]  # type: ignore[index]
        assert result["c"] is not node["c"]  # type: ignore[index]

    def test_the_document_is_left_as_it_was(self) -> None:
        document = copy.deepcopy(DEFS)

        result = resolve({"x": {"$ref": "#/defs/Size"}}, document)
        result["x"]["properties"]["width"]["minimum"] = 99  # type: ignore[index]

        assert document == DEFS

    def test_two_uses_of_one_target_are_two_copies(self) -> None:
        result = resolve({"a": {"$ref": "#/defs/Name"}, "b": {"$ref": "#/defs/Name"}})

        assert result["a"] == result["b"]  # type: ignore[index]
        assert result["a"] is not result["b"]  # type: ignore[index]


class TestFollow:
    def test_a_reference_is_replaced_by_its_target(self) -> None:
        assert resolve({"$ref": "#/defs/Name"}) == {"type": "string", "minLength": 1}

    def test_a_reference_inside_an_object_a_list_and_a_choice_is_found(self) -> None:
        node = {
            "a": [{"$ref": "#/defs/Name"}],
            "anyOf": [{"$ref": "#/defs/Whole"}, {"type": "null"}],
        }

        assert resolve(node) == {
            "a": [{"type": "string", "minLength": 1}],
            "anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}],
        }

    def test_references_inside_a_target_are_followed_too(self) -> None:
        assert resolve({"$ref": "#/defs/Size"}) == {
            "type": "object",
            "properties": {"width": {"type": "integer", "minimum": 1}},
        }

    def test_the_target_may_be_a_list_or_a_plain_value(self) -> None:
        document = {"enums": ["a", "b"], "limit": 7}

        assert resolve({"x": {"$ref": "#/enums"}, "y": {"$ref": "#/limit"}}, document) == {
            "x": ["a", "b"],
            "y": 7,
        }

    @pytest.mark.parametrize(
        ("ref", "expected"),
        [
            ("#/defs/a~1b", {"type": "boolean"}),
            ("#/defs/c~0d", {"type": "null"}),
            ("#/defs/with%20space", {"type": "number"}),
            ("#/list/0", "zero"),
            ("#/list/1/deep", 1),
        ],
    )
    def test_escapes_and_list_positions_reach_their_target(
        self, ref: str, expected: object
    ) -> None:
        assert resolve({"$ref": ref}) == expected

    def test_what_stands_beside_a_reference_is_kept(self) -> None:
        node = {"$ref": "#/defs/Name", "description": "the title", "examples": ["x"]}

        assert resolve(node) == {
            "type": "string",
            "minLength": 1,
            "description": "the title",
            "examples": ["x"],
        }

    def test_what_stands_beside_a_reference_wins_over_the_target(self) -> None:
        node = {"$ref": "#/defs/Name", "minLength": 5}

        assert resolve(node) == {"type": "string", "minLength": 5}

    def test_a_reference_inside_what_stands_beside_one_is_followed(self) -> None:
        node = {"$ref": "#/defs/Name", "items": {"$ref": "#/defs/Whole"}}

        assert resolve(node)["items"] == {"type": "integer", "minimum": 1}  # type: ignore[index]

    def test_what_stands_beside_a_reference_to_a_plain_value_is_dropped(self) -> None:
        assert resolve({"$ref": "#/list/0", "description": "d"}) == "zero"

    def test_the_same_target_twice_in_a_row_is_no_loop(self) -> None:
        document = {"a": {"x": {"$ref": "#/c"}, "y": {"$ref": "#/c"}}, "c": {"v": 1}}

        assert resolve({"$ref": "#/a"}, document) == {"x": {"v": 1}, "y": {"v": 1}}

    def test_a_target_reached_by_two_paths_is_no_loop(self) -> None:
        document = {
            "top": {"left": {"$ref": "#/mid"}, "right": {"$ref": "#/mid"}},
            "mid": {"leaf": {"$ref": "#/leaf"}},
            "leaf": {"v": 1},
        }

        assert resolve({"$ref": "#/top"}, document) == {
            "left": {"leaf": {"v": 1}},
            "right": {"leaf": {"v": 1}},
        }


class TestRefusals:
    def test_a_reference_to_itself_is_a_loop(self) -> None:
        document = {"a": {"next": {"$ref": "#/a"}}}

        with pytest.raises(SchemaDataError, match=r"'#/a' leads back to itself: #/a -> #/a"):
            resolve({"$ref": "#/a"}, document)

    def test_a_loop_through_other_targets_names_the_way_round(self) -> None:
        document = {
            "a": {"to": {"$ref": "#/b"}},
            "b": {"to": {"$ref": "#/c"}},
            "c": {"to": {"$ref": "#/a"}},
        }

        with pytest.raises(
            SchemaDataError, match=r"leads back to itself: #/a -> #/b -> #/c -> #/a"
        ):
            resolve({"$ref": "#/a"}, document)

    def test_a_loop_is_named_from_where_it_closes_and_not_from_the_way_in(self) -> None:
        document = {
            "entry": {"to": {"$ref": "#/a"}},
            "a": {"to": {"$ref": "#/b"}},
            "b": {"to": {"$ref": "#/a"}},
        }

        with pytest.raises(SchemaDataError) as caught:
            resolve({"$ref": "#/entry"}, document)

        assert str(caught.value).endswith("leads back to itself: #/a -> #/b -> #/a")

    def test_a_loop_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        document = {"a": {"next": {"$ref": "#/a"}}}

        with caplog.at_level(logging.WARNING), pytest.raises(SchemaDataError):
            resolve({"$ref": "#/a"}, document)

        assert "the reference #/a leads back to itself" in caplog.text

    @pytest.mark.parametrize(
        ("ref", "missing"),
        [
            ("#/defs/Missing", "Missing"),
            ("#/nowhere/at/all", "nowhere"),
            ("#/defs/Name/type/deeper", "deeper"),
            ("#/defs/a/b", "a"),
            ("#/list/x", "x"),
            ("#/list/-1", "-1"),
            ("#/list/\u0661", "\u0661"),
            ("#/", ""),
        ],
    )
    def test_a_reference_to_nothing_names_the_step_that_is_missing(
        self, ref: str, missing: str
    ) -> None:
        with pytest.raises(SchemaDataError, match=rf"points at nothing: there is no '{missing}'"):
            resolve({"$ref": ref})

    def test_a_list_position_past_the_end_is_named(self) -> None:
        with pytest.raises(SchemaDataError, match=r"points at nothing: there is no item 2"):
            resolve({"$ref": "#/list/2"})

    @pytest.mark.parametrize(
        "ref", ["other.json#/a", "https://example.com/s.json", 5, None, ["#/defs/Name"]]
    )
    def test_a_reference_off_the_document_or_of_no_text_is_refused(self, ref: object) -> None:
        with pytest.raises(SchemaDataError, match=r"only a local reference like"):
            resolve({"$ref": ref})


class TestBudget:
    def test_a_node_count_at_the_budget_passes_and_one_more_does_not(self) -> None:
        node = {"a": 1}

        assert resolve(node, max_nodes=2) == node
        with pytest.raises(SchemaDataError, match=r"more than 1 nodes"):
            resolve(node, max_nodes=1)

    def test_a_target_counts_each_time_it_is_inlined(self) -> None:
        document = {"t": {"a": 1, "b": 2}}
        node = [{"$ref": "#/t"}, {"$ref": "#/t"}]

        assert resolve(node, document, max_nodes=100) == [{"a": 1, "b": 2}, {"a": 1, "b": 2}]
        with pytest.raises(SchemaDataError, match=r"more than 6 nodes"):
            resolve(node, document, max_nodes=6)

    def test_a_fan_out_that_doubles_at_each_level_is_stopped(self) -> None:
        document: Doc = {f"L{level}": [{"$ref": f"#/L{level + 1}"}] * 2 for level in range(40)}
        document["L40"] = 1

        with pytest.raises(SchemaDataError, match=r"more than 20000 nodes once its references"):
            resolve({"$ref": "#/L0"}, document)

    def test_the_default_budget_is_twenty_thousand_nodes(self) -> None:
        assert MAX_NODES == 20_000
        assert len(resolve(list(range(19_999)))) == 19_999  # type: ignore[arg-type]
        with pytest.raises(SchemaDataError, match=r"more than 20000 nodes"):
            resolve(list(range(20_000)))

    def test_the_budget_is_logged_when_it_runs_out(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING), pytest.raises(SchemaDataError):
            resolve([1, 2, 3], max_nodes=2)

        assert "a schema expands to more than 2 nodes" in caplog.text

    def test_every_call_has_a_budget_of_its_own(self) -> None:
        reader = Dereferencer(DEFS, max_nodes=2)

        assert reader.resolve({"a": 1}) == {"a": 1}
        assert reader.resolve({"a": 1}) == {"a": 1}


class TestConstruction:
    @pytest.mark.parametrize("document", [None, [], "text", 5, [("a", 1)]])
    def test_a_document_must_be_an_object(self, document: object) -> None:
        with pytest.raises(ValueError, match="document must be an object"):
            Dereferencer(document)  # type: ignore[arg-type]

    @pytest.mark.parametrize("budget", [0, -1, 1.5, "10", None, True])
    def test_a_budget_must_be_a_whole_number_from_one(self, budget: object) -> None:
        with pytest.raises(ValueError, match="max_nodes must be a whole number, 1 or more"):
            Dereferencer({}, max_nodes=budget)  # type: ignore[arg-type]
