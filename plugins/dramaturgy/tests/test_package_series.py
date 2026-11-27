"""The series delta of a package cites only facts, beats, scenes and shots the package holds."""

from __future__ import annotations

import re
from copy import deepcopy

import pytest
from document_edits import Json
from dramakit.errors import PackageError
from fixtures_package import MakeDocument, MakePackage
from stage_docs import read_at

# Edits change this in place, so each package takes a copy. Every citation is of the harbour
# example's own ids: beats b1-b2, scenes sc1-sc2, shots s01-s04.
DELTA: Json = {
    "facts_established": [{"fact": "f1", "at": "b1"}],
    "facts_superseded": [{"fact": "ferry-runs-daily", "by": "f2", "at": "sc2"}],
    "loops_opened": [
        {
            "loop": "letter",
            "text": "What does it say?",
            "weight": "major",
            "window": {"first": 4, "last": 6},
            "at": "s02",
        }
    ],
    "loops_closed": [{"loop": "who-rang-the-bell", "at": "s04"}],
    "secrets_revealed": [{"secret": "line-closes", "to": ["fisherman"], "at": "s03"}],
    "states_started": [{"subject": "fisherman", "state": "soaked", "at": "s03"}],
    "exits": [{"subject": "harbour-master", "status": "exited", "fact": "f3", "at": "s04"}],
    "returns": [{"subject": "ferry-hand", "at": "s01"}],
}
GROUPS = tuple(DELTA)


def refusal(make_package: MakePackage, edits: Json) -> str:
    with pytest.raises(PackageError) as refused:
        make_package({"series_delta": deepcopy(DELTA), **edits})
    return str(refused.value)


class TestCitedIds:
    def test_a_delta_that_cites_what_the_package_holds_is_read(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"series_delta": deepcopy(DELTA)})

        # The fact it supersedes is the bible's; the canon checks hold that one.
        assert package.series_delta is not None
        assert package.series_delta.facts_superseded[0].fact == "ferry-runs-daily"

    def test_a_fact_unknown_to_the_script_is_refused_with_its_path(
        self, make_package: MakePackage
    ) -> None:
        message = refusal(make_package, {"series_delta.facts_established[0].fact": "f9"})

        assert message == (
            "the harbour package: series_delta cites what the package does not hold: "
            "series_delta.facts_established[0].fact names no fact of script.facts: 'f9'"
        )

    @pytest.mark.parametrize(
        "path",
        ["facts_superseded[0].by", "exits[0].fact", "returns[0].fact"],
    )
    def test_every_cited_fact_of_the_script_is_held(
        self, make_package: MakePackage, path: str
    ) -> None:
        message = refusal(make_package, {f"series_delta.{path}": "f9"})

        assert f"series_delta.{path} names no fact of script.facts: 'f9'" in message

    @pytest.mark.parametrize("group", GROUPS)
    def test_every_moment_is_a_beat_a_scene_or_a_shot(
        self, make_package: MakePackage, group: str
    ) -> None:
        message = refusal(make_package, {f"series_delta.{group}[0].at": "s99"})

        assert f"series_delta.{group}[0].at names no beat, scene or shot: 's99'" in message

    @pytest.mark.parametrize("moment", ["b2", "sc1", "s01"])
    def test_a_beat_a_scene_and_a_shot_are_each_a_moment(
        self, make_package: MakePackage, moment: str
    ) -> None:
        package = make_package(
            {"series_delta": deepcopy(DELTA), "series_delta.exits[0].at": moment}
        )

        assert package.series_delta is not None
        assert package.series_delta.exits[0].at == moment

    def test_many_breaks_name_the_first_three_and_count_the_rest(
        self, make_package: MakePackage
    ) -> None:
        edits = {f"series_delta.{group}[0].at": "s99" for group in GROUPS}

        message = refusal(make_package, edits)

        assert len(re.findall("names no beat", message)) == 3
        assert message.endswith("; and 5 more")


class TestStagedReads:
    def test_a_read_before_the_shots_leaves_the_delta_unchecked(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"series_delta": deepcopy(DELTA)})
        for later in ("scenes", "shots", "narration", "audio_cues", "overlays", "tail"):
            document.pop(later, None)

        package = read_at(document, "story")

        assert package.series_delta is not None
        assert package.series_delta.loops_closed[0].at == "s04"

    def test_a_read_at_the_package_stage_checks_it(self, make_document: MakeDocument) -> None:
        document = make_document(
            {"series_delta": deepcopy(DELTA), "series_delta.exits[0].at": "s99"}
        )

        with pytest.raises(PackageError, match=r"series_delta\.exits\[0\]\.at names no beat"):
            read_at(document, "package")
