"""The health lines of the family table, the profiles and the name lists."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from typing import NamedTuple, NoReturn

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.errors import DataFileError
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.families import Families
from dramakit.health import run
from dramakit.names import NameSet
from dramakit.profiles import Profiles
from dramakit.rules import Rule, RuleRegistry
from dramakit.sources import Sources
from health_docs import FIX, block

Run = Callable[..., tuple[int, str, str]]
MakeSources = Callable[..., Sources]
MakeEvidence = Callable[..., Evidence]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
Source = Callable[..., object]


class Kind(NamedTuple):
    """One data file as health reports it: its word, its place and how its rows are named."""

    label: str
    restore: str
    prefix: str
    entries: int

    @property
    def where(self) -> str:
        return f"the sources of a row are in {self.restore}"


class SmallData(NamedTuple):
    families: Families
    profiles: Profiles
    names: NameSet


KINDS = [
    Kind("families", "data/families.json", "family:", 15),
    Kind("profiles", "data/profiles/", "profile:", 43),
    Kind("names", "data/names.json", "names:", 2),
]
EACH_KIND = pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.label)


def failing(error: Exception) -> Callable[..., NoReturn]:
    def load(*rates: object) -> NoReturn:
        raise error

    return load


def aged_table(table: FactTable, evidence: Evidence) -> FactTable:
    return FactTable(
        {row: replace(fact, evidence=(evidence,)) for row, fact in table.facts.items()}
    )


def aged(kind: Kind, small: SmallData, evidence: Evidence) -> dict[str, Source]:
    """The source of the data of `kind`, with all its evidence replaced by one entry."""
    if kind.label == "families":
        families = replace(small.families, facts=aged_table(small.families.facts, evidence))
        return {"families": lambda rates: families}
    if kind.label == "profiles":
        found = small.profiles
        profiles = Profiles(
            tuple(
                replace(item, facts=aged_table(item.facts, evidence)) for item in found.generators
            ),
            tuple(replace(item, facts=aged_table(item.facts, evidence)) for item in found.voices),
            tuple(replace(item, facts=aged_table(item.facts, evidence)) for item in found.images),
            tuple(replace(item, facts=aged_table(item.facts, evidence)) for item in found.musics),
        )
        return {"profiles": lambda rates: profiles}
    lists = tuple(replace(item, fact=Fact(item.what, (evidence,))) for item in small.names.lists)
    names = replace(small.names, lists=lists)
    return {"names": lambda: names}


@pytest.fixture
def small_data(
    small_families: Families, small_profiles: Profiles, small_names: NameSet
) -> SmallData:
    return SmallData(small_families, small_profiles, small_names)


class TestCounts:
    """Each file line counts the things of its own file, so the fixtures differ in every count."""

    def test_the_family_line_counts_families_templates_and_facts(
        self, run_dramakit: Run, make_sources: MakeSources, small_families: Families
    ) -> None:
        extra = replace(small_families.templates[0], id="extra")
        families = replace(small_families, templates=(*small_families.templates, extra))
        _, out, _ = run_dramakit("health", sources=make_sources(families=lambda rates: families))

        assert block(out, "families file") == [
            "[ok  ] families file: 2 families, 3 templates, 15 facts"
        ]

    def test_the_profile_line_counts_the_profiles_of_each_kind(
        self, run_dramakit: Run, make_sources: MakeSources, small_profiles: Profiles
    ) -> None:
        second = replace(small_profiles.generators[0], name="gen-b")
        profiles = Profiles(
            (*small_profiles.generators, second),
            small_profiles.voices,
            small_profiles.images,
            small_profiles.musics,
        )

        _, out, _ = run_dramakit("health", sources=make_sources(profiles=lambda rates: profiles))

        assert block(out, "profiles file") == [
            "[ok  ] profiles file: 2 generator profiles, 1 voice profile, "
            "1 image profile, 1 music profile, 0 sound profiles"
        ]

    def test_the_name_line_counts_lists_and_gives_the_language(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_name_set: Callable[..., NameSet],
        make_name_list: Callable[..., object],
    ) -> None:
        lists = tuple(make_name_list(id=f"list_{number}") for number in range(3))
        names = make_name_set(name="other_names", language="de", lists=lists)

        _, out, _ = run_dramakit("health", sources=make_sources(names=lambda: names))

        assert block(out, "names file") == ["[ok  ] names file: 3 name lists, language de"]


class TestLoading:
    @EACH_KIND
    def test_a_file_that_does_not_load_fails_its_own_checks_and_only_those(
        self, run_dramakit: Run, make_sources: MakeSources, kind: Kind
    ) -> None:
        sources = make_sources(**{kind.label: failing(DataFileError(f"the {kind.label} are bad"))})

        status, out, err = run_dramakit("health", sources=sources)

        assert (status, err) == (EXIT_FAILED, "")
        assert block(out, f"{kind.label} file") == [
            f"[FAIL] {kind.label} file: the {kind.label} are bad",
            f"{FIX}reinstall the plugin, or restore {kind.restore} from its release",
        ]
        assert f"{kind.label} evidence" not in out
        assert out.count("[FAIL]") == 1

    @pytest.mark.parametrize("label", ["rules", "rates", "families", "profiles", "names"])
    def test_a_file_that_does_not_load_is_logged_as_a_warning(
        self,
        make_sources: MakeSources,
        today: date,
        caplog: pytest.LogCaptureFixture,
        label: str,
    ) -> None:
        field = "registry" if label == "rules" else label
        sources = make_sources(**{field: failing(DataFileError("it is bad"))})

        with caplog.at_level(logging.WARNING, logger="dramakit.health"):
            run(sources, today, set())

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, f"the {label} file did not load: it is bad")
        ]

    @EACH_KIND
    def test_a_file_that_does_not_load_leaves_nothing_to_hold_the_references_against(
        self, run_dramakit: Run, make_sources: MakeSources, kind: Kind
    ) -> None:
        sources = make_sources(**{kind.label: failing(DataFileError("bad"))})

        _, out, _ = run_dramakit("health", sources=sources)

        assert "rule references" not in out

    @EACH_KIND
    def test_a_bug_in_a_loader_is_not_hidden(
        self, run_dramakit: Run, make_sources: MakeSources, kind: Kind
    ) -> None:
        sources = make_sources(**{kind.label: failing(RuntimeError("a bug"))})

        with pytest.raises(RuntimeError, match="a bug"):
            run_dramakit("health", sources=sources)

    def test_the_family_table_and_the_profiles_are_read_with_the_rates_in_hand(
        self, run_dramakit: Run, make_sources: MakeSources, small_pack: object
    ) -> None:
        handed: list[object] = []

        def families(rates: object) -> NoReturn:
            handed.append(rates)
            raise DataFileError("stop")

        run_dramakit("health", sources=make_sources(families=families))

        assert handed == [small_pack]


class TestAge:
    @EACH_KIND
    def test_stale_evidence_is_a_warning_that_names_the_rows_and_where_to_look(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        small_data: SmallData,
        today: date,
        kind: Kind,
    ) -> None:
        old = make_evidence(verified_on=today - timedelta(days=91))
        sources = make_sources(**aged(kind, small_data, old))

        status, out, _ = run_dramakit("health", sources=sources)

        entries = kind.entries
        warning, fix = block(out, f"{kind.label} evidence")
        assert status == EXIT_OK
        assert warning == (
            f"[warn] {kind.label} evidence: {entries} entries: 0 fresh, {entries} stale, "
            "0 UNTESTED, 0 future"
        )
        assert fix.startswith(
            f"{FIX}look the sources up again and update verified_on in {kind.prefix}"
        )
        assert fix.endswith(f"; {kind.where}")
        assert out.count("[warn]") == 1

    @EACH_KIND
    def test_the_last_fresh_day_is_still_fresh(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        small_data: SmallData,
        today: date,
        kind: Kind,
    ) -> None:
        old = make_evidence(verified_on=today - timedelta(days=90))

        _, out, _ = run_dramakit("health", sources=make_sources(**aged(kind, small_data, old)))

        assert block(out, f"{kind.label} evidence")[0].startswith("[ok  ] ")

    @EACH_KIND
    def test_evidence_dated_after_today_fails(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        small_data: SmallData,
        today: date,
        kind: Kind,
    ) -> None:
        later = make_evidence(verified_on=today + timedelta(days=1))

        status, out, _ = run_dramakit(
            "health", sources=make_sources(**aged(kind, small_data, later))
        )

        failure, fix = block(out, f"{kind.label} evidence")
        assert (status, failure) == (
            EXIT_FAILED,
            f"[FAIL] {kind.label} evidence: {kind.entries} entries: 0 fresh, 0 stale, "
            f"0 UNTESTED, {kind.entries} future",
        )
        assert fix.startswith(f"{FIX}a check dated after today is a typo or a wrong clock")

    @EACH_KIND
    def test_entries_never_checked_are_counted_and_do_not_warn(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        small_data: SmallData,
        kind: Kind,
    ) -> None:
        untested = make_evidence(verified_on=None)

        status, out, _ = run_dramakit(
            "health", "--strict", sources=make_sources(**aged(kind, small_data, untested))
        )

        assert status == EXIT_OK
        assert block(out, f"{kind.label} evidence") == [
            f"[ok  ] {kind.label} evidence: {kind.entries} entries: 0 fresh, 0 stale, "
            f"{kind.entries} UNTESTED, 0 future"
        ]

    def test_every_entry_of_a_row_is_counted(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        make_name_set: Callable[..., NameSet],
        make_name_list: Callable[..., object],
    ) -> None:
        entries = (make_evidence(source="first"), make_evidence(source="second"))
        names = make_name_set(
            lists=(make_name_list(fact=Fact("Names found in stories.", entries)),)
        )

        _, out, _ = run_dramakit("health", sources=make_sources(names=lambda: names))

        assert block(out, "names evidence") == [
            "[ok  ] names evidence: 2 entries: 2 fresh, 0 stale, 0 UNTESTED, 0 future"
        ]

    def test_a_long_list_of_stale_rows_is_cut_after_eight(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_evidence: MakeEvidence,
        small_data: SmallData,
        today: date,
    ) -> None:
        old = make_evidence(verified_on=today - timedelta(days=91))

        _, out, _ = run_dramakit("health", sources=make_sources(**aged(KINDS[0], small_data, old)))

        assert " and 7 more; " in block(out, "families evidence")[1]


class TestReferences:
    @pytest.fixture
    def first_rows(self, small_data: SmallData) -> list[str]:
        rows = (
            ("family", small_data.families),
            ("profile", small_data.profiles),
            ("names", small_data.names),
        )
        return [f"{kind}:{next(iter(data.rows()))[0]}" for kind, data in rows]

    def test_a_rule_can_rest_on_a_row_of_every_kind_of_data(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        first_rows: list[str],
    ) -> None:
        registry = make_registry(rules=(make_rule(evidence=(), rests_on=tuple(first_rows)),))

        status, out, _ = run_dramakit("health", sources=make_sources(registry=lambda: registry))

        assert status == EXIT_OK
        assert block(out, "rule references") == [
            "[ok  ] rule references: 3 references in the rules, all found; "
            "no evidence copied from a row"
        ]

    @pytest.mark.parametrize(
        "reference",
        [
            "family:nothing",
            "profile:gen-a/nothing",
            "profile:nothing/clip_window",
            "names:llm_defaults.en/nothing",
        ],
    )
    def test_a_row_that_no_data_file_holds_is_reported(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        reference: str,
    ) -> None:
        registry = make_registry(rules=(make_rule(evidence=(), rests_on=(reference,)),))

        status, out, _ = run_dramakit("health", sources=make_sources(registry=lambda: registry))

        assert status == EXIT_FAILED
        assert (
            f"[FAIL] rule references: 1 problem: TIM-001 rests on '{reference}', "
            "which no data file holds\n"
        ) in out

    def test_a_rule_that_copies_the_evidence_of_a_name_list_is_reported(
        self,
        run_dramakit: Run,
        make_sources: MakeSources,
        make_registry: MakeRegistry,
        make_rule: MakeRule,
        small_names: NameSet,
    ) -> None:
        copied = small_names.get("story_prompts").evidence
        registry = make_registry(rules=(make_rule(evidence=copied),))

        _, out, _ = run_dramakit("health", sources=make_sources(registry=lambda: registry))

        assert (
            "TIM-001 repeats the evidence of names:llm_defaults.en/story_prompts in its entry 1"
        ) in out
