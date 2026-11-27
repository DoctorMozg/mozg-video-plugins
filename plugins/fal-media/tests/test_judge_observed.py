"""The end states of a take: the frames its windows end on, and the judge's words read from them."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import ClassVar

import pytest
from fal_judge_docs import person, prop, shows, still
from fal_judge_docs import sheet_of as picture_sheet
from fal_motion_docs import clip_showing, scan_of, sheet_for
from fal_plan_docs import ABSENT, Json
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_observed import (
    EndPoint,
    Observation,
    ObservedProp,
    ObservedSubject,
    Position,
    Seen,
    end_points,
    end_state_document,
    end_state_lines,
    read_observed,
)
from falkit.judge_sheet import Sheet

LAST_S = 47 / 24
SUBJECT: Json = {
    "name": "Mara",
    "wears": "a green coat, wet to the knees",
    "holds": {"left": "nothing", "right": "the rope"},
    "state": "kneeling",
    "position": {"screen": "left", "facing": "right"},
}


def take(ends: dict[str, float] | None = None, **parts: object) -> Sheet:
    """A take of 2 s at 24 fps that shows Mara, Tom and a rope, ending its windows at `ends`."""
    cast = parts.pop("people", [person("Mara"), person("Tom")])
    shown = {"people": cast, "props": [prop("rope", 300, "length")]} | parts
    scan = scan_of(48)
    sheet = sheet_for(clip_showing("shot", **shown), scan=scan)
    return replace(sheet, take=TakeFacts(scan, plan_layout(scan, ends)))


def points(ends: dict[str, float] | None = None) -> tuple[EndPoint, ...]:
    layout = take(ends).layout
    assert layout is not None
    return end_points(layout)


def read(sheet: Sheet, raw: object) -> tuple[Observation, ...]:
    found, problems, notes = read_observed(sheet, raw)
    assert problems == []
    assert notes == []
    return found


def problems_of(sheet: Sheet, raw: object) -> list[str]:
    return read_observed(sheet, raw)[1]


def notes_of(sheet: Sheet, raw: object) -> list[str]:
    return read_observed(sheet, raw)[2]


class TestTheFramesAsked:
    def test_a_take_with_no_joint_is_asked_its_last_frame(self) -> None:
        assert points() == (EndPoint("L", 48, pytest.approx(LAST_S)),)  # type: ignore[arg-type]

    def test_each_window_that_ends_in_the_take_is_asked_its_out_point(self) -> None:
        assert points({"j1": 1.0, "j2": 1.5}) == (
            EndPoint("E1", 25, 1.0, (("j1", 1.0),)),
            EndPoint("E2", 37, 1.5, (("j2", 1.5),)),
        )

    def test_windows_that_end_on_one_frame_are_asked_it_once(self) -> None:
        [point] = points({"j1": 1.0, "j2": 1.01})

        assert point.joins == (("j1", 1.0), ("j2", 1.01))

    def test_a_window_that_ends_with_the_take_is_asked_the_last_frame_for_its_joint(self) -> None:
        [point] = points({"j1": 2.0})

        assert (point.ref, point.frame, point.joins) == ("L", 48, (("j1", 2.0),))


class TestTheBlock:
    def test_a_take_without_a_joint_is_asked_its_last_frame_and_told_why(self) -> None:
        lines = end_state_lines(take())

        assert lines[0].startswith("end state: what each frame below shows")
        assert lines[1] == (
            "  L  frame 48, 1.96 s: the last frame, as no window of the take ends at a joint"
        )

    def test_each_out_point_names_the_joints_whose_window_ends_there(self) -> None:
        lines = end_state_lines(take({"j1": 1.0, "j2": 1.01, "j3": 1.5}))

        assert lines[1:3] == [
            "  E1  frame 25, 1.00 s: where the window at joints j1, j2 ends",
            "  E2  frame 37, 1.50 s: where the window at joint j3 ends",
        ]

    @pytest.mark.parametrize(
        ("people", "told"),
        [
            ([person("Mara"), person("Tom")], "(the plan lists Mara, Tom)"),
            ([], "(the plan lists no people, so write an empty list)"),
            (ABSENT, "(the plan does not list its people: name each as seen)"),
        ],
        ids=["listed", "nobody", "not listed"],
    )
    def test_it_names_the_people_the_answer_may_name(self, people: object, told: str) -> None:
        [line] = [each for each in end_state_lines(take(people=people)) if "subjects:" in each]

        assert told in line

    def test_it_says_plainly_which_hand_or_to_leave_holds_out(self) -> None:
        lines = end_state_lines(take())

        assert (
            '  holds: the subject\'s own left or right hand, as {"left": ...} or {"right": ...} '
            "or both; when no hand can be named, leave holds out, and never write it as {}"
        ) in lines
        assert not any(each.startswith("  holds names the subject") for each in lines)

    def test_it_says_that_a_reflection_is_no_subject(self) -> None:
        assert (
            "  a figure in a mirror or in glass that copies someone in view is a reflection, "
            "not a subject" in end_state_lines(take())
        )

    def test_its_example_holds_only_what_the_reader_takes(self) -> None:
        # A plan that lists no names takes the example's stand-ins for them.
        sheet = take({"j1": 1.0}, people=ABSENT, props=ABSENT)
        example = end_state_lines(sheet)[-1].removeprefix("  for example ")

        observed = json.loads("{" + example + "}")["observed"]

        assert list(observed) == ["E1"]
        assert read_observed(sheet, observed)[1] == []

    def test_a_picture_has_no_block(self) -> None:
        sheet = picture_sheet(still("scene", shows=shows(people=[person()])))

        assert (end_state_lines(sheet), end_state_document(sheet)) == ([], None)

    def test_the_document_lists_the_frames_their_joints_and_the_names(self) -> None:
        assert end_state_document(take({"j1": 1.0, "j2": 1.01})) == {
            "key": "observed",
            "frames": [
                {
                    "ref": "E1",
                    "frame": 25,
                    "seconds": 1.0,
                    "joins": [{"join": "j1", "at_s": 1.0}, {"join": "j2", "at_s": 1.01}],
                }
            ],
            "people": ["Mara", "Tom"],
            "props": ["rope"],
        }


class TestWhatIsRead:
    def test_every_field_is_kept_as_the_judge_wrote_it(self) -> None:
        raw = {"L": {"subjects": [SUBJECT], "props": [{"name": "rope", "state": "taut"}]}}

        [found] = read(take(), raw)

        assert found.seen.subjects == (
            ObservedSubject(
                "Mara",
                "a green coat, wet to the knees",
                (("left", "nothing"), ("right", "the rope")),
                "kneeling",
                Position("left", "right"),
            ),
        )
        assert found.seen.props == (ObservedProp("rope", "taut"),)

    def test_the_last_frame_is_placed_at_its_own_seconds(self) -> None:
        [found] = read(take(), {"L": {"light": "low sun from the right"}})

        assert found.as_document() == {
            "at_s": pytest.approx(LAST_S),
            "from": "last_frame",
            "ref": "L",
            "frame": 48,
            "light": "low sun from the right",
        }

    def test_an_out_point_is_placed_at_the_seconds_the_plan_gives_its_joint(self) -> None:
        [found] = read(take({"j1": 1.01}), {"E1": {"time_of_day": "dawn"}})

        assert found.as_document() == {
            "at_s": 1.01,
            "from": "join",
            "join": "j1",
            "ref": "E1",
            "frame": 25,
            "time_of_day": "dawn",
        }

    def test_one_description_of_a_shared_frame_serves_each_window_in_time_order(self) -> None:
        found = read(take({"late": 1.01, "early": 1.0}), {"E1": {"subjects": []}})

        assert [(each.join, each.at_s) for each in found] == [("early", 1.0), ("late", 1.01)]
        assert {each.seen for each in found} == {Seen(subjects=())}

    def test_two_out_points_are_read_in_time_order(self) -> None:
        found = read(
            take({"j2": 1.5, "j1": 1.0}), {"E2": {"light": "dusk"}, "E1": {"light": "day"}}
        )

        assert [each.ref for each in found] == ["E1", "E2"]

    def test_an_empty_list_says_the_frame_shows_none_and_is_kept(self) -> None:
        [found] = read(take(), {"L": {"subjects": [], "props": []}})

        assert found.as_document()["subjects"] == []
        assert found.as_document()["props"] == []

    def test_text_is_trimmed_and_a_hand_left_out_was_not_seen(self) -> None:
        raw = {"L": {"subjects": [{"name": " Tom ", "holds": {"right": " a lamp "}}]}}

        [found] = read(take(), raw)

        assert found.seen.subjects is not None
        assert found.seen.subjects[0].as_document() == {"name": "Tom", "holds": {"right": "a lamp"}}

    def test_a_plan_that_does_not_list_its_people_takes_any_name(self) -> None:
        sheet = take(people=ABSENT)

        [found] = read(sheet, {"L": {"subjects": [{"name": "a fisherman"}]}})

        assert found.seen.subjects == (ObservedSubject("a fisherman"),)


class TestFacingCenter:
    RAW: ClassVar[dict[str, object]] = {
        "L": {"subjects": [{"name": "Mara", "position": {"screen": "left", "facing": "center"}}]}
    }

    def test_it_is_kept_as_camera_with_a_note_and_is_not_a_problem(self) -> None:
        [found] = read_observed(take(), self.RAW)[0]
        problems, notes = read_observed(take(), self.RAW)[1:]

        assert problems == []
        assert found.as_document()["subjects"] == [
            {"name": "Mara", "position": {"screen": "left", "facing": "camera"}}
        ]
        assert len(notes) == 1
        assert "center" in notes[0]


class TestAGroupOnBothSides:
    RAW: ClassVar[dict[str, object]] = {
        "L": {
            "subjects": [
                {
                    "name": "Mara",
                    "state": "dancing in a line across the frame",
                    "position": {"screen": "spread", "facing": "camera"},
                }
            ]
        }
    }

    def test_a_spread_group_is_kept_without_a_screen_side_and_with_a_note(self) -> None:
        sheet = take()

        [found] = read_observed(sheet, self.RAW)[0]
        problems, notes = read_observed(sheet, self.RAW)[1:]

        assert problems == []
        assert found.seen.subjects == (
            ObservedSubject("Mara", state="dancing in a line across the frame"),
        )
        assert len(notes) == 1
        assert "spread" in notes[0]
        assert "state" in notes[0]

    def test_the_document_the_ledger_takes_holds_no_position_for_it(self) -> None:
        [found] = read_observed(take(), self.RAW)[0]

        subjects = found.as_document()["subjects"]
        assert isinstance(subjects, list)
        assert "position" not in subjects[0]

    def test_the_block_tells_the_judge_how_to_place_a_group(self) -> None:
        text = "\n".join(end_state_lines(take()))

        assert "spread" in text


class TestAPropTheShowsDoesNotList:
    RAW: ClassVar[dict[str, object]] = {
        "L": {"props": [{"name": "rope"}, {"name": "mirror shards", "state": "scattered"}]}
    }

    def test_it_is_kept_as_seen_with_a_note_and_no_refusal(self) -> None:
        found, problems, notes = read_observed(take(), self.RAW)

        assert problems == []
        [seen] = found
        assert [each.name for each in seen.seen.props or ()] == ["rope", "mirror shards"]
        assert notes == [
            "observed L props names 'mirror shards', and the plan's shows lists rope; kept as seen"
        ]

    def test_a_plan_that_lists_no_props_keeps_what_the_frame_shows(self) -> None:
        found, problems, notes = read_observed(take(props=[]), {"L": {"props": [{"name": "lamp"}]}})

        assert problems == []
        assert [each.name for each in found[0].seen.props or ()] == ["lamp"]
        assert len(notes) == 1

    def test_a_listed_prop_brings_no_note(self) -> None:
        assert notes_of(take(), {"L": {"props": [{"name": "rope"}]}}) == []


class TestWhatIsRefused:
    def test_a_picture_has_no_end_state(self) -> None:
        sheet = picture_sheet(still("scene", shows=shows(people=[person()])))

        [problem] = problems_of(sheet, {"L": {"light": "day"}})

        assert "a picture has none: leave it out" in problem

    @pytest.mark.parametrize("raw", [[{"light": "day"}], "L", None])
    def test_what_is_not_an_object_of_frames(self, raw: object) -> None:
        [problem] = problems_of(take(), raw)

        assert problem.startswith("observed must be an object with one entry for each frame")
        assert "(L)" in problem

    def test_a_frame_left_out_and_a_frame_not_asked_are_both_named(self) -> None:
        problems = problems_of(take({"j1": 1.0}), {"L": {"light": "day"}})

        assert problems == [
            "observed names 'L', which is no frame of the end-state block (E1)",
            "observed has no entry for E1",
        ]

    @pytest.mark.parametrize(
        ("entry", "problem"),
        [
            ({}, "observed L describes nothing: give subjects, props, light, time_of_day"),
            ("dawn", "observed L must be an object, got 'dawn'"),
            ({"light": "day", "mood": "calm"}, "observed L has fields nobody reads: mood"),
            ({"light": "  "}, "observed L light must be a non-empty text, got '"),
            ({"subjects": "Mara"}, "observed L subjects must be a list, got 'Mara'"),
            ({"subjects": [{"wears": "a coat"}]}, "observed L subjects[1] needs a name"),
            ({"subjects": ["Mara"]}, "observed L subjects[1] must be an object, got 'Mara'"),
            (
                {"subjects": [{"name": "Ana"}]},
                "observed L subjects names 'Ana', and the plan's shows lists Mara, Tom",
            ),
            (
                {"subjects": [{"name": "Tom"}, {"name": "Tom"}]},
                "observed L subjects names 'Tom' twice",
            ),
            (
                {"subjects": [{"name": "Mara", "holds": {}}]},
                "observed L Mara holds names no hand",
            ),
            (
                {"subjects": [{"name": "Mara", "holds": {"left": "nothing", "both": "a rope"}}]},
                "observed L Mara holds has fields nobody reads: both",
            ),
            (
                {"subjects": [{"name": "Mara", "position": {"screen": "middle"}}]},
                "observed L Mara position screen must be one of left, center, right "
                "(or spread for a group on both sides), got 'middle'",
            ),
            (
                {"subjects": [{"name": "Mara", "position": {"screen": "left", "facing": "up"}}]},
                "observed L Mara position facing must be one of left, right, camera, away",
            ),
            (
                {"subjects": [{"name": "Mara", "position": {"facing": "camera"}}]},
                "observed L Mara position screen must be one of left, center, right "
                "(or spread for a group on both sides), got None",
            ),
        ],
        ids=[
            "nothing",
            "not an object",
            "an unknown field",
            "blank text",
            "subjects not a list",
            "no name",
            "a bare name",
            "a person the plan lacks",
            "a person twice",
            "no hand",
            "an unknown hand",
            "an unknown screen side",
            "an unknown facing",
            "no screen side",
        ],
    )
    def test_each_fault_of_an_entry_is_named(self, entry: object, problem: str) -> None:
        problems = problems_of(take(), {"L": entry})

        assert any(each.startswith(problem) for each in problems), problems

    def test_a_plan_that_shows_nobody_takes_no_subject(self) -> None:
        problems = problems_of(take(people=[]), {"L": {"subjects": [{"name": "Mara"}]}})

        assert problems == ["observed L subjects names 'Mara', and the plan's shows lists none"]

    def test_every_fault_is_named_and_not_only_the_first(self) -> None:
        raw = {"L": {"light": "", "subjects": [{"name": "Ana"}], "props": [{"name": ""}]}}

        assert len(problems_of(take(), raw)) == 3
