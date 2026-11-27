"""CHR-030: a text that names an object only to say it is absent or out of frame."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from issue_docs import one, paths
from keep_out_docs import FRAME_ON_S02, GIFT_BOX, KEPT_OUT
from vocab_docs import MakeSubject, found

NAMED_ABSENCE = "vocab.named_absence"


class TestAnObjectNamedToBeAbsent:
    def test_the_gift_box_wording_is_a_warning_at_each_text_that_says_it(
        self, make_subject: MakeSubject
    ) -> None:
        issues = found(NAMED_ABSENCE, make_subject({**GIFT_BOX, **FRAME_ON_S02}))

        assert paths(issues) == [
            "locations[0].lighting",
            "assets[0].brief",
            "assets[2].brief",
        ]
        assert all(issue.fix_kind is FixKind.CREATIVE for issue in issues)

    def test_the_finding_names_the_object_and_suggests_what_is_there_in_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            found(
                NAMED_ABSENCE,
                make_subject({"locations[0].lighting": "low sun, its lamp out of frame"}),
            )
        )

        assert "'lamp'" in issue.message
        assert "what is there" in (issue.suggested_fix or "")
        assert "keep_out" in (issue.suggested_fix or "")

    @pytest.mark.parametrize(
        "text",
        [
            "a harbour, no crane visible",
            "a harbour; the crane is out of frame",
            "a harbour without a crane in the shot",
            "a harbour, its crane off-screen",
            "a harbour where the crane is never seen",
        ],
    )
    def test_each_way_of_saying_an_object_is_absent_is_found(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        issue = one(found(NAMED_ABSENCE, make_subject({"locations[0].spec": text})))

        assert "'crane'" in issue.message

    @pytest.mark.parametrize(
        "text",
        [
            "a harbour with a crane on the quay",
            "a harbour, low sun, a lamp on the pier",
            "nobody is out of breath",
        ],
    )
    def test_an_object_that_is_there_is_not_flagged(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        assert found(NAMED_ABSENCE, make_subject({"locations[0].spec": text})) == []

    def test_the_clean_examples_raise_nothing(self, make_subject: MakeSubject) -> None:
        assert found(NAMED_ABSENCE, make_subject()) == []
        assert found(NAMED_ABSENCE, make_subject(base="kitchen")) == []

    def test_a_thing_the_package_already_keeps_out_is_left_to_the_exporter(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(NAMED_ABSENCE, make_subject({**KEPT_OUT, **FRAME_ON_S02})) == []

    def test_a_shot_that_says_it_is_read_too(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].action": "A fisherman coils a rope; the gull is out of frame."}

        assert paths(found(NAMED_ABSENCE, make_subject(edits))) == ["shots[1].action"]
