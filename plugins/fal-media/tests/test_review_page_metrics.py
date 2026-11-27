"""The measures on the review page: a metrics file read for its bytes, and the drift curve."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_plan_docs import Json, parsed, plan, plate, request
from falkit.metrics_file import Method, metrics_path, record_metrics
from falkit.review_page_metrics import attempt_metrics, drift_of

SHA = "a" * 64
METHOD = (Method("auraface", "glintr100.onnx a7933ea53301"),)
PLAN = parsed(
    plan(
        plate(id="face", links={"asset_id": "face"}),
        *(request(id=shot, links={"shot_id": shot}) for shot in ("s01", "s02", "s03")),
        request(id="s02-redraw1", redraws="s02", links={"shot_id": "s02"}),
    )
)


def face(person: str, median: float, **more: object) -> Json:
    return {"person": person, "readable": True, "similarity": {"median": median, "min": 0.1}} | more


def attempt(step: str, n: int, *faces: Json, shot: str | None = None) -> Json:
    found: Json = {"step": step, "n": n, "metrics": {"faces": list(faces), "method": []}}
    return found | {"shot": shot or step}


def points(series: list[Json], person: str) -> list[tuple[object, ...]]:
    [chosen] = [each for each in series if each["person"] == person]
    listed = chosen["points"]
    assert isinstance(listed, list)
    return [(each["step"], each["n"], each["similarity"], "outlier" in each) for each in listed]


class TestTheFile:
    @pytest.fixture
    def take(self, tmp_path: Path) -> Path:
        found = tmp_path / "s01-t1.mp4"
        found.write_bytes(b"a take")
        return found

    def test_the_measures_of_these_bytes_are_shown(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": [face("Mara", 0.6)]}, METHOD)

        found, problem = attempt_metrics(take, SHA)

        assert problem is None
        assert found == {"faces": [face("Mara", 0.6)], "method": [METHOD[0].as_document()]}

    def test_a_file_never_measured_shows_nothing_and_says_nothing(self, take: Path) -> None:
        assert attempt_metrics(take, SHA) == (None, None)

    def test_the_measures_of_other_bytes_are_not_borrowed(self, take: Path) -> None:
        record_metrics(take, SHA, {"faces": [face("Mara", 0.6)]}, METHOD)

        assert attempt_metrics(take, "b" * 64) == (None, None)

    def test_a_broken_file_is_named(self, take: Path) -> None:
        metrics_path(take).write_text("{", encoding="utf-8")

        found, problem = attempt_metrics(take, SHA)

        assert found is None
        assert problem is not None
        assert take.name in problem


class TestTheDriftCurve:
    def test_the_points_run_by_shot_then_request_then_attempt(self) -> None:
        attempts = [
            attempt("s02-redraw1", 1, face("Mara", 0.5), shot="s02"),
            attempt("s02", 2, face("Mara", 0.6)),
            attempt("s01", 1, face("Mara", 0.7)),
            attempt("s02", 1, face("Mara", 0.55)),
        ]

        series = drift_of(PLAN, attempts)

        assert points(series, "Mara") == [
            ("s01", 1, 0.7, False),
            ("s02", 1, 0.55, False),
            ("s02", 2, 0.6, False),
            ("s02-redraw1", 1, 0.5, False),
        ]

    def test_each_person_has_a_series_of_their_own(self) -> None:
        attempts = [
            attempt("s01", 1, face("Mara", 0.7), face("Ilya", 0.5)),
            attempt("s02", 1, face("Ilya", 0.6)),
        ]

        series = drift_of(PLAN, attempts)

        assert [each["person"] for each in series] == ["Mara", "Ilya"]
        assert points(series, "Ilya") == [("s01", 1, 0.5, False), ("s02", 1, 0.6, False)]

    @pytest.mark.parametrize(
        "left_out",
        [
            {"person": "Mara", "readable": False},
            face("Mara", 0.9, flags=["reflection"]),
            {"readable": True, "similarity": {"median": 0.9, "min": 0.9}},
            {"person": "Mara", "readable": True},
        ],
        ids=["unreadable", "reflection", "extra face", "no similarity"],
    )
    def test_a_face_that_says_nothing_of_the_person_is_no_point(self, left_out: Json) -> None:
        series = drift_of(PLAN, [attempt("s01", 1, face("Mara", 0.7)), attempt("s02", 1, left_out)])

        assert points(series, "Mara") == [("s01", 1, 0.7, False)]

    def test_a_picture_with_no_shot_is_not_on_the_curve(self) -> None:
        no_shot: Json = {"step": "face", "n": 1, "metrics": {"faces": [face("Mara", 0.9)]}}

        assert drift_of(PLAN, [no_shot]) == []

    def test_an_attempt_never_measured_has_no_point(self) -> None:
        assert drift_of(PLAN, [{"step": "s01", "n": 1, "shot": "s01"}]) == []


class TestOutliers:
    def test_a_take_far_from_the_others_is_marked(self) -> None:
        attempts = [
            attempt("s01", 1, face("Mara", 0.62)),
            attempt("s02", 1, face("Mara", 0.30)),
            attempt("s03", 1, face("Mara", 0.60)),
        ]

        assert [point[3] for point in points(drift_of(PLAN, attempts), "Mara")] == [
            False,
            True,
            False,
        ]

    def test_a_gap_of_the_floor_itself_is_no_outlier(self) -> None:
        attempts = [
            attempt("s01", 1, face("Mara", 0.6)),
            attempt("s02", 1, face("Mara", 0.4)),
            attempt("s03", 1, face("Mara", 0.6)),
        ]

        assert not any(point[3] for point in points(drift_of(PLAN, attempts), "Mara"))

    def test_two_takes_are_too_few_to_tell_which_is_far(self) -> None:
        attempts = [attempt("s01", 1, face("Mara", 0.9)), attempt("s02", 1, face("Mara", 0.2))]

        assert not any(point[3] for point in points(drift_of(PLAN, attempts), "Mara"))
