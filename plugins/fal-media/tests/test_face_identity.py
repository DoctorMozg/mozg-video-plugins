"""Who the sampled faces are, on tables of similarities: people, reflections, extras, copies."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date

import pytest
from fakes_faces import LIVE_ROWS, live_models
from falkit.estimate_render import JsonObject
from falkit.face_frames import ColourFrame
from falkit.face_identity import (
    IDENTITY_PATH,
    FaceIdentityError,
    IdentityRules,
    IdentityScorer,
    Person,
    SampledFace,
    sample_faces,
    shipped_identity_rules,
)
from falkit.face_models import FaceBox

RULES = IdentityRules(
    "test",
    date(2026, 11, 5),
    match_floor=0.4,
    reflection_floor=0.7,
    copy_floor=0.9,
    min_face_side=40,
    identity_floor=0.5,
)
FIVE = ((30.0, 40.0), (70.0, 40.0), (50.0, 60.0), (35.0, 80.0), (65.0, 80.0))


class Table:
    """Similarities named by the faces' labels; the identities are those labels."""

    def __init__(self, table: Mapping[tuple[str, str], float]) -> None:
        self._table = {frozenset(pair): value for pair, value in table.items()}

    def embed(self, frame: ColourFrame, box: FaceBox) -> object:
        raise AssertionError("the scorer never embeds")

    def similarity(self, first: object, second: object) -> float:
        if first == second:
            return 1.0
        # Pairs the table leaves out are strangers to each other.
        return self._table.get(frozenset({str(first), str(second)}), 0.0)


def face(label: str, at: float = 0.0, side: float = 100.0) -> SampledFace:
    return SampledFace(at, FaceBox(0.0, 0.0, side, side, FIVE, 0.9), label)


def scored(
    table: Mapping[tuple[str, str], float], samples: list[SampledFace], *people: Person
) -> list[JsonObject]:
    return IdentityScorer(Table(table), RULES).entries(samples, people)


ANNA = Person("Anna", ("anna-front", "anna-side"))
BORIS = Person("Boris", ("boris-front",))


class TestAPersonsSimilarity:
    def test_each_sample_keeps_its_best_reference_then_median_and_minimum(self) -> None:
        table = {
            ("s1", "anna-front"): 0.7,
            ("s1", "anna-side"): 0.3,
            ("s2", "anna-side"): 0.6,
            ("s3", "anna-front"): 0.5,
        }
        samples = [face("s1", 0.0), face("s2", 0.5), face("s3", 1.0)]

        assert scored(table, samples, ANNA) == [
            {"person": "Anna", "readable": True, "similarity": {"median": 0.6, "min": 0.5}}
        ]

    def test_a_person_never_found_cannot_be_read(self) -> None:
        found = scored({("s1", "anna-front"): 0.8}, [face("s1")], ANNA, BORIS)

        assert found[1] == {"person": "Boris", "readable": False}

    def test_a_person_without_reference_faces_cannot_be_read(self) -> None:
        found = scored({}, [face("s1")], Person("Cleo", ()))

        assert found == [{"person": "Cleo", "readable": False}, {"readable": True}]

    def test_each_sample_goes_to_the_person_it_matches_best(self) -> None:
        table = {
            ("s1", "anna-front"): 0.5,
            ("s1", "boris-front"): 0.8,
            ("s2", "anna-front"): 0.9,
        }

        found = scored(table, [face("s1", 0.0), face("s2", 0.0)], ANNA, BORIS)

        assert [entry["similarity"] for entry in found] == [
            {"median": 0.9, "min": 0.9},
            {"median": 0.8, "min": 0.8},
        ]

    def test_names_must_be_unique(self) -> None:
        with pytest.raises(ValueError, match="named once"):
            scored({}, [], ANNA, ANNA)


class TestExtraFaces:
    def test_a_face_under_the_match_floor_with_everyone_is_an_extra_face(self) -> None:
        found = scored({("s1", "anna-front"): 0.39}, [face("s1")], ANNA)

        assert found == [{"person": "Anna", "readable": False}, {"readable": True}]

    def test_samples_of_one_stranger_through_the_file_are_one_extra_face(self) -> None:
        table = {("x1", "x2"): 0.6, ("x1", "y1"): 0.1}
        samples = [face("x1", 0.0), face("x2", 0.5), face("y1", 0.5)]

        assert scored(table, samples, ANNA)[1:] == [{"readable": True}, {"readable": True}]

    def test_a_second_face_like_the_person_in_one_frame_is_not_them(self) -> None:
        table = {("sure", "anna-front"): 0.8, ("other", "anna-front"): 0.6}

        found = scored(table, [face("other", 0.0, 90), face("sure", 0.0, 80)], ANNA)

        assert found == [
            {"person": "Anna", "readable": True, "similarity": {"median": 0.8, "min": 0.8}},
            {"readable": True},
        ]


class TestReflections:
    def test_a_smaller_copy_of_the_person_is_their_reflection_and_off_their_curve(self) -> None:
        table = {
            ("face", "anna-front"): 0.8,
            ("mirror", "anna-front"): 0.65,
            ("face", "mirror"): 0.75,
        }
        samples = [face("face", 0.0, 120), face("mirror", 0.0, 60)]

        assert scored(table, samples, ANNA, BORIS) == [
            {"person": "Anna", "readable": True, "similarity": {"median": 0.8, "min": 0.8}},
            {
                "person": "Anna",
                "readable": True,
                "similarity": {"median": 0.65, "min": 0.65},
                "flags": ["reflection"],
            },
            {"person": "Boris", "readable": False},
        ]

    def test_two_faces_under_the_reflection_floor_are_two_faces(self) -> None:
        table = {("face", "anna-front"): 0.8, ("mirror", "face"): 0.69}

        found = scored(table, [face("face", 0.0, 120), face("mirror", 0.0, 60)], ANNA)

        assert found[1] == {"readable": True}

    def test_a_copy_of_an_extra_face_is_an_extra_reflection(self) -> None:
        table = {("stranger", "glass"): 0.9}

        found = scored(table, [face("stranger", 0.0, 120), face("glass", 0.0, 50)], ANNA)

        assert found[1:] == [{"readable": True}, {"readable": True, "flags": ["reflection"]}]


class TestCopiedPose:
    def test_samples_this_close_to_one_reference_copied_it(self) -> None:
        table = {("s1", "anna-front"): 0.95, ("s2", "anna-front"): 0.91}

        found = scored(table, [face("s1", 0.0), face("s2", 0.5)], ANNA)

        assert found[0]["flags"] == ["copy_paste"]

    def test_closeness_spread_over_several_references_is_no_copy(self) -> None:
        table = {
            ("s1", "anna-front"): 0.95,
            ("s1", "anna-side"): 0.5,
            ("s2", "anna-side"): 0.95,
            ("s2", "anna-front"): 0.5,
        }

        found = scored(table, [face("s1", 0.0), face("s2", 0.5)], ANNA)

        assert "flags" not in found[0]


class TestTheLiveRunReplayed:
    """The photo at full HD as the take, the same photo at half size as the references."""

    def test_both_people_are_found_and_the_rescaled_picture_reads_as_a_copy(self) -> None:
        models = live_models()
        full, half = (ColourFrame(0.0, *size, b"") for size in LIVE_ROWS)
        first, second = sample_faces([half], models, RULES)
        people = [Person("left", (first.identity,)), Person("right", (second.identity,))]

        found = IdentityScorer(models.embedder, RULES).entries(
            sample_faces([full], models, RULES), people
        )

        assert found == [
            {"person": "left", "readable": True, "similarity": {"median": 0.624, "min": 0.624}},
            {
                "person": "right",
                "readable": True,
                "similarity": {"median": 0.929, "min": 0.929},
                "flags": ["copy_paste"],
            },
        ]

    def test_faces_too_small_to_score_are_left_out(self) -> None:
        rules = IdentityRules("test", date(2026, 11, 5), 0.4, 0.7, 0.9, 180, 0.5)
        frame = ColourFrame(0.0, 960, 640, b"")

        (kept,) = sample_faces([frame], live_models(), rules)

        assert kept.identity == "A960"


class TestTheDataFile:
    def test_the_shipped_values_load(self) -> None:
        rules = shipped_identity_rules()

        assert (rules.match_floor, rules.reflection_floor, rules.copy_floor) == (0.4, 0.7, 0.9)
        assert rules.min_face_side == 40

    def test_every_value_is_marked_untested(self) -> None:
        assert "UNTESTED" in json.loads(IDENTITY_PATH.read_text(encoding="utf-8"))["source"]

    @pytest.mark.parametrize(
        ("name", "value"), [("match_floor", 1.5), ("min_face_side", 0), ("copy_floor", "high")]
    )
    def test_a_value_out_of_its_bounds_is_named(self, name: str, value: object) -> None:
        document = json.loads(IDENTITY_PATH.read_text(encoding="utf-8"))
        document["thresholds"][name]["value"] = value

        with pytest.raises(FaceIdentityError, match=f"thresholds/{name}/value"):
            IdentityRules.parse(document)

    def test_a_missing_threshold_is_named(self) -> None:
        document = json.loads(IDENTITY_PATH.read_text(encoding="utf-8"))
        del document["thresholds"]["reflection_floor"]

        with pytest.raises(FaceIdentityError, match="lacks reflection_floor"):
            IdentityRules.parse(document)
