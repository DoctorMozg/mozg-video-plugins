"""A fact states one thing with its evidence; a table of facts is what a rule rests on."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable

MakeEvidence = Callable[..., Evidence]


class TestFact:
    def test_a_fact_keeps_its_statement_and_its_evidence(self, make_evidence: MakeEvidence) -> None:
        entry = make_evidence()

        fact = Fact("the clip window in whole seconds", [entry])  # type: ignore[arg-type]

        assert (fact.what, fact.evidence) == ("the clip window in whole seconds", (entry,))

    @pytest.mark.parametrize("what", ["", "   ", "two\nlines", "tab\there", "bell\x07"])
    def test_a_statement_must_be_one_clean_line(
        self, make_evidence: MakeEvidence, what: str
    ) -> None:
        with pytest.raises(ValueError, match="what a data row says"):
            Fact(what, (make_evidence(),))

    def test_a_fact_without_evidence_is_refused_with_its_statement(self) -> None:
        with pytest.raises(ValueError, match="the row 'a thing' needs at least one evidence entry"):
            Fact("a thing", ())

    def test_a_fact_cannot_be_changed(self, make_evidence: MakeEvidence) -> None:
        fact = Fact("a thing", (make_evidence(),))

        with pytest.raises(AttributeError):
            fact.what = "other"  # type: ignore[misc]


class TestFactTable:
    @pytest.fixture
    def table(self, make_evidence: MakeEvidence) -> FactTable:
        return FactTable(
            {
                "scene_limit_s": Fact("the limit", (make_evidence(note="two"), make_evidence())),
                "clip_window": Fact("the window", (make_evidence(note="one"),)),
            }
        )

    def test_a_row_is_found_by_its_id(self, table: FactTable) -> None:
        assert table.get("scene_limit_s").what == "the limit"

    def test_an_unknown_id_is_refused_with_the_ids_there_are(self, table: FactTable) -> None:
        with pytest.raises(
            ValueError, match=r"no row 'nowhere'; the ids are \['scene_limit_s', 'clip_window'\]"
        ):
            table.get("nowhere")

    def test_the_rows_come_in_file_order_with_their_evidence(self, table: FactTable) -> None:
        assert [(row_id, len(entries)) for row_id, entries in table.rows()] == [
            ("scene_limit_s", 2),
            ("clip_window", 1),
        ]

    def test_the_table_cannot_be_changed_through_its_source(
        self, make_evidence: MakeEvidence
    ) -> None:
        source = {"a": Fact("a", (make_evidence(),))}
        table = FactTable(source)

        source["b"] = Fact("b", (make_evidence(),))

        assert [row_id for row_id, _ in table.rows()] == ["a"]

    def test_the_facts_cannot_be_changed(self, table: FactTable) -> None:
        with pytest.raises(TypeError):
            table.facts["x"] = table.get("clip_window")  # type: ignore[index]
