"""TIM-023 and TIM-024: the cut-downs of an ad are cut from the master and long enough to place."""

from __future__ import annotations

import pytest
from dramakit.plan_versions import version_cut, version_length
from export_docs import Json
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example: four main-line shots of 4 s, s01 to s04, a master of 16 s.


def cut(runtime_s: float, *shots: Json) -> Json:
    return {
        "brief.versions": [{"id": "v6", "runtime_s": runtime_s}],
        "versions": [{"id": "v6", "shots": list(shots)}],
    }


class TestTheCut:
    def test_a_cut_of_the_asked_length_passes(self, make_subject: MakeSubject) -> None:
        edits = cut(6, {"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2})

        assert version_cut(make_subject(edits)) == []

    def test_a_version_asked_and_not_cut_and_one_cut_and_not_asked(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "brief.versions": [{"id": "v6", "runtime_s": 6}],
            "versions": [{"id": "v15", "shots": [{"shot_id": "s01"}]}],
        }

        assert paths(version_cut(make_subject(edits))) == ["brief.versions[0]", "versions[0].id"]

    @pytest.mark.parametrize(
        ("kept", "path"),
        [
            ({"shot_id": "s09"}, "versions[0].shots[1].shot_id"),
            ({"shot_id": "s01"}, "versions[0].shots[1].shot_id"),
            ({"shot_id": "s02", "in_s": 1, "out_s": 5}, "versions[0].shots[1]"),
        ],
        ids=["no such shot", "kept twice", "past the shot's end"],
    )
    def test_a_stretch_the_master_cannot_give(
        self, make_subject: MakeSubject, kept: Json, path: str
    ) -> None:
        issues = version_cut(make_subject(cut(8, {"shot_id": "s01"}, kept)))

        assert path in paths(issues)

    def test_a_cut_longer_than_asked_is_named_with_both_lengths(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(version_cut(make_subject(cut(6, {"shot_id": "s01"}, {"shot_id": "s04"}))))

        assert issue.message == "The version 'v6' lasts 8 s, and the brief asks for 6 s."

    def test_a_brief_without_versions_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: version_cut(make_subject())) == (
            "the brief asks for no version and the package cuts none"
        )


class TestTheLength:
    @pytest.mark.parametrize("runtime_s", [5, 6, 15])
    def test_from_the_bumper_floor_to_under_the_master_passes(
        self, make_subject: MakeSubject, runtime_s: float
    ) -> None:
        assert version_length(make_subject(cut(runtime_s, {"shot_id": "s01"}))) == []

    @pytest.mark.parametrize(
        ("runtime_s", "words"), [(4, "under the 5 s"), (16, "cuts nothing down")]
    )
    def test_too_short_or_as_long_as_the_master(
        self, make_subject: MakeSubject, runtime_s: float, words: str
    ) -> None:
        issue = one(version_length(make_subject(cut(runtime_s, {"shot_id": "s01"}))))

        assert issue.path == "brief.versions[0].runtime_s"
        assert words in issue.message

    def test_a_brief_without_versions_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: version_length(make_subject())) == "the brief asks for no version"
