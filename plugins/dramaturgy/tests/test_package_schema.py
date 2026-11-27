"""PKG-001: the package file is held to the production-package contract."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.package_schema import schema
from dramakit.subject import Subject, Unavailable
from package_docs import (
    Json,
    MakeDocument,
    MakeSourced,
    MakeSubject,
    one,
    paths,
    sourced_maker,
    with_document,
)

# Faults the typed loader reads without complaint, so a package with them is still checked.
FAULTS = [
    pytest.param(
        {"extra": 1}, "extra", "member is not one the contract defines", id="extra member"
    ),
    pytest.param(
        {"brief.runtime_s": 0}, "brief.runtime_s", "0 is not above 0", id="a runtime of nothing"
    ),
    pytest.param(
        {"shots[0].planned_s": 0},
        "shots[0].planned_s",
        "0 is not above 0",
        id="a shot of no length",
    ),
    pytest.param(
        {"shots[1].id": "bad id"}, "shots[1].id", "'bad id' does not match", id="an id with a space"
    ),
    pytest.param(
        {"script.sha256": "ABC"}, "script.sha256", "'ABC' does not match", id="a short upper hash"
    ),
    pytest.param(
        {"brief.language": "de"}, "brief.language", "'de' is not the one value", id="a language"
    ),
    pytest.param(
        {"shots": []}, "shots", "has 0 items, fewer than the 1 it needs", id="a plan with no shots"
    ),
    pytest.param(
        {"shots[2].props": ["boat", "boat"]},
        "shots[2].props[1]",
        "item repeats the one at shots[2].props[0]",
        id="a prop twice",
    ),
    pytest.param(
        {"shots[0].clip_id": "A001"},
        "shots[0]",
        "fits a schema it must not fit",
        id="a clip on a generated shot",
    ),
    pytest.param(
        {"audio_cues": [{"id": "a1", "kind": "sfx"}]},
        "audio_cues[0]",
        "fits none of the 2 alternatives",
        id="a cue with no shot and no range",
    ),
    pytest.param(
        {"brief.image_profile": "nano-banana-pro"},
        "brief.image_profile",
        "'nano-banana-pro' does not match",
        id="a picture profile without its revision",
    ),
    pytest.param(
        {"brief.music_profile": "bed@1@2"},
        "brief.music_profile",
        "'bed@1@2' does not match",
        id="a music profile with two revisions",
    ),
    pytest.param(
        {"assets[0].file": ""}, "assets[0].file", "is shorter than", id="an asset file with no name"
    ),
]


@pytest.fixture
def make_sourced(
    make_subject: MakeSubject, make_document: MakeDocument, examples_dir: Path
) -> MakeSourced:
    return sourced_maker(make_subject, make_document, examples_dir)


class TestAPackageThatFitsTheContract:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_fit_it(
        self, make_sourced: MakeSourced, base: str
    ) -> None:
        assert schema(make_sourced(base=base)) == []


class TestAViewThatSaysItsLight:
    def test_the_contract_takes_a_light_on_a_view(self, make_sourced: MakeSourced) -> None:
        view = {"side": "a", "size": "wide", "angle": "eye", "faces": "the apron"}
        lit = {"assets[0].place_view": {**view, "light": "flat daylight"}}

        assert schema(make_sourced(lit)) == []


class TestWhatBreaksTheContract:
    @pytest.mark.parametrize(("edits", "path", "text"), FAULTS)
    def test_a_fault_is_a_finding_at_its_place_with_the_reason(
        self, make_sourced: MakeSourced, edits: Json, path: str, text: str
    ) -> None:
        issue = one(schema(make_sourced(edits)))

        assert (issue.path, text in issue.message) == (path, True)

    def test_the_quote_names_the_field_the_keyword_and_where_the_contract_states_it(
        self, make_sourced: MakeSourced
    ) -> None:
        issue = one(schema(make_sourced({"brief.runtime_s": 0})))

        assert issue.quote == (
            "brief.runtime_s breaks exclusiveMinimum (#/$defs/brief/properties/runtime_s/"
            "exclusiveMinimum of the production-package contract)"
        )

    def test_a_footage_shot_without_its_clip_is_one_finding_for_each_member_it_lacks(
        self, make_sourced: MakeSourced
    ) -> None:
        issues = schema(make_sourced({"shots[0].origin": "footage"}))

        assert paths(issues) == ["shots[0].clip_id", "shots[0].in_s", "shots[0].out_s"]

    def test_every_break_is_reported_not_only_the_first(self, make_sourced: MakeSourced) -> None:
        edits = {"extra": 1, "brief.runtime_s": 0, "shots[1].id": "bad id"}

        assert set(paths(schema(make_sourced(edits)))) == {
            "extra",
            "brief.runtime_s",
            "shots[1].id",
        }

    def test_the_findings_follow_the_order_the_contract_states_its_members(
        self, make_sourced: MakeSourced
    ) -> None:
        issues = schema(make_sourced({"shots[1].id": "bad id", "brief.runtime_s": 0}))

        assert paths(issues) == ["brief.runtime_s", "shots[1].id"]

    def test_no_finding_offers_a_fix_as_the_contract_cannot_choose_between_them(
        self, make_sourced: MakeSourced
    ) -> None:
        issue = one(schema(make_sourced({"extra": 1})))

        assert (issue.fix_kind, issue.suggested_fix) == (None, None)


class TestWhatTheLoaderWouldRefuse:
    @pytest.mark.parametrize(
        ("document", "path"),
        [
            pytest.param({"shots": "none"}, "shots", id="a list that is text"),
            pytest.param({"brief": {"runtime_s": "long"}}, "brief.runtime_s", id="a text runtime"),
            pytest.param({"scenes": [1, 2]}, "scenes[0]", id="scenes that are numbers"),
        ],
    )
    def test_a_document_the_typed_loader_would_not_read_is_still_held_to_the_contract(
        self, make_sourced: MakeSourced, document: Json, path: str
    ) -> None:
        subject = with_document(make_sourced(), {**document})

        assert path in paths(schema(subject))

    @pytest.mark.parametrize("document", [[], "package", 7, None, True])
    def test_a_document_that_is_no_object_is_one_finding_for_the_whole(
        self, make_sourced: MakeSourced, document: object
    ) -> None:
        issue = one(schema(with_document(make_sourced(), document)))

        assert (issue.path, "is not of type" in issue.message) == ("$", True)


class TestWithoutTheSource:
    def test_a_run_that_did_not_read_the_file_cannot_hold_it_to_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="did not hand the checks the package file"):
            schema(make_subject())


def test_the_check_does_not_change_the_subject(make_sourced: MakeSourced) -> None:
    subject: Subject = make_sourced({"extra": 1})
    before = subject.source

    schema(subject)

    assert subject.source is before
