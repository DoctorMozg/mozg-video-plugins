"""What rules rest on: the rows they name must exist, and a rule never copies a row's evidence."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from datetime import date

import pytest
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.families import Families
from dramakit.names import NameSet
from dramakit.profiles import Profiles
from dramakit.rates import RatePack
from dramakit.references import DataIndex, DataRows, Row, reference_problems
from dramakit.rules import Rule, RuleRegistry

MakeEvidence = Callable[..., Evidence]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakePack = Callable[..., RatePack]
MakeRate = Callable[..., object]


class Rows:
    """A data file with fixed rows, to stand for the family table or the profiles."""

    def __init__(self, *rows: Row) -> None:
        self._rows = rows

    def rows(self) -> Iterator[Row]:
        return iter(self._rows)


@pytest.fixture
def pace(make_evidence: MakeEvidence) -> Evidence:
    return make_evidence(source="a benchmark", population="14 lines", verified_on=None)


@pytest.fixture
def index(make_pack: MakePack, make_rate: MakeRate, pace: Evidence) -> DataIndex:
    pack = make_pack(rates=(make_rate(id="tempo.eleven_v3", evidence=(pace,)),))
    return DataIndex.of({"rate": pack})


class TestIndex:
    def test_each_row_is_found_under_its_kind_and_name(
        self, index: DataIndex, pace: Evidence
    ) -> None:
        assert index.evidence == {"rate:tempo.eleven_v3": (pace,)}

    def test_several_files_make_one_index(
        self, make_pack: MakePack, make_rate: MakeRate, pace: Evidence, make_evidence: MakeEvidence
    ) -> None:
        window = make_evidence(source="a vendor page")
        sources: dict[str, DataRows] = {
            "rate": make_pack(rates=(make_rate(id="tempo.eleven_v3", evidence=(pace,)),)),
            "profile": Rows(("seedance-2.5/window", (window,))),
        }

        assert DataIndex.of(sources).evidence == {
            "rate:tempo.eleven_v3": (pace,),
            "profile:seedance-2.5/window": (window,),
        }

    @pytest.mark.parametrize("kind", ["model", "rates", "", "Rate"])
    def test_a_kind_a_rule_cannot_name_is_refused(self, kind: str) -> None:
        with pytest.raises(ValueError, match="is not a kind of data a rule can rest on"):
            DataIndex.of({kind: Rows()})

    def test_the_owners_map_every_entry_to_the_row_that_holds_it(
        self, index: DataIndex, pace: Evidence
    ) -> None:
        assert index.owners() == {pace: "rate:tempo.eleven_v3"}

    def test_an_entry_held_by_two_rows_belongs_to_the_first(self, pace: Evidence) -> None:
        index = DataIndex.of(
            {"profile": Rows(("seedance-2.5/a", (pace,)), ("seedance-2.5/b", (pace,)))}
        )

        assert index.owners() == {pace: "profile:seedance-2.5/a"}


class TestReferenceProblems:
    def test_a_rule_that_names_a_row_and_keeps_its_own_evidence_is_fine(
        self,
        index: DataIndex,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        make_evidence: MakeEvidence,
    ) -> None:
        rule = make_rule(
            evidence=(make_evidence(source="the design"),), rests_on=("rate:tempo.eleven_v3",)
        )

        assert reference_problems(make_registry(rules=(rule,)), index) == []

    def test_a_rule_with_nothing_to_rest_on_is_fine(
        self, index: DataIndex, make_registry: MakeRegistry
    ) -> None:
        assert reference_problems(make_registry(), index) == []

    def test_a_row_that_does_not_exist_is_named(
        self, index: DataIndex, make_rule: MakeRule, make_registry: MakeRegistry
    ) -> None:
        rule = make_rule(evidence=(), rests_on=("rate:tempo.eleven_v4",))

        assert reference_problems(make_registry(rules=(rule,)), index) == [
            "TIM-001 rests on 'rate:tempo.eleven_v4', which no data file holds"
        ]

    def test_a_kind_without_a_data_file_in_the_index_is_a_missing_row(
        self, index: DataIndex, make_rule: MakeRule, make_registry: MakeRegistry
    ) -> None:
        rule = make_rule(evidence=(), rests_on=("family:hook_deadline",))

        assert reference_problems(make_registry(rules=(rule,)), index) == [
            "TIM-001 rests on 'family:hook_deadline', which no data file holds"
        ]

    def test_a_copy_of_the_evidence_of_a_row_is_named_with_the_entry(
        self,
        index: DataIndex,
        pace: Evidence,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        make_evidence: MakeEvidence,
    ) -> None:
        own = make_evidence(source="the design")
        rule = make_rule(evidence=(own, pace), rests_on=("rate:tempo.eleven_v3",))

        assert reference_problems(make_registry(rules=(rule,)), index) == [
            "TIM-001 repeats the evidence of rate:tempo.eleven_v3 in its entry 2; "
            "name rate:tempo.eleven_v3 in rests_on and drop the copy"
        ]

    def test_a_copy_is_found_even_when_the_rule_does_not_name_the_row(
        self, index: DataIndex, pace: Evidence, make_rule: MakeRule, make_registry: MakeRegistry
    ) -> None:
        rule = make_rule(evidence=(pace,))

        assert len(reference_problems(make_registry(rules=(rule,)), index)) == 1

    @pytest.mark.parametrize(
        "changes",
        [
            {"note": "a different note"},
            {"population": "15 lines"},
            {"source": "another benchmark"},
            {"n": 14, "kind": EvidenceKind.MEASURED},
            {"verified_on": date(2026, 10, 19)},
        ],
    )
    def test_an_entry_that_differs_in_any_field_is_another_fact(
        self,
        index: DataIndex,
        pace: Evidence,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        make_evidence: MakeEvidence,
        changes: dict[str, object],
    ) -> None:
        fields: dict[str, object] = {
            "source": pace.source,
            "population": pace.population,
            "verified_on": None,
        }
        similar = make_evidence(**{**fields, **changes})

        assert (
            reference_problems(make_registry(rules=(make_rule(evidence=(similar,)),)), index) == []
        )

    def test_every_problem_of_every_rule_is_listed_in_rule_order(
        self,
        index: DataIndex,
        pace: Evidence,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
    ) -> None:
        first = make_rule(id="SCR-001", check="fountain.parses", rests_on=("rate:a.b",))
        second = make_rule(id="TIM-001", evidence=(pace,))

        problems = reference_problems(make_registry(rules=(first, second)), index)

        assert [problem.split(" ")[0] for problem in problems] == ["SCR-001", "TIM-001"]


class TestLog:
    def test_problems_are_logged_once_with_their_number(
        self,
        index: DataIndex,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        rules = (
            make_rule(id="SCR-001", check="fountain.parses", evidence=(), rests_on=("rate:a.b",)),
            make_rule(id="TIM-001", evidence=(), rests_on=("rate:c.d",)),
        )

        with caplog.at_level(logging.INFO, logger="dramakit.references"):
            reference_problems(make_registry(rules=rules), index)

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, "2 problem(s) in what the rules rest on")
        ]

    def test_a_clean_run_logs_nothing(
        self, index: DataIndex, make_registry: MakeRegistry, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.references"):
            reference_problems(make_registry(), index)

        assert caplog.records == []


class TestShippedData:
    def test_every_rule_names_rows_that_exist_and_none_copies_their_evidence(
        self,
        shipped_registry: RuleRegistry,
        shipped_pack: RatePack,
        shipped_families: Families,
        shipped_profiles: Profiles,
        shipped_names: NameSet,
    ) -> None:
        index = DataIndex.of(
            {
                "rate": shipped_pack,
                "family": shipped_families,
                "profile": shipped_profiles,
                "names": shipped_names,
            }
        )

        assert reference_problems(shipped_registry, index) == []
