"""The clip plan as plain data, which the report is written from."""

from __future__ import annotations

import json

import pytest
from clip_docs import NO_TIME_NOTE, Edits, PlanOf, counted_scene, layout


class TestAsDict:
    def test_the_example_as_plain_data(self, plan_of: PlanOf) -> None:
        assert plan_of().as_dict("pier.json") == {
            "source": "pier.json",
            "package_id": "harbour-morning",
            "mode": "generated",
            "generator": "seedance-2.5@1",
            "limits": {
                "clip_window_s": {"low": 4, "high": 30},
                "beat_price_s": 4,
                "scene_limit_s": 60,
            },
            "scenes": [
                {
                    "scene": "sc1",
                    "title": "The pier at dawn",
                    "beats": 1,
                    "given_s": 8,
                    "time_from": "duration_s",
                    "time_s": 8,
                    "planned": True,
                    "parts": [
                        {
                            "part": 1,
                            "time_s": 8,
                            "beats": 1,
                            "short_s": 0,
                            "clips": [{"clip": 1, "length_s": 8, "beats": 1}],
                        }
                    ],
                    "notes": [],
                },
                {
                    "scene": "sc2",
                    "title": "The boat leaves",
                    "beats": 1,
                    "given_s": 8,
                    "time_from": "duration_s",
                    "time_s": 8,
                    "planned": True,
                    "parts": [
                        {
                            "part": 1,
                            "time_s": 8,
                            "beats": 1,
                            "short_s": 0,
                            "clips": [{"clip": 1, "length_s": 8, "beats": 1}],
                        }
                    ],
                    "notes": [],
                },
            ],
            "notes": [],
            "summary": {
                "scenes": 2,
                "planned": 2,
                "clips": 2,
                "planned_s": 16,
                "given_s": 16,
                "runtime_s": 16,
                "notes": 0,
            },
        }

    def test_a_scene_left_out_has_no_parts_and_says_why(self, plan_of: PlanOf) -> None:
        report = plan_of(layout(counted_scene("a", 2, None))).as_dict("p.json")

        scenes = report["scenes"]
        assert isinstance(scenes, list)
        assert scenes[0] == {
            "scene": "a",
            "title": None,
            "beats": 2,
            "given_s": None,
            "time_from": None,
            "time_s": None,
            "planned": False,
            "parts": [],
            "notes": [NO_TIME_NOTE],
        }

    def test_a_footage_plan_has_no_numbers(self, plan_of: PlanOf) -> None:
        report = plan_of(base="kitchen").as_dict("k.json")

        assert (report["generator"], report["limits"], report["scenes"]) == (None, None, [])

    def test_a_part_that_is_short_says_by_how_much(self, plan_of: PlanOf) -> None:
        report = plan_of(layout(counted_scene("a", 5, 12))).as_dict("p.json")

        scenes = report["scenes"]
        assert isinstance(scenes, list)
        assert scenes[0]["parts"][0]["short_s"] == 8

    @pytest.mark.parametrize(
        "edits",
        [
            None,
            layout(counted_scene("a", 10, 100)),
            layout(counted_scene("a", 2, None), counted_scene("b", 5, 12)),
            {"brief.mode": "mixed", "shots[0].origin": "footage"},
        ],
    )
    def test_the_report_is_plain_json(self, plan_of: PlanOf, edits: Edits | None) -> None:
        report = plan_of(edits).as_dict("p.json")

        assert json.loads(json.dumps(report)) == report
