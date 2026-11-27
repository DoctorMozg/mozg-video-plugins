"""The shipped data/gates.json: what every release of the table of gates has to keep true."""

from __future__ import annotations

from pathlib import Path

import pytest
from data_hygiene import PLUGIN_DESIGN, EvidenceHygiene, FileHygiene, Rows
from dramakit.gates import GatePlan
from dramakit.gates_loader import DEFAULT_PATH
from gates_docs import shipped_gates as shipped_gates  # the fixture


class TestTable:
    def test_the_rows_are_those_of_the_design_with_two_to_five_gates_asked(
        self, shipped_gates: GatePlan
    ) -> None:
        # The design asks 2 times at 30 s, 3 at 60 s, 4 at 2 min and 5 at 5 min.
        assert [(row.up_to_s, len(row.questions)) for row in shipped_gates.rows] == [
            (30, 2),
            (60, 3),
            (120, 4),
            (300, 5),
        ]

    def test_only_the_longest_row_asks_a_gate_for_each_act(self, shipped_gates: GatePlan) -> None:
        by_act = {
            row.up_to_s: [q.label for q in row.questions if q.per_act] for row in shipped_gates.rows
        }

        assert by_act == {30: [], 60: [], 120: [], 300: ["G3 per act", "G4 per act"]}

    def test_a_gate_is_merged_only_with_the_gates_next_to_it(self, shipped_gates: GatePlan) -> None:
        merged = [
            question.label
            for row in shipped_gates.rows
            for question in row.questions
            if len(question.gates) > 1
        ]

        assert sorted(set(merged)) == ["G1+G2", "G3+G4+G5", "G4+G5"]


class TestEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped_gates: GatePlan) -> Rows:
        return list(shipped_gates.evidence_rows())

    @pytest.fixture
    def statements(self) -> list[str]:
        return []

    def test_every_entry_cites_the_plugin_design(self, rows: Rows) -> None:
        entries = [entry for _, found in rows for entry in found]

        assert entries
        assert [e.source for e in entries if e.source != PLUGIN_DESIGN] == []


class TestFile(FileHygiene):
    @pytest.fixture
    def data_file(self) -> Path:
        return DEFAULT_PATH
