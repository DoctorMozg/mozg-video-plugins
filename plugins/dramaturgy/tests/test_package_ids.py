"""The two faults the package rules share: a reference to no record, and an id used twice."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from dramakit.findings import FixKind
from dramakit.package_ids import IdGroup, Reference, dangling, repeated
from issue_docs import one

KNOWN = ("sc1", "sc2")


@dataclass(frozen=True)
class Record:
    id: str


def reference(named: str, known: tuple[str, ...] = KNOWN, where: str = "scenes[].id") -> Reference:
    return Reference("shots[1].scene_id", "Shot 's02' belongs to the scene", named, known, where)


def groups(*sections: tuple[str, str, list[str]]) -> list[IdGroup]:
    return [IdGroup(name, noun, [Record(each) for each in ids]) for name, noun, ids in sections]


class TestDangling:
    def test_an_id_the_package_has_is_no_finding(self) -> None:
        assert dangling([reference("sc2")]) == []

    def test_no_reference_is_no_finding(self) -> None:
        assert dangling([]) == []

    def test_an_id_it_lacks_is_a_finding_at_the_field_that_names_it(self) -> None:
        issue = one(dangling([reference("sc9")]))

        assert (issue.path, issue.message) == (
            "shots[1].scene_id",
            "Shot 's02' belongs to the scene 'sc9', which the package does not have.",
        )

    def test_the_quote_gives_the_ids_that_would_have_been_right(self) -> None:
        issue = one(dangling([reference("sc9")]))

        assert issue.quote == "shots[1].scene_id is 'sc9'; the ids in scenes[].id are 'sc1', 'sc2'"

    def test_the_fix_is_for_a_writer_to_make(self) -> None:
        issue = one(dangling([reference("sc9")]))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name an id the package has, or add a record with the id 'sc9'.",
        )

    def test_a_list_with_no_ids_says_so_instead_of_listing_nothing(self) -> None:
        issue = one(dangling([reference("sc9", known=())]))

        assert issue.quote == "shots[1].scene_id is 'sc9'; scenes[].id lists no id"

    def test_a_long_list_of_ids_is_cut_after_eight(self) -> None:
        many = tuple(f"sc{n}" for n in range(12))

        assert one(dangling([reference("x", known=many)])).quote.endswith("'sc7' and 4 more")

    def test_what_the_record_lacks_can_be_worded_for_the_kind_of_id(self) -> None:
        asked = Reference("assets[0].subject_id", "Asset 'a' shows", "x", (), "ids", "is no one")

        assert one(dangling([asked])).message == "Asset 'a' shows 'x', which is no one."

    def test_every_reference_that_fails_is_a_finding_in_the_order_given(self) -> None:
        issues = dangling([reference("sc9"), reference("sc1"), reference("sc8")])

        assert [issue.message.split("'")[3] for issue in issues] == ["sc9", "sc8"]


class TestRepeated:
    def test_ids_that_differ_are_no_finding(self) -> None:
        assert list(repeated(groups(("shots", "shot", ["a", "b"])), "its list")) == []

    def test_the_second_definition_is_the_finding(self) -> None:
        issue = one(list(repeated(groups(("shots", "shot", ["a", "b", "a"])), "its list")))

        assert (issue.path, issue.message) == (
            "shots[2].id",
            "The shot id 'a' is already the id of shots[0].",
        )

    def test_the_quote_says_which_set_the_id_has_to_be_unique_in(self) -> None:
        issue = one(list(repeated(groups(("shots", "shot", ["a", "a"])), "its list")))

        assert issue.quote == (
            "shots[1].id is 'a', as shots[0].id is; an id names one record of its list"
        )

    def test_the_fix_names_the_kind_of_record_when_the_set_holds_one_kind(self) -> None:
        issue = one(list(repeated(groups(("narration", "narration line", ["a", "a"])), "its list")))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give one of the two narration lines another id, "
            "and point what names it at the right one.",
        )

    def test_a_third_definition_is_reported_against_the_first(self) -> None:
        issues = list(repeated(groups(("shots", "shot", ["a", "a", "a"])), "its list"))

        assert [issue.message for issue in issues] == [
            "The shot id 'a' is already the id of shots[0].",
            "The shot id 'a' is already the id of shots[0].",
        ]

    def test_lists_that_share_a_set_repeat_each_others_ids(self) -> None:
        both = groups(("characters", "character", ["a"]), ("props", "prop", ["b", "a"]))

        issue = one(list(repeated(both, "the characters and props together")))

        assert (issue.path, issue.message) == (
            "props[1].id",
            "The prop id 'a' is already the id of characters[0].",
        )

    def test_the_fix_and_the_quote_of_a_shared_set_speak_of_records(self) -> None:
        both = groups(("characters", "character", ["a"]), ("props", "prop", ["a"]))

        issue = one(list(repeated(both, "the characters and props together")))

        assert (issue.quote, issue.suggested_fix) == (
            "props[0].id is 'a', as characters[0].id is; "
            "an id names one record of the characters and props together",
            "Give one of the two records another id, and point what names it at the right one.",
        )

    @pytest.mark.parametrize("ids", [[], ["a"]])
    def test_a_list_too_short_to_repeat_is_no_finding(self, ids: list[str]) -> None:
        assert list(repeated(groups(("shots", "shot", ids)), "its list")) == []
