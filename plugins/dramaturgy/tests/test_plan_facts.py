"""The story facts resolve: their ids, their beats, their subjects and their replacements."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_facts import story_facts
from issue_docs import one, paths, skipped
from package_docs import MakeSubject
from stage_docs import cut, subject_at

MakeDocument = Callable[..., Json]

KEY: Json = {
    "id": "f1",
    "beat_id": "b1",
    "subject": "the fisherman",
    "subject_id": "fisherman",
    "kind": "holds",
    "value": "the fisherman holds the brass key",
    "superseded_by": "f2",
}
LOST: Json = {
    "id": "f2",
    "beat_id": "b2",
    "subject": "the brass key",
    "kind": "free",
    "value": "the key is gone",
}


def with_facts(*facts: Json) -> dict[str, object]:
    return {"script.facts": list(facts)}


class TestFactsThatResolve:
    def test_the_facts_of_the_generated_example_resolve(self, make_subject: MakeSubject) -> None:
        assert story_facts(make_subject()) == []

    def test_the_footage_example_lists_no_fact_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: story_facts(make_subject(base="kitchen"))) == (
            "the script map lists no fact"
        )

    def test_a_fact_replaced_by_a_later_one_is_no_finding(self, make_subject: MakeSubject) -> None:
        assert story_facts(make_subject(with_facts(KEY, LOST))) == []

    @pytest.mark.parametrize("bound", ["fisherman", "harbour", "boat"])
    def test_a_subject_may_be_a_character_a_location_or_a_prop(
        self, make_subject: MakeSubject, bound: str
    ) -> None:
        assert story_facts(make_subject(with_facts({**KEY, "subject_id": bound}, LOST))) == []

    def test_a_replacement_later_in_the_same_beat_comes_after(
        self, make_subject: MakeSubject
    ) -> None:
        assert story_facts(make_subject(with_facts(KEY, {**LOST, "beat_id": "b1"}))) == []


class TestEachFailureIsNamed:
    def test_an_id_taken_twice_is_named_at_the_second(self, make_subject: MakeSubject) -> None:
        issue = one(story_facts(make_subject(with_facts(LOST, {**LOST, "beat_id": "b1"}))))

        assert (issue.path, issue.message) == (
            "script.facts[1].id",
            "The fact id 'f2' is already the id of script.facts[0].",
        )

    def test_a_beat_the_map_does_not_have_is_named_with_the_beats_it_has(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(story_facts(make_subject(with_facts({**LOST, "beat_id": "b9"}))))

        assert (issue.path, issue.message, issue.quote) == (
            "script.facts[0].beat_id",
            "Fact 'f2' is established in the beat 'b9', which the package does not have.",
            "script.facts[0].beat_id is 'b9'; the ids in script.beats[].id are 'b1', 'b2'",
        )

    def test_a_subject_the_bible_does_not_have_is_named_with_its_records(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(story_facts(make_subject(with_facts({**KEY, "subject_id": "ghost"}, LOST))))

        assert (issue.path, issue.message, issue.quote) == (
            "script.facts[0].subject_id",
            "Fact 'f1' is about 'ghost', which the package does not have.",
            "script.facts[0].subject_id is 'ghost'; the ids in characters[].id, locations[].id "
            "and props[].id are 'fisherman', 'narrator', 'harbour', 'boat'",
        )

    def test_a_footage_piece_has_no_bible_to_bind_a_subject_to(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            story_facts(make_subject(with_facts({**KEY, "superseded_by": None}), base="kitchen"))
        )

        assert issue.quote == (
            "script.facts[0].subject_id is 'fisherman'; characters[].id, locations[].id and "
            "props[].id lists no id"
        )

    def test_a_replacement_that_is_no_fact_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(story_facts(make_subject(with_facts({**KEY, "superseded_by": "f9"}, LOST))))

        assert (issue.path, issue.message) == (
            "script.facts[0].superseded_by",
            "Fact 'f1' is replaced by the fact 'f9', which the package does not have.",
        )

    def test_every_failure_is_named_in_the_order_of_the_checks(
        self, make_subject: MakeSubject
    ) -> None:
        broken = with_facts(
            {**KEY, "beat_id": "b9", "subject_id": "ghost", "superseded_by": "f9"},
            {**LOST, "superseded_by": "f1"},
            LOST,
        )

        assert paths(story_facts(make_subject(broken))) == [
            "script.facts[2].id",
            "script.facts[0].beat_id",
            "script.facts[0].subject_id",
            "script.facts[0].superseded_by",
        ]


class TestAReplacementComesLater:
    def test_one_from_an_earlier_beat_is_named_with_both_beats(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            story_facts(
                make_subject(
                    with_facts({**KEY, "superseded_by": None}, {**LOST, "superseded_by": "f1"})
                )
            )
        )

        assert (issue.path, issue.message, issue.quote) == (
            "script.facts[1].superseded_by",
            "Fact 'f2' is replaced by 'f1', which the story does not establish after it.",
            "script.facts[1].superseded_by is 'f1', of beat 'b1' at 0 s; 'f2' is of beat 'b2' "
            "at 8 s",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(story_facts(make_subject(with_facts({**KEY, "superseded_by": "f1"}))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name a fact that the story establishes after 'f1', or move 'f1' later.",
        )

    @pytest.mark.parametrize(
        "facts",
        [
            pytest.param(({**KEY, "superseded_by": "f1"},), id="itself"),
            pytest.param(
                ({**LOST, "beat_id": "b1"}, {**KEY, "superseded_by": "f2"}), id="listed before"
            ),
        ],
    )
    def test_one_listed_no_later_in_the_same_beat_is_named(
        self, make_subject: MakeSubject, facts: tuple[Json, ...]
    ) -> None:
        issue = one(story_facts(make_subject(with_facts(*facts))))

        assert issue.quote.endswith("which beat 'b1' lists no later than 'f1'")

    def test_later_means_later_in_time_not_in_the_list_of_beats(
        self, make_subject: MakeSubject
    ) -> None:
        swapped = {
            **with_facts(KEY, LOST),
            "script.beats[0].start_s": 8,
            "script.beats[0].end_s": 16,
            "script.beats[1].start_s": 0,
            "script.beats[1].end_s": 8,
        }

        assert paths(story_facts(make_subject(swapped))) == ["script.facts[0].superseded_by"]

    def test_a_fact_of_no_beat_is_left_to_the_beat_finding(self, make_subject: MakeSubject) -> None:
        issues = story_facts(make_subject(with_facts(KEY, {**LOST, "beat_id": "b9"})))

        assert paths(issues) == ["script.facts[1].beat_id"]


class TestAStoryBeforeItsBible:
    def test_a_bound_subject_waits_for_the_bible_and_the_rest_is_checked(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        document = cut(
            make_document(with_facts({**KEY, "subject_id": "ghost"}, LOST, LOST)), "story"
        )

        assert paths(story_facts(subject_at(document, "story", shipped_catalog))) == [
            "script.facts[2].id"
        ]
