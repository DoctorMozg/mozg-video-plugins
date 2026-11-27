"""The text view of evidence and bindings that the rules and rates commands share."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

import pytest
from dramakit.evidence import Binds, Evidence, EvidenceKind
from dramakit.view import INDENT, binds_text, evidence_json, evidence_lines

MakeEvidence = Callable[..., Evidence]


class TestBindsText:
    @pytest.mark.parametrize(
        ("binds", "text"),
        [
            (Binds(), ""),
            (Binds(model="seedance-2.5"), "model=seedance-2.5"),
            (Binds(voice="eleven_v3"), "voice=eleven_v3"),
            (Binds(language="en", voice="eleven_v3"), "language=en voice=eleven_v3"),
            (
                Binds(voice="eleven_v3", language="en", model="seedance-2.5"),
                "model=seedance-2.5 language=en voice=eleven_v3",
            ),
        ],
    )
    def test_each_binding_is_a_key_and_a_value_in_a_fixed_order(
        self, binds: Binds, text: str
    ) -> None:
        assert binds_text(binds) == text


class TestEvidenceLines:
    def test_nothing_gives_no_lines(self, today: date) -> None:
        assert evidence_lines((), today) == []

    def test_an_entry_shows_what_it_rests_on(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        entry = make_evidence(
            kind=EvidenceKind.MEASURED, n=14, note="pooled over all lines", verified_on=today
        )

        assert evidence_lines((entry,), today) == [
            "1. measured, checked 2026-10-19 (fresh)",
            f"{INDENT}source: contracts/production-package/schema.json",
            f"{INDENT}population: every package",
            f"{INDENT}n: 14",
            f"{INDENT}note: pooled over all lines",
        ]

    def test_an_entry_without_a_sample_size_or_a_note_leaves_those_lines_out(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        assert len(evidence_lines((make_evidence(),), today)) == 3

    def test_an_entry_never_checked_says_so(self, make_evidence: MakeEvidence, today: date) -> None:
        lines = evidence_lines((make_evidence(verified_on=None),), today)

        assert lines[0] == "1. definition, not checked (UNTESTED)"

    @pytest.mark.parametrize(
        ("days_later", "word"), [(0, "fresh"), (90, "fresh"), (91, "stale"), (-1, "future")]
    )
    def test_the_age_is_judged_on_the_day_given(
        self, make_evidence: MakeEvidence, today: date, days_later: int, word: str
    ) -> None:
        lines = evidence_lines((make_evidence(),), today + timedelta(days_later))

        assert lines[0].endswith(f"({word})")

    def test_entries_are_numbered_from_one_in_the_order_given(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        entries = (
            make_evidence(source="first"),
            make_evidence(source="second", kind=EvidenceKind.THEORY),
        )

        assert evidence_lines(entries, today) == [
            "1. definition, checked 2026-10-19 (fresh)",
            f"{INDENT}source: first",
            f"{INDENT}population: every package",
            "2. theory, checked 2026-10-19 (fresh)",
            f"{INDENT}source: second",
            f"{INDENT}population: every package",
        ]

    def test_text_from_a_file_is_folded_to_one_clean_line(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        entry = make_evidence(source="a\tb", population="one\r\ntwo", note="first\nsecond\x1b[31m")

        assert evidence_lines((entry,), today)[1:] == [
            f"{INDENT}source: a b",
            f"{INDENT}population: one two",
            f"{INDENT}note: first second?[31m",
        ]


class TestEvidenceJson:
    def test_nothing_gives_an_empty_list(self, today: date) -> None:
        assert evidence_json((), today) == []

    def test_every_entry_is_written_as_in_the_file_with_its_freshness(
        self, make_evidence: MakeEvidence, today: date
    ) -> None:
        entries = (make_evidence(note="why"), make_evidence(source="second", verified_on=None))

        assert evidence_json(entries, today) == [
            {**entries[0].as_dict(), "freshness": "fresh"},
            {**entries[1].as_dict(), "freshness": "UNTESTED"},
        ]

    @pytest.mark.parametrize(("days_later", "word"), [(0, "fresh"), (91, "stale"), (-1, "future")])
    def test_the_freshness_is_judged_on_the_day_given(
        self, make_evidence: MakeEvidence, today: date, days_later: int, word: str
    ) -> None:
        written = evidence_json((make_evidence(),), today + timedelta(days_later))

        assert written[0]["freshness"] == word
