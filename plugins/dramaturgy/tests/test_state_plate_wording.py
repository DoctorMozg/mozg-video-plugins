"""CHR-031: the brief of a state plate says the change as what is there now, never as an absence."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.findings import FixKind
from dramakit.vocab_state_plate import state_plate_brief
from issue_docs import one, skipped
from package_docs import MakeSubject
from test_state_plate import CHANGED, PLATE, with_state


def briefed(text: str) -> Json:
    return with_state({**PLATE, "brief": text})


class TestTheBriefOfAStatePlate:
    def test_the_change_worded_as_what_is_there_passes(self, make_subject: MakeSubject) -> None:
        assert state_plate_brief(make_subject(with_state())) == []

    @pytest.mark.parametrize("absence", ["without", "no longer", "missing", "minus"])
    def test_a_change_worded_as_an_absence_is_flagged_at_the_brief(
        self, make_subject: MakeSubject, absence: str
    ) -> None:
        text = f"The fisherman on the same plain ground, {absence} his coat: {CHANGED}."

        issue = one(state_plate_brief(make_subject(briefed(text))))

        assert issue.path == "assets[2].brief"
        assert absence in issue.message
        assert issue.fix_kind is FixKind.CREATIVE

    def test_a_brief_that_never_says_the_change_is_flagged(self, make_subject: MakeSubject) -> None:
        text = "The fisherman on the same plain ground, the sheet edited for one change only."

        issue = one(state_plate_brief(make_subject(briefed(text))))

        assert "change" in issue.message
        assert issue.path == "assets[2].brief"

    def test_a_state_with_no_plate_is_skipped(self, make_subject: MakeSubject) -> None:
        assert "plate" in skipped(lambda: state_plate_brief(make_subject()))
