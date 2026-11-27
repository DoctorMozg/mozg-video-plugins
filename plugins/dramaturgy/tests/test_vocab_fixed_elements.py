"""CHR-029: a door, a window or a stair of a place spec is set in a named wall."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from issue_docs import one, paths, skipped
from vocab_docs import MakeSubject, found

FIXED = "vocab.fixed_elements"
NO_ELEMENT = "no place spec names a door, a window or a stair"
SUITE = "A tall cream double door and windows, a bed against the back wall."


class TestAnElementInNoWall:
    def test_a_door_in_no_named_wall_is_a_warning(self, make_subject: MakeSubject) -> None:
        issue = one(found(FIXED, make_subject({"locations[0].spec": SUITE})))

        assert issue.path == "locations[0].spec"
        assert issue.fix_kind is FixKind.CREATIVE
        assert "'door'" in issue.message
        assert "'windows'" in issue.message
        assert "left wall" in (issue.suggested_fix or "")

    def test_the_wall_is_named_for_a_wall_behind_a_thing_too(
        self, make_subject: MakeSubject
    ) -> None:
        spec = "A door in the wall behind the bed, windows in the far wall."

        assert found(FIXED, make_subject({"locations[0].spec": spec})) == []

    def test_one_element_in_a_wall_and_one_not_is_one_finding_for_the_one_not(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            found(FIXED, make_subject({"locations[0].spec": "A door in the left wall, a window."}))
        )

        assert "'window'" in issue.message
        assert "'door'" not in issue.message

    def test_the_close_spec_is_not_read(self, make_subject: MakeSubject) -> None:
        edits = {
            "locations[0].spec": "A door in the left wall.",
            "locations[0].close_spec": "the brass handle of a door",
        }

        assert found(FIXED, make_subject(edits)) == []

    @pytest.mark.parametrize("spec", ["A stone quay and a pier.", None])
    def test_a_place_with_none_of_them_cannot_be_checked(
        self, make_subject: MakeSubject, spec: str | None
    ) -> None:
        subject = make_subject({"locations[0].spec": spec})

        assert skipped(lambda: found(FIXED, subject)) == NO_ELEMENT

    def test_every_place_is_read(self, make_subject: MakeSubject) -> None:
        edits = {
            "locations[0].spec": "A door in the left wall.",
            "locations": lambda old: [*old, {"id": "hall", "name": "Hall", "spec": SUITE}],
        }

        assert paths(found(FIXED, make_subject(edits))) == ["locations[1].spec"]
