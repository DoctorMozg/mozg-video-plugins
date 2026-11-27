"""The lists of names that models pick too often, as the set and the rows `data` shows."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from data_docs import entry_of, ids
from dramakit.data_names import names_entries
from dramakit.names import NameList, NameSet
from dramakit.names_loader import DEFAULT_PATH

Json = dict[str, Any]
MakeNameList = Callable[..., NameList]
MakeNameSet = Callable[..., NameSet]


class TestTheSet:
    def test_the_set_comes_first_and_its_lists_follow_in_the_order_of_the_file(
        self, small_names: NameSet
    ) -> None:
        assert ids(names_entries(small_names)) == [
            "llm_defaults.en",
            "llm_defaults.en/story_prompts",
            "llm_defaults.en/app_runs",
        ]

    def test_it_gives_the_names_of_every_list_by_kind(self, small_names: NameSet) -> None:
        group = entry_of(names_entries(small_names), "llm_defaults.en")

        assert dict(group.values) == {
            "story_prompts": {
                "given": ["Elias", "Mara"],
                "family": ["Voss"],
                "full": ["Elara Voss"],
            },
            "app_runs": {"given": ["Lyra"]},
        }

    def test_it_names_its_lists_and_has_no_sources_of_its_own(self, small_names: NameSet) -> None:
        group = entry_of(names_entries(small_names), "llm_defaults.en")

        assert (group.rows, group.evidence, group.aliases) == (
            ("llm_defaults.en/story_prompts", "llm_defaults.en/app_runs"),
            (),
            (),
        )

    def test_it_counts_its_lists(self, small_names: NameSet) -> None:
        assert entry_of(names_entries(small_names), "llm_defaults.en").summary == "2 lists"

    def test_one_list_is_counted_in_the_singular(self, make_name_set: MakeNameSet) -> None:
        group = entry_of(names_entries(make_name_set()), "llm_defaults.en")

        assert group.summary == "1 list"

    def test_it_says_what_the_set_holds(self, small_names: NameSet) -> None:
        group = entry_of(names_entries(small_names), "llm_defaults.en")

        assert group.what == "Names that models choose again and again."


class TestTheLists:
    def test_a_list_gives_its_names_by_kind_and_its_sources(self, small_names: NameSet) -> None:
        row = entry_of(names_entries(small_names), "llm_defaults.en/story_prompts")
        item = small_names.get("story_prompts")

        assert (dict(row.values), row.what, row.evidence, row.rows) == (
            {"given": ["Elias", "Mara"], "family": ["Voss"], "full": ["Elara Voss"]},
            item.what,
            item.evidence,
            (),
        )

    def test_a_kind_the_list_has_no_names_of_is_left_out(self, small_names: NameSet) -> None:
        row = entry_of(names_entries(small_names), "llm_defaults.en/app_runs")

        assert dict(row.values) == {"given": ["Lyra"]}

    def test_the_listing_counts_the_names_of_each_kind(self, small_names: NameSet) -> None:
        entries = names_entries(small_names)

        assert (
            entry_of(entries, "llm_defaults.en/story_prompts").summary,
            entry_of(entries, "llm_defaults.en/app_runs").summary,
        ) == ("2 given, 1 family, 1 full", "1 given")

    def test_a_list_of_family_names_alone_shows_only_those(
        self, make_name_list: MakeNameList, make_name_set: MakeNameSet
    ) -> None:
        only_family = make_name_list(id="surnames", given=(), family=("Voss", "Vex"), full=())

        row = entry_of(
            names_entries(make_name_set(lists=(only_family,))), "llm_defaults.en/surnames"
        )

        assert (dict(row.values), row.summary) == ({"family": ["Voss", "Vex"]}, "2 family")


class TestShippedNames:
    def test_every_row_the_rules_can_name_is_listed_once(self, shipped_names: NameSet) -> None:
        listed = ids(names_entries(shipped_names))
        named = [row for row, _ in shipped_names.rows()]

        assert (len(set(listed)), set(named) <= set(listed)) == (len(listed), True)

    def test_a_group_is_followed_by_exactly_its_rows(self, shipped_names: NameSet) -> None:
        entries = names_entries(shipped_names)

        assert ids(entries) == [entries[0].id, *entries[0].rows]

    def test_the_names_shown_are_those_the_file_holds(self, shipped_names: NameSet) -> None:
        raw: Json = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
        shown = {
            each.id.split("/")[1]: dict(each.values) for each in names_entries(shipped_names)[1:]
        }

        assert shown == {
            item["id"]: {kind: item[kind] for kind in ("given", "family", "full") if kind in item}
            for item in raw["lists"]
        }
