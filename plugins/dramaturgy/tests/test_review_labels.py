"""The labels of a judge's answer: held to their kind, their unit and their quote, then counted."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from document_edits import Json
from dramakit.package_artifact import Artifact
from dramakit.review_data import ReviewData
from dramakit.review_labels import LabelReport, count_labels
from fixtures_review import shipped_review as shipped_review  # the fixture

CountLabels = Callable[..., LabelReport]

FACT = {
    "id": "f1",
    "beat_id": "b2",
    "subject": "the fisherman",
    "kind": "exited",
    "value": "the fisherman has left the harbour",
}

DRIVER = {
    "kind": "beat",
    "value": "driver",
    "path": "script.beats[0]",
    "quote": 'script.beats[0].state_change is "an empty misty harbour becomes a working morning"',
}
STATIC = {
    "kind": "beat",
    "value": "static",
    "path": "script.beats[b2]",
    "quote": 'the anchor is "He steps into a small blue boat"',
}
IN_CHARACTER = {
    "kind": "line",
    "value": "in",
    "path": "harbour-morning.fountain:6",
    "quote": 'the narrator says "The harbour wakes before the town does."',
}
KEPT = {
    "kind": "fact",
    "value": "kept",
    "path": "script.facts[0]",
    "quote": 'script.facts[0].value is "the fisherman has left the harbour"',
}
DROPPED = {
    "kind": "conflict",
    "value": "dropped",
    "path": "harbour-morning.fountain:12",
    "quote": '"pushes off from the pier"; nothing stands against him',
}

NOTHING = (
    "labels: beat driver 0, static 0, redundant 0; line in 0, out 0; fact kept 0, broken 0; "
    "conflict escalation 0, twist 0, pause 0, resolution 0, dropped 0"
)


@pytest.fixture
def artifact(make_artifact: MakeArtifact) -> Artifact:
    """The harbour example with one fact, its script named by a path so a line has two names."""
    return make_artifact({"script.facts": [FACT], "script.file": "drafts/harbour-morning.fountain"})


@pytest.fixture
def labels_of(artifact: Artifact, shipped_review: ReviewData) -> CountLabels:
    def count(*labels: object) -> LabelReport:
        return count_labels(list(labels), shipped_review.labels, artifact)

    return count


def lone_line(report: LabelReport) -> str:
    """The one line that says why the only label given was left out."""
    left_out, counted = report.lines()
    assert counted == NOTHING
    return left_out


class TestCounting:
    def test_each_kind_is_counted_by_value_in_the_order_of_the_data(
        self, labels_of: CountLabels
    ) -> None:
        report = labels_of(DRIVER, STATIC, IN_CHARACTER, KEPT, DROPPED)

        assert report.lines() == [
            "labels: beat driver 1, static 1, redundant 0; line in 1, out 0; fact kept 1, "
            "broken 0; conflict escalation 0, twist 0, pause 0, resolution 0, dropped 1"
        ]

    def test_no_label_counts_every_value_at_zero(self, labels_of: CountLabels) -> None:
        assert labels_of().lines() == [NOTHING]

    def test_labels_that_are_no_list_count_nothing_and_say_so(
        self, artifact: Artifact, shipped_review: ReviewData
    ) -> None:
        report = count_labels({"beat": "driver"}, shipped_review.labels, artifact)

        assert report.lines() == ["label left out: labels must be a list", NOTHING]

    def test_a_label_left_out_does_not_hide_the_others(self, labels_of: CountLabels) -> None:
        report = labels_of({**DRIVER, "value": "hero"}, STATIC)

        assert report.counts["beat"] == {"driver": 0, "static": 1, "redundant": 0}


class TestAUnitTakesOneLabelOfAKind:
    @pytest.mark.parametrize(
        ("second", "unit"),
        [
            pytest.param({**STATIC, "path": "script.beats[1]"}, "script.beats[b2]", id="position"),
            pytest.param(
                {**IN_CHARACTER, "path": "drafts/harbour-morning.fountain:6", "value": "out"},
                "line 6",
                id="a line by another name",
            ),
            pytest.param({**DROPPED, "value": "twist"}, "the piece", id="the piece"),
        ],
    )
    def test_the_second_label_of_a_unit_is_left_out(
        self, labels_of: CountLabels, second: Json, unit: str
    ) -> None:
        first = {"line": IN_CHARACTER, "conflict": DROPPED}.get(str(second["kind"]), STATIC)

        report = labels_of(first, second)

        assert report.left_out == (
            f"label left out {second['kind']} {second['path']}: "
            f"a second {second['kind']} label of {unit}",
        )

    def test_labels_of_two_kinds_may_share_a_place(self, labels_of: CountLabels) -> None:
        report = labels_of(STATIC, {**DROPPED, "path": "script.beats[1]", "quote": STATIC["quote"]})

        assert report.left_out == ()


class TestALabelThatDoesNotHold:
    @pytest.mark.parametrize(
        ("label", "reason"),
        [
            pytest.param(
                {**DRIVER, "kind": "scene"},
                "'scene' is no label kind; the kinds are beat, line, fact, conflict",
                id="unknown kind",
            ),
            pytest.param(
                {**DRIVER, "value": "hero"},
                "'hero' is no value of beat; the values are driver, static, redundant",
                id="unknown value",
            ),
            pytest.param(
                {**DRIVER, "path": "script.facts[0]"},
                "path 'script.facts[0]' is no item of script.beats",
                id="a fact for a beat",
            ),
            pytest.param(
                {**DRIVER, "path": "script.beats"},
                "path 'script.beats' is no item of script.beats",
                id="the whole list",
            ),
            pytest.param(
                {**KEPT, "path": "shots[0]"},
                "path 'shots[0]' is no item of script.facts",
                id="a shot for a fact",
            ),
            pytest.param(
                {**IN_CHARACTER, "path": "script.beats[0]"},
                "path 'script.beats[0]' is no line of the script file, written FILE:LINE",
                id="a beat for a line",
            ),
            pytest.param(
                {**DRIVER, "quote": 'script.beats[0] is "a harbour on fire"'},
                "quoted text is not in the artifact: 'a harbour on fire'",
                id="quote not found",
            ),
            pytest.param(
                {**DRIVER, "path": "script.beats[1]"},
                "no quoted text lies under script.beats[1]",
                id="quote elsewhere",
            ),
            pytest.param(
                {**DRIVER, "quote": "the opening drives the story"},
                "the quote holds no double-quoted excerpt of the artifact",
                id="no excerpt",
            ),
            pytest.param(
                {**DRIVER, "path": "script.beats[7]"},
                "path 'script.beats[7]' names no place of the artifact",
                id="no such beat",
            ),
            pytest.param(
                {**IN_CHARACTER, "path": "harbour-morning.fountain:99"},
                "path 'harbour-morning.fountain:99' names no place of the artifact",
                id="no such line",
            ),
        ],
    )
    def test_it_is_left_out_with_the_reason(
        self, labels_of: CountLabels, label: Json, reason: str
    ) -> None:
        line = lone_line(labels_of(label))

        assert line == f"label left out {label['kind']} {label['path']}: {reason}"

    @pytest.mark.parametrize(
        "label",
        [
            pytest.param({k: v for k, v in DRIVER.items() if k != "quote"}, id="no quote"),
            pytest.param({**DRIVER, "value": ""}, id="blank value"),
            pytest.param({**DRIVER, "path": 3}, id="a number for a path"),
        ],
    )
    def test_one_without_its_four_texts_is_left_out(
        self, labels_of: CountLabels, label: Json
    ) -> None:
        line = lone_line(labels_of(label))

        assert line.endswith(": needs kind, value, path, quote as non-empty text")

    def test_one_that_is_no_object_is_named_so(self, labels_of: CountLabels) -> None:
        line = lone_line(labels_of("beat driver"))

        assert line == (
            "label left out (not a JSON object): needs kind, value, path, quote as non-empty text"
        )
