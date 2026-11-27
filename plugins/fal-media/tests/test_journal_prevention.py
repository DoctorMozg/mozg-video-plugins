"""Prevention due: a tag that came back often enough on one model prints its registry sentence."""

from __future__ import annotations

from collections.abc import Sequence

from fal_journal_docs import JournalRig
from fal_ledger_docs import OTHER_SHA
from fal_plan_docs import shipped_models
from falkit.failure_registry import shipped_registry
from falkit.journal_calls import join
from falkit.journal_prevention import (
    HEADING,
    DuePrevention,
    due_preventions,
    prevention_document,
    prevention_lines,
    profiles,
)
from falkit.journal_store import Journal

SEEDANCE_TEXT = "bytedance/seedance-2.5/text-to-video"
SEEDANCE_IMAGE = "bytedance/seedance-2.5/image-to-video"
H3_MAX = "minimax/h3-max/text-to-video"
UNPRICED = "fal-ai/some/new-model"


def judged(
    rig: JournalRig, call: str, endpoint: str, tags: Sequence[str], by: str = "agent"
) -> None:
    rig.sent(call, endpoint=endpoint)
    rig.verdict(call, "redo", by=by, tags=tags, endpoint=endpoint)


def due(
    journal: Journal, by: str | None = None, among: set[str] | None = None
) -> tuple[DuePrevention, ...]:
    calls = join(journal.read().rows)
    return due_preventions(calls, shipped_registry(), profiles(shipped_models()), by, among)


def prevention_of(tag: str) -> str:
    return shipped_registry().records[tag].prevention


class TestProfiles:
    def test_every_endpoint_of_a_model_belongs_to_it(self) -> None:
        owners = profiles(shipped_models())

        assert owners[SEEDANCE_TEXT] == owners[SEEDANCE_IMAGE] == "seedance-2.5"
        assert owners[H3_MAX] == "h3-max"

    def test_every_priced_endpoint_has_a_profile(self) -> None:
        assert sorted(profiles(shipped_models())) == list(shipped_models().endpoints())


class TestDue:
    def test_a_tag_that_reaches_its_count_on_one_model_is_due(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call, endpoint in (("a", SEEDANCE_TEXT), ("b", SEEDANCE_IMAGE), ("c", SEEDANCE_TEXT)):
            judged(journal_rig, call, endpoint, ["pull_out"])

        assert due(journal) == (
            DuePrevention("pull_out", "seedance-2.5", 3, 3, prevention_of("pull_out")),
        )

    def test_one_hit_short_of_the_count_is_not_due(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        judged(journal_rig, "a", SEEDANCE_TEXT, ["pull_out"])
        judged(journal_rig, "b", SEEDANCE_TEXT, ["pull_out"])

        assert due(journal) == ()

    def test_hits_on_two_models_are_counted_apart(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        judged(journal_rig, "a", SEEDANCE_TEXT, ["pull_out"])
        judged(journal_rig, "b", SEEDANCE_TEXT, ["pull_out"])
        judged(journal_rig, "c", H3_MAX, ["pull_out"])

        assert due(journal) == ()

    def test_each_tag_has_the_count_of_its_own_record(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        judged(journal_rig, "a", H3_MAX, ["extra_person", "pull_out"])
        judged(journal_rig, "b", H3_MAX, ["extra_person", "pull_out"])

        assert [(each.tag, each.hits, each.after) for each in due(journal)] == [
            ("extra_person", 2, 2)
        ]

    def test_a_call_counts_once_for_a_tag_however_often_it_was_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        judged(journal_rig, "a", H3_MAX, ["extra_person"])
        journal_rig.verdict("a", "redo", by="user", tags=["extra_person"], endpoint=H3_MAX)
        journal_rig.verdict("a", "redo", tags=["extra_person"], sha=OTHER_SHA, endpoint=H3_MAX)

        assert due(journal) == ()

    def test_an_endpoint_outside_the_price_data_is_its_own_profile(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            judged(journal_rig, call, UNPRICED, ["cut"])

        assert [(each.profile, each.tag) for each in due(journal)] == [(UNPRICED, "cut")]

    def test_a_refused_call_counts_for_the_filter(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b"):
            journal_rig.sent(call, endpoint=SEEDANCE_TEXT)
            journal_rig.outcome(call, "filtered", endpoint=SEEDANCE_TEXT, error={"kind": "policy"})

        assert [(each.tag, each.hits) for each in due(journal)] == [("filter", 2)]

    def test_by_counts_the_tags_of_that_judge_alone(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            judged(journal_rig, call, SEEDANCE_TEXT, ["pull_out"], by="judge")

        assert due(journal, by="user") == ()
        assert [each.tag for each in due(journal, by="judge")] == ["pull_out"]

    def test_among_keeps_only_the_profiles_named(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            judged(journal_rig, call, SEEDANCE_TEXT, ["cut"])
            judged(journal_rig, f"h{call}", H3_MAX, ["cut"])

        assert [each.profile for each in due(journal)] == ["h3-max", "seedance-2.5"]
        assert [each.profile for each in due(journal, among={"h3-max"})] == ["h3-max"]
        assert due(journal, among=set()) == ()

    def test_the_tags_come_in_the_order_of_the_registry(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            judged(journal_rig, call, H3_MAX, ["light", "pull_out", "anatomy"])

        assert [each.tag for each in due(journal)] == ["pull_out", "anatomy", "light"]

    def test_counting_writes_nothing_to_the_journal(
        self, journal: Journal, journal_rig: JournalRig
    ) -> None:
        for call in ("a", "b", "c"):
            judged(journal_rig, call, H3_MAX, ["cut"])
        before = journal.path.read_bytes()

        assert due(journal)
        assert journal.path.read_bytes() == before


class TestTheWords:
    def test_nothing_due_prints_nothing(self) -> None:
        assert prevention_lines(()) == []

    def test_each_due_sentence_names_the_model_the_tag_and_the_counts(self) -> None:
        found = DuePrevention("cut", "h3-max", 4, 3, "Say it is one shot.")

        assert prevention_lines([found]) == [
            HEADING,
            "  h3-max: cut came back 4 time(s), due from 3: Say it is one shot.",
        ]

    def test_the_heading_says_it_is_advice_and_not_measured(self) -> None:
        assert "advice only" in HEADING
        assert "UNTESTED" in HEADING

    def test_the_document_has_a_row_per_sentence(self) -> None:
        found = DuePrevention("cut", "h3", 5, 3, "One shot.")

        assert prevention_document([found]) == [
            {"tag": "cut", "profile": "h3", "hits": 5, "due_from": 3, "sentence": "One shot."}
        ]
        assert prevention_document([]) == []
