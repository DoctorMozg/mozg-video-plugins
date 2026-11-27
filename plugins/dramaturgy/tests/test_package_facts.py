"""The story facts of the script map: how they are read, and how a package without any reads."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.errors import PackageError
from dramakit.package import Fact, Package
from dramakit.package_terms import FactKind
from stage_docs import cut, read_at

MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]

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


class TestReadingFacts:
    def test_each_fact_is_read_in_its_order_with_every_member(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"script.facts": [KEY, LOST]})

        assert package.script.facts == (
            Fact(
                id="f1",
                beat_id="b1",
                subject="the fisherman",
                subject_id="fisherman",
                kind=FactKind.HOLDS,
                value="the fisherman holds the brass key",
                superseded_by="f2",
            ),
            Fact(
                id="f2",
                beat_id="b2",
                subject="the brass key",
                kind=FactKind.FREE,
                value="the key is gone",
            ),
        )

    def test_a_package_with_no_facts_reads_none(self, make_package: MakePackage) -> None:
        assert make_package({"script.facts": None}).script.facts == ()

    @pytest.mark.parametrize(
        ("edit", "refusal"),
        [
            pytest.param({"value": None}, "script.facts[1].value is missing", id="no value"),
            pytest.param(
                {"kind": "dead"},
                "script.facts[1].kind must be one of ['alive', 'exited', 'holds', 'knows', 'at', "
                "'relation', 'counter', 'free'], got 'dead'",
                id="unknown kind",
            ),
            pytest.param(
                {"subject_id": 7},
                "script.facts[1].subject_id must be text, got a number",
                id="number",
            ),
        ],
    )
    def test_a_fact_that_is_no_fact_is_refused_where_it_is(
        self, make_package: MakePackage, edit: Json, refusal: str
    ) -> None:
        with pytest.raises(PackageError) as refused:
            make_package({"script.facts": [KEY, {**LOST, **edit}]})

        assert str(refused.value) == f"the harbour package: {refusal}"


class TestAStoryWrittenBeforeFacts:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_older_package_cut_at_its_story_reads_complete_with_no_fact(
        self, make_document: MakeDocument, base: str
    ) -> None:
        document = make_document(base=base)
        # 0.10.0 had no story facts, so the facts the harbour example now writes are taken out.
        document["script"] = {
            key: value for key, value in document["script"].items() if key != "facts"
        }
        older = {**cut(document, "story"), "contract_version": "0.10.0"}

        package = read_at(older, "story")

        assert (package.script.beats != (), package.script.facts) == (True, ())

    def test_facts_written_with_the_story_are_read_at_the_story(
        self, make_document: MakeDocument
    ) -> None:
        document = cut(make_document({"script.facts": [KEY, LOST]}), "story")

        assert [fact.id for fact in read_at(document, "story").script.facts] == ["f1", "f2"]
