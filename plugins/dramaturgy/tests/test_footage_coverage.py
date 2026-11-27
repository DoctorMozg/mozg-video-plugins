"""How the shots of a package use its clips: what each clip gives and where the footage runs out."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import cast

import pytest
from document_edits import Json
from dramakit.errors import PackageError
from dramakit.footage_coverage import Coverage, FaultKind, cover
from fixtures_package import MakePackage

Cover = Callable[..., Coverage]

# The kitchen-recap example: footage, 15 s, clips A001_C003 (41.2 s) and A001_C007 (18.5 s).
# Beat b1 (0-10 s) has the shots f01 (A001_C003, 12-17 s) and f02 (A001_C007, 3-8 s); beat b2
# (10-15 s) has a still, f03, and a title, f04.
BEATS_BY_SHOTS = "beat b2 (10-15 s) has no footage; shots f03, f04"

# The still and the title cut from the first clip: nothing is left without footage.
CUT_THROUGHOUT: Json = {
    "shots[2].origin": "footage",
    "shots[2].clip_id": "A001_C003",
    "shots[2].in_s": 20,
    "shots[2].out_s": 23,
    "shots[3].origin": "footage",
    "shots[3].clip_id": "A001_C003",
    "shots[3].in_s": 25,
    "shots[3].out_s": 27,
}


def add_shots(*shots: Json) -> Json:
    return {"shots": lambda old: [*old, *shots]}


def footage_shot(shot_id: str, first: float, last: float, *, clip: str = "A001_C003") -> Json:
    return {
        "id": shot_id,
        "scene_id": "demolition",
        "order": 10,
        "beat_id": "b1",
        "planned_s": last - first,
        "origin": "footage",
        "clip_id": clip,
        "in_s": first,
        "out_s": last,
        "audio_content": "ambience",
        "criticality": "should",
        "fallback": "skip",
    }


GENERATED_SHOT: Json = {
    "id": "g01",
    "scene_id": "result",
    "order": 11,
    "beat_id": "b2",
    "planned_s": 4,
    "origin": "generated",
    "audio_content": "none",
    "criticality": "may",
    "fallback": "skip",
}


@pytest.fixture
def covered(make_package: MakePackage) -> Cover:
    """The coverage of the kitchen-recap example with edits, as `make_document` takes them."""

    def run(edits: Mapping[str, object] | None = None) -> Coverage:
        return cover(make_package(edits, base="kitchen"), "the kitchen package")

    return run


def fault_texts(coverage: Coverage) -> list[str]:
    return [fault.message for fault in coverage.faults]


class TestClips:
    def test_each_clip_lists_the_stretches_cut_from_it(self, covered: Cover) -> None:
        coverage = covered()

        assert [
            (use.clip.id, [(each.shot_id, each.in_s, each.out_s) for each in use.stretches])
            for use in coverage.clips
        ] == [("A001_C003", [("f01", 12, 17)]), ("A001_C007", [("f02", 3, 8)])]

    def test_a_clip_gives_the_sum_of_its_stretches(self, covered: Cover) -> None:
        coverage = covered(add_shots(footage_shot("f05", 20, 23)))

        assert [use.used_s for use in coverage.clips] == [8, 5]

    def test_the_stretches_of_a_clip_follow_the_order_the_shots_play(self, covered: Cover) -> None:
        late = {**footage_shot("f05", 2, 5), "order": 0}

        coverage = covered(add_shots(late))

        assert [each.shot_id for each in coverage.clips[0].stretches] == ["f05", "f01"]

    def test_a_clip_no_shot_cuts_is_unused_and_is_no_gap(self, covered: Cover) -> None:
        spare = {"id": "A001_C009", "file": "A001_C009.mov", "duration_s": 12}
        baseline = covered().gaps

        coverage = covered({"footage": lambda old: [*old, spare]})

        assert [clip.id for clip in coverage.unused] == ["A001_C009"]
        assert coverage.gaps == baseline

    def test_the_seconds_cut_are_those_of_the_stretches_and_not_of_the_shots(
        self, covered: Cover
    ) -> None:
        coverage = covered({"shots[0].planned_s": 2})

        assert coverage.cut_s == 10

    def test_fractions_of_a_second_are_kept(self, covered: Cover) -> None:
        coverage = covered({"shots[0].in_s": 12.5, "shots[0].out_s": 17.25})

        assert coverage.clips[0].used_s == 4.75
        assert "f01 12.5-17.25 s" in coverage.text()

    def test_the_footage_supplied_is_the_sum_of_the_clips(self, covered: Cover) -> None:
        assert covered().supplied_s == pytest.approx(59.7)

    def test_the_runtime_is_the_one_of_the_brief(self, covered: Cover) -> None:
        assert covered({"brief.runtime_s": 30}).runtime_s == 30


class TestBeatsAndShotsWithoutFootage:
    def test_a_beat_of_stills_and_titles_is_a_gap_and_so_is_each_of_its_shots(
        self, covered: Cover
    ) -> None:
        coverage = covered()

        assert [(bare.beat.id, bare.shots) for bare in coverage.bare_beats] == [
            ("b2", ("f03", "f04"))
        ]
        assert [(shot.id, shot.origin.value) for shot in coverage.bare_shots] == [
            ("f03", "still"),
            ("f04", "title"),
        ]
        assert coverage.gaps == 3

    def test_a_piece_cut_from_footage_throughout_has_no_gap(self, covered: Cover) -> None:
        coverage = covered(CUT_THROUGHOUT)

        assert coverage.gaps == 0
        assert coverage.text().splitlines()[-1] == "no gaps"

    def test_one_shot_without_footage_is_one_gap_when_its_beat_has_footage(
        self, covered: Cover
    ) -> None:
        coverage = covered({k: v for k, v in CUT_THROUGHOUT.items() if k.startswith("shots[2]")})

        assert [shot.id for shot in coverage.bare_shots] == ["f04"]
        assert coverage.bare_beats == ()
        assert coverage.text().splitlines()[-1] == "1 gap"

    def test_a_beat_that_no_shot_names_is_a_gap(self, covered: Cover) -> None:
        extra = {"id": "b3", "start_s": 15, "end_s": 18}

        coverage = covered({"script.beats": lambda old: [*old, extra]})

        assert [(bare.beat.id, bare.shots) for bare in coverage.bare_beats][-1] == ("b3", ())
        assert "gap: beat b3 (15-18 s) has no footage; no shot names it" in coverage.text()

    def test_a_shot_that_cannot_be_cut_leaves_its_beat_without_footage(
        self, covered: Cover
    ) -> None:
        coverage = covered({"shots[0].clip_id": "A001_C099", "shots[1].clip_id": "A001_C099"})

        assert [bare.beat.id for bare in coverage.bare_beats] == ["b1", "b2"]

    def test_a_generated_shot_in_a_piece_of_footage_shows_no_footage(self, covered: Cover) -> None:
        coverage = covered(add_shots(GENERATED_SHOT))

        assert [shot.id for shot in coverage.bare_shots] == ["f03", "f04", "g01"]
        assert [bare.beat.id for bare in coverage.bare_beats] == ["b2"]

    def test_in_a_mixed_piece_a_generated_shot_is_a_picture_of_its_beat(
        self, covered: Cover
    ) -> None:
        coverage = covered({"brief.mode": "mixed", **add_shots(GENERATED_SHOT)})

        assert [shot.id for shot in coverage.bare_shots] == ["f03", "f04"]
        assert coverage.bare_beats == ()

    def test_a_generated_package_has_no_footage_to_cover(self, make_package: MakePackage) -> None:
        with pytest.raises(PackageError, match=r"harbour\.json: the brief is generated"):
            cover(make_package(base="harbour"), "harbour.json")


class TestFaults:
    @pytest.mark.parametrize(
        ("edits", "kind", "message"),
        [
            (
                {"shots[0].clip_id": None},
                FaultKind.NO_CLIP,
                "shot f01 is cut from footage and names no clip",
            ),
            (
                {"shots[0].clip_id": "A001_C099"},
                FaultKind.UNKNOWN_CLIP,
                "shot f01 names 'A001_C099', which is no clip of the footage",
            ),
            ({"shots[0].in_s": None}, FaultKind.NO_POINTS, "shot f01 names no in point"),
            ({"shots[0].out_s": None}, FaultKind.NO_POINTS, "shot f01 names no out point"),
            (
                {"shots[0].in_s": None, "shots[0].out_s": None},
                FaultKind.NO_POINTS,
                "shot f01 names no in point and no out point",
            ),
            (
                {"shots[0].in_s": 9, "shots[0].out_s": 8},
                FaultKind.BAD_RANGE,
                "shot f01 ends at 8 s, which is not after its start at 9 s",
            ),
            (
                {"shots[0].in_s": 9, "shots[0].out_s": 9},
                FaultKind.BAD_RANGE,
                "shot f01 ends at 9 s, which is not after its start at 9 s",
            ),
            (
                {"shots[0].out_s": 44},
                FaultKind.OUTSIDE_CLIP,
                "shot f01 cuts 12-44 s of A001_C003, which lasts 41.2 s",
            ),
            (
                {"shots[0].in_s": -1},
                FaultKind.OUTSIDE_CLIP,
                "shot f01 cuts -1-17 s of A001_C003, which lasts 41.2 s",
            ),
        ],
    )
    def test_a_shot_that_cannot_be_cut_from_its_clip_is_a_fault(
        self, covered: Cover, edits: Json, kind: FaultKind, message: str
    ) -> None:
        coverage = covered(edits)

        assert [(fault.kind, fault.shots, fault.message) for fault in coverage.faults] == [
            (kind, ("f01",), message)
        ]

    def test_a_shot_that_cannot_be_cut_gives_no_seconds(self, covered: Cover) -> None:
        coverage = covered({"shots[0].clip_id": "A001_C099"})

        assert coverage.cut_s == 5
        assert [use.used_s for use in coverage.clips] == [0, 5]

    @pytest.mark.parametrize("last", [41.2, 41.2005])
    def test_a_stretch_may_end_at_the_end_of_its_clip(self, covered: Cover, last: float) -> None:
        assert covered({"shots[0].in_s": 36, "shots[0].out_s": last}).faults == ()

    def test_a_stretch_past_the_end_by_more_than_a_thousandth_is_outside(
        self, covered: Cover
    ) -> None:
        coverage = covered({"shots[0].in_s": 36, "shots[0].out_s": 41.202})

        assert [fault.kind for fault in coverage.faults] == [FaultKind.OUTSIDE_CLIP]

    def test_a_still_with_a_clip_range_is_not_a_footage_shot(self, covered: Cover) -> None:
        coverage = covered({"shots[2].clip_id": "A001_C099", "shots[2].in_s": 1})

        assert coverage.faults == ()


class TestOverlaps:
    def test_two_stretches_of_one_clip_that_overlap_show_one_moment_twice(
        self, covered: Cover
    ) -> None:
        coverage = covered(add_shots(footage_shot("f05", 16, 20)))

        assert [(fault.kind, fault.shots) for fault in coverage.faults] == [
            (FaultKind.OVERLAP, ("f01", "f05"))
        ]
        assert fault_texts(coverage) == [
            "clip A001_C003 shows one moment twice, in shot f01 (12-17 s) and in shot f05 (16-20 s)"
        ]

    def test_stretches_that_only_touch_do_not_overlap(self, covered: Cover) -> None:
        assert covered(add_shots(footage_shot("f05", 17, 20))).faults == ()

    def test_the_pair_is_named_in_the_order_the_stretches_lie_in_the_clip(
        self, covered: Cover
    ) -> None:
        coverage = covered(add_shots(footage_shot("f05", 10, 13)))

        assert [fault.shots for fault in coverage.faults] == [("f05", "f01")]

    def test_a_long_stretch_is_met_by_each_stretch_inside_it(self, covered: Cover) -> None:
        inside = footage_shot("f06", 13, 15)
        coverage = covered(add_shots(footage_shot("f05", 10, 30), inside))

        assert [fault.shots for fault in coverage.faults] == [("f05", "f01"), ("f05", "f06")]

    def test_identical_stretches_overlap(self, covered: Cover) -> None:
        coverage = covered(add_shots(footage_shot("f05", 12, 17)))

        assert [fault.kind for fault in coverage.faults] == [FaultKind.OVERLAP]

    def test_stretches_of_different_clips_do_not_overlap(self, covered: Cover) -> None:
        assert covered(add_shots(footage_shot("f05", 12, 17, clip="A001_C007"))).faults == ()


class TestText:
    def test_the_example_reads_as_the_clips_then_the_gaps_then_their_count(
        self, covered: Cover
    ) -> None:
        assert covered().text().splitlines() == [
            "kitchen-recap (footage): 2 clips supplied (59.7 s), 10 s of the 15 s runtime cut "
            "from them",
            "A001_C003  41.2 s  5 s used: f01 12-17 s",
            "A001_C007  18.5 s  5 s used: f02 3-8 s",
            f"gap: {BEATS_BY_SHOTS}",
            "gap: shot f03 (still, 3 s) shows no footage",
            "gap: shot f04 (title, 2 s) shows no footage",
            "3 gaps",
        ]

    def test_a_clip_with_several_stretches_lists_them_all(self, covered: Cover) -> None:
        text = covered(add_shots(footage_shot("f05", 20, 23))).text()

        assert "A001_C003  41.2 s  8 s used: f01 12-17 s, f05 20-23 s" in text

    def test_an_unused_clip_says_so(self, covered: Cover) -> None:
        spare = {"id": "A001_C009", "file": "A001_C009.mov", "duration_s": 12}

        text = covered({"footage": lambda old: [*old, spare]}).text()

        assert "A001_C009  12 s  not used" in text

    def test_a_fault_is_a_gap_and_comes_before_the_beats(self, covered: Cover) -> None:
        lines = covered({"shots[0].out_s": 44}).text().splitlines()

        assert lines[3:5] == [
            "gap: shot f01 cuts 12-44 s of A001_C003, which lasts 41.2 s",
            f"gap: {BEATS_BY_SHOTS}",
        ]
        assert lines[-1] == "4 gaps"

    def test_names_from_the_package_stay_on_one_line(self, covered: Cover) -> None:
        odd = "A\x1b[2J\nB"

        text = covered(
            {"footage[0].id": odd, "shots[0].clip_id": odd, "shots[0].id": "f\x1b01"}
        ).text()

        assert "\x1b" not in text
        assert text.splitlines()[1] == "A?[2J B  41.2 s  5 s used: f?01 12-17 s"


class TestAsDict:
    def test_the_report_lists_the_clips_the_gaps_and_the_totals(self, covered: Cover) -> None:
        report = covered().as_dict()

        assert report["package_id"] == "kitchen-recap"
        assert (report["mode"], report["runtime_s"], report["cut_s"], report["gaps"]) == (
            "footage",
            15,
            10,
            3,
        )
        assert report["beats_without_footage"] == [
            {"id": "b2", "start_s": 10, "end_s": 15, "shots": ["f03", "f04"]}
        ]
        assert report["shots_without_footage"] == [
            {"id": "f03", "origin": "still", "planned_s": 3, "beat_id": "b2"},
            {"id": "f04", "origin": "title", "planned_s": 2, "beat_id": "b2"},
        ]

    def test_each_clip_has_its_stretches_with_their_lengths(self, covered: Cover) -> None:
        clips = cast(list[Json], covered().as_dict()["clips"])

        assert clips[0] == {
            "id": "A001_C003",
            "file": "A001_C003.mov",
            "duration_s": 41.2,
            "used_s": 5,
            "stretches": [{"shot_id": "f01", "in_s": 12, "out_s": 17, "length_s": 5}],
        }

    def test_faults_and_unused_clips_are_named(self, covered: Cover) -> None:
        spare = {"id": "A001_C009", "file": "A001_C009.mov", "duration_s": 12}

        report = covered({"footage": lambda old: [*old, spare], "shots[0].clip_id": None}).as_dict()

        assert report["unused"] == ["A001_C003", "A001_C009"]
        assert report["faults"] == [
            {
                "kind": "no_clip",
                "shots": ["f01"],
                "message": "shot f01 is cut from footage and names no clip",
            }
        ]

    def test_the_report_is_plain_json(self, covered: Cover) -> None:
        report = covered(add_shots(footage_shot("f05", 16, 20))).as_dict()

        assert json.loads(json.dumps(report)) == report


class TestRefusals:
    def test_two_clips_with_one_id_are_refused_with_the_file(self, covered: Cover) -> None:
        twin = {"id": "A001_C003", "file": "other.mov", "duration_s": 5}

        with pytest.raises(PackageError, match="the clip id 'A001_C003' is on two clips"):
            covered({"footage": lambda old: [*old, twin]})

    @pytest.mark.parametrize("source", ["", "  "])
    def test_the_source_must_be_named(self, make_package: MakePackage, source: str) -> None:
        with pytest.raises(ValueError, match="source"):
            cover(make_package(base="kitchen"), source)
