"""Which recorded findings the review page still shows as standing."""

from __future__ import annotations

from dramakit.page_findings import standing_findings
from fixtures_package import MakePackage
from fixtures_package import make_package as make_package  # the fixture

Entry = dict[str, object]

FINDING: Entry = {
    "rule": "TIM-012",
    "severity": "warning",
    "message": "The master is cut around an insert that shows the same horn.",
    "path": "shots[0].action",
}


class TestStandingFindings:
    def test_an_undecided_finding_stands(self, make_package: MakePackage) -> None:
        found = standing_findings([FINDING], make_package())

        assert [finding.rule for finding in found] == ["TIM-012"]

    def test_a_resolved_finding_is_settled(self, make_package: MakePackage) -> None:
        resolved = {**FINDING, "resolution": {"note": "Inserts moved.", "on": "2026-11-10"}}

        assert standing_findings([resolved], make_package()) == []
