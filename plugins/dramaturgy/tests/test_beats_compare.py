"""The beats of two packages set against each other: what is added, removed and changed."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence

import pytest
from document_edits import Json
from dramakit.beats_compare import OTHER_FIELDS, BeatsDiff, compare_packages
from dramakit.errors import PackageError
from fixtures_package import MakeDocument, MakePackage

FILES = ("old.json", "new.json")

Reshape = Callable[..., list[Json]]
Compare = Callable[..., BeatsDiff]


def told(diff: BeatsDiff) -> Json:
    """The comparison as the JSON of the command reads back."""
    told_back: Json = json.loads(json.dumps(diff.as_dict()))
    return told_back


EXTRA_BEAT: Json = {"id": "b3", "start_s": 16, "end_s": 20, "function": "coda"}

# One new value for each field of a beat besides its id and its edges.
OTHER_VALUES: Json = {
    "function": "development",
    "state_change": "a quiet harbour becomes a loud one",
    "carried_by": "dialogue",
    "anchor": "Fishing boats rock at their moorings",
    "act": 2,
    "location_id": "pier",
    "plants": ["b1"],
    "pays_off": ["b1"],
}


@pytest.fixture
def reshape(make_document: MakeDocument) -> Reshape:
    """The beats of the harbour example with fields changed by id (a None drops the beat), and
    beats added behind them.
    """

    def build(
        changes: Mapping[str, Json | None] | None = None, extra: Sequence[Json] = ()
    ) -> list[Json]:
        kept = []
        for beat in make_document()["script"]["beats"]:
            change = (changes or {}).get(beat["id"], {})
            if change is not None:
                kept.append({**beat, **change})
        return [*kept, *extra]

    return build


@pytest.fixture
def compare(make_package: MakePackage) -> Compare:
    """Sets the harbour package against itself with other beats or another runtime."""

    def run(beats: list[Json] | None = None, *, runtime_s: float | None = None) -> BeatsDiff:
        edits: dict[str, object] = {}
        if beats is not None:
            edits["script.beats"] = beats
        if runtime_s is not None:
            edits["brief.runtime_s"] = runtime_s
        return compare_packages(make_package(), make_package(edits), FILES)

    return run


class TestMatching:
    def test_the_same_beats_are_identical(self, compare: Compare) -> None:
        diff = compare()

        assert diff.identical
        assert (diff.added, diff.removed, diff.changed, diff.unchanged) == ((), (), (), 2)

    def test_a_beat_only_the_new_package_has_is_added(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape(extra=[EXTRA_BEAT]))

        assert [beat.id for beat in diff.added] == ["b3"]
        assert (diff.removed, diff.changed, diff.unchanged) == ((), (), 2)

    def test_a_beat_only_the_old_package_has_is_removed(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape({"b2": None}))

        assert [beat.id for beat in diff.removed] == ["b2"]
        assert (diff.added, diff.changed, diff.unchanged) == ((), (), 1)

    def test_beats_are_matched_by_id_and_not_by_place(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        assert compare(reshape()[::-1]).identical

    def test_a_beat_under_a_new_id_is_one_removed_and_one_added(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape({"b2": {"id": "b9"}}))

        assert ([beat.id for beat in diff.removed], [beat.id for beat in diff.added]) == (
            ["b2"],
            ["b9"],
        )
        assert diff.changed == ()

    @pytest.mark.parametrize(("side", "file"), [(0, "old.json"), (1, "new.json")])
    def test_one_id_on_two_beats_is_refused_with_the_file_it_is_in(
        self, make_package: MakePackage, reshape: Reshape, side: int, file: str
    ) -> None:
        twice = make_package({"script.beats": [*reshape(), *reshape()[:1]]})
        packages = [make_package(), make_package()]
        packages[side] = twice

        with pytest.raises(PackageError, match=f"{file}: the beat id 'b1' is on two beats"):
            compare_packages(packages[0], packages[1], FILES)

    def test_two_different_packages_can_be_compared(self, make_package: MakePackage) -> None:
        diff = compare_packages(make_package(), make_package(base="kitchen"), FILES)

        assert (diff.old.package_id, diff.new.package_id) == ("harbour-morning", "kitchen-recap")
        assert [change.id for change in diff.changed] == ["b1", "b2"]


class TestEdges:
    def test_a_start_that_moves_shortens_the_beat_by_as_much(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = compare(reshape({"b1": {"start_s": 2}})).changed

        assert (change.start.delta, change.end.delta, change.length.delta) == (2, 0, -2)
        assert change.moved

    def test_an_end_that_moves_lengthens_the_beat_by_as_much(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = compare(reshape({"b1": {"end_s": 5}})).changed

        assert (change.start.delta, change.end.delta, change.length.delta) == (0, -3, -3)

    def test_both_edges_moved_alike_keep_the_length(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = compare(reshape({"b2": {"start_s": 9, "end_s": 17}})).changed

        assert (change.start.delta, change.end.delta, change.length.delta) == (1, 1, 0)

    def test_deltas_carry_no_noise_of_floating_point(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = compare(reshape({"b1": {"start_s": 0.1, "end_s": 8.2}})).changed

        assert (change.start.delta, change.end.delta, change.length.delta) == (0.1, 0.2, 0.1)

    def test_whole_seconds_are_whole_numbers_in_the_document(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = told(compare(reshape({"b1": {"start_s": 2.0}})))["changed"]

        start = change["start_s"]
        assert start == {"before": 0, "after": 2, "delta": 2}
        assert all(type(number) is int for number in start.values())


class TestOtherFields:
    @pytest.mark.parametrize("name", OTHER_FIELDS)
    def test_a_change_of_any_other_field_is_a_change_of_the_beat(
        self, compare: Compare, reshape: Reshape, name: str
    ) -> None:
        [change] = compare(reshape({"b1": {name: OTHER_VALUES[name]}})).changed

        assert (change.id, list(change.fields), change.moved) == ("b1", [name], False)

    def test_every_other_field_of_a_beat_has_a_value_here_to_change_it_with(self) -> None:
        assert set(OTHER_VALUES) == set(OTHER_FIELDS)

    def test_a_field_taken_away_is_a_change_to_nothing(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = compare(reshape({"b1": {"location_id": None}})).changed

        assert change.fields == {"location_id": ("harbour", None)}

    def test_an_empty_list_is_the_same_as_none_written(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        assert compare(reshape({"b2": {"plants": [], "pays_off": []}})).identical

    def test_list_fields_are_told_as_lists_in_the_document(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        [change] = told(compare(reshape({"b2": {"pays_off": ["b1"]}})))["changed"]

        assert change["fields"] == {"pays_off": {"before": [], "after": ["b1"]}}


class TestText:
    def test_a_mixed_difference_is_told_beat_by_beat(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(
            reshape({"b1": {"start_s": 2, "function": "development"}, "b2": None}, [EXTRA_BEAT])
        )

        assert diff.text().splitlines() == [
            "2 beats in harbour-morning, 2 beats in harbour-morning; runtime 16 s",
            "1 added, 1 removed, 1 changed, 0 unchanged",
            "added b3: 16-20 s (4 s), function coda",
            "removed b2: 8-16 s (8 s), function ending",
            "changed b1: 0-8 s -> 2-8 s (start +2 s, end 0 s, length -2 s)",
            "    function: 'hook' -> 'development'",
        ]

    def test_identical_beats_are_told_in_a_line(self, compare: Compare) -> None:
        assert compare().text().splitlines()[1:] == [
            "no difference: all 2 beats match field by field"
        ]

    def test_a_runtime_that_changed_is_told_in_the_heading(self, compare: Compare) -> None:
        assert compare(runtime_s=20).text().splitlines()[0].endswith("runtime 16 s -> 20 s")

    def test_a_beat_that_changed_but_not_its_times_says_the_times_are_the_same(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape({"b1": {"carried_by": "sound"}}))

        assert diff.text().splitlines()[2:] == [
            "changed b1: 0-8 s, same times",
            "    carried_by: 'visual' -> 'sound'",
        ]

    def test_values_that_are_missing_or_listed_read_plainly(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape({"b1": {"location_id": None, "act": 2, "plants": ["b2", "b3"]}}))

        assert diff.text().splitlines()[3:] == [
            "    act: none -> 2",
            "    location_id: 'harbour' -> none",
            "    plants: none -> b2, b3",
        ]

    def test_a_long_text_is_cut_in_the_line_and_whole_in_the_document(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        long = "a quiet harbour becomes a loud one, and then it grows quiet again " * 3
        diff = compare(reshape({"b1": {"state_change": long}}))

        assert long not in diff.text()
        assert "...'" in diff.text()
        [change] = told(diff)["changed"]
        assert change["fields"]["state_change"]["after"] == long


class TestDocument:
    def test_the_comparison_is_told_as_one_document(
        self, compare: Compare, reshape: Reshape
    ) -> None:
        diff = compare(reshape({"b1": {"start_s": 2}, "b2": None}, [EXTRA_BEAT]))

        assert told(diff) == {
            "old": {
                "file": "old.json",
                "package_id": "harbour-morning",
                "runtime_s": 16,
                "beats": 2,
            },
            "new": {
                "file": "new.json",
                "package_id": "harbour-morning",
                "runtime_s": 16,
                "beats": 2,
            },
            "identical": False,
            "added": [{"id": "b3", "start_s": 16, "end_s": 20, "function": "coda", "length_s": 4}],
            "removed": [
                {
                    "id": "b2",
                    "start_s": 8,
                    "end_s": 16,
                    "function": "ending",
                    "state_change": "the fisherman leaves the harbour for open water",
                    "carried_by": "visual",
                    "anchor": "He steps into a small blue boat",
                    "location_id": "harbour",
                    "length_s": 8,
                }
            ],
            "changed": [
                {
                    "id": "b1",
                    "start_s": {"before": 0, "after": 2, "delta": 2},
                    "end_s": {"before": 8, "after": 8, "delta": 0},
                    "length_s": {"before": 8, "after": 6, "delta": -2},
                    "fields": {},
                }
            ],
            "unchanged": 0,
        }
