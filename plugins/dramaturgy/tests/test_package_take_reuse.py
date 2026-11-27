"""SHT-052: a shot that shows a window of another take names a shot that makes one."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from dramakit.check_package import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.package_take_reuse import PICTURE_MEMBERS, take_reuse
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from take_docs import PROMPT_FIELDS, reuse_of, windowed

OWNER = windowed(0, 4, take_s=10)

# A value for each member a reuse may not carry, as the contract writes it.
CARRIED: dict[str, object] = {
    "camera": {"size": "wide", "angle": "eye level", "movement": "static"},
    "action": "A gull lands on the rail.",
    "staging": {"camera_side": "a", "subjects": []},
    "start_state": "the rail is empty",
    "end_state": "a gull stands on the rail",
    "causal_beats": ["a gull lands"],
    "characters": ["fisherman"],
    "looks": ["oilskin"],
    "props": ["boat"],
    "speech_ref": "narration_1",
    "continuity_from": "s01",
}


def judged(make_subject: MakeSubject, *shots: dict[str, object]) -> list[Issue]:
    return take_reuse(make_subject({"shots": shots_made(*shots)}))


class TestReusesThatHold:
    def test_a_reuse_of_a_generated_shot_that_makes_its_own_request_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, OWNER, reuse_of("s01", 4, 8)) == []

    def test_several_reuses_of_one_take_with_other_shots_between_them_hold(
        self, make_subject: MakeSubject
    ) -> None:
        shots: tuple[dict[str, object], ...] = (
            OWNER,
            {},
            reuse_of("s01", 4, 6),
            {},
            reuse_of("s01", 8, 10),
        )

        assert judged(make_subject, *shots) == []

    def test_a_reuse_keeps_the_members_that_say_how_it_plays_not_what_it_shows(
        self, make_subject: MakeSubject
    ) -> None:
        shot = reuse_of("s01", 4, 8) | {"transition": "cut", "criticality": "must"}

        assert judged(make_subject, OWNER, shot) == []

    def test_the_members_listed_are_those_that_describe_a_picture(self) -> None:
        assert set(PICTURE_MEMBERS) == set(PROMPT_FIELDS) == set(CARRIED)

    def test_a_package_where_no_shot_reuses_a_take_has_nothing_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: take_reuse(make_subject()))

        assert reason == "no shot of the package takes its take from another shot"


class TestATakeThatCannotBeShown:
    @pytest.mark.parametrize(
        ("shots", "said"),
        [
            pytest.param(
                (OWNER, reuse_of("s77", 0, 4)),
                "Shot s02 names s77 in take_from, which is no shot of the package.",
                id="a shot the package lacks",
            ),
            pytest.param(
                ({}, reuse_of("s02", 0, 4)),
                "Shot s02 names itself in take_from.",
                id="the shot itself",
            ),
            pytest.param(
                (OWNER, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4)),
                "Shot s03 takes its take from s02, which itself takes its take from s01; name "
                "s01 instead.",
                id="a reuse of a reuse",
            ),
            pytest.param(
                ({"origin": "title"}, reuse_of("s01", 0, 4)),
                "Shot s02 takes its take from s01, a title shot, which makes no request.",
                id="a title",
            ),
        ],
    )
    def test_the_shot_is_told_at_take_from_why(
        self, make_subject: MakeSubject, shots: tuple[dict[str, object], ...], said: str
    ) -> None:
        issue = one(judged(make_subject, *shots))

        assert (issue.path.endswith(".take_from"), issue.message, issue.fix_kind) == (
            True,
            said,
            FixKind.CREATIVE,
        )

    def test_a_take_from_footage_is_told_with_the_shot_to_name_instead(
        self, make_subject: MakeSubject
    ) -> None:
        footage = {"origin": "footage", "clip_id": "A001_C003", "in_s": 0, "out_s": 4}

        issue = one(judged(make_subject, footage, reuse_of("s01", 0, 4)))

        assert (issue.path, issue.quote, issue.suggested_fix) == (
            "shots[1].take_from",
            "shots[1].take_from is s01; a shot shows a window of the take of a generated shot "
            "that makes its own request",
            "Name a generated shot that makes its own request in take_from, or take take_from and "
            "the window out of the shot.",
        )

    def test_a_reuse_of_a_reuse_is_told_the_shot_that_makes_the_take(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, OWNER, reuse_of("s01", 0, 4), reuse_of("s02", 0, 4)))

        assert issue.suggested_fix == "Set take_from to s01, the shot whose request makes the take."

    def test_a_shot_that_is_not_generated_is_told_to_drop_take_from(
        self, make_subject: MakeSubject
    ) -> None:
        still = reuse_of("s01", 0, 4) | {"origin": "still"}

        issue = one(judged(make_subject, OWNER, still))

        assert (issue.message, issue.suggested_fix) == (
            "Shot s02 is a still shot, which shows no generated take.",
            "Take take_from out of the shot, since only a generated shot shows a take.",
        )


class TestAReuseThatDescribesAPicture:
    @pytest.mark.parametrize("member", PICTURE_MEMBERS)
    def test_each_member_that_describes_a_picture_is_refused_alone(
        self, make_subject: MakeSubject, member: str
    ) -> None:
        shot = reuse_of("s01", 4, 8) | {member: CARRIED[member]}

        issue = one(judged(make_subject, OWNER, shot))

        assert (issue.path, issue.message) == (
            "shots[1]",
            f"Shot s02 shows a window of the take of s01 and also holds {member}, which describe "
            "a picture the take already has.",
        )

    def test_a_shot_that_holds_several_is_told_once_with_all_of_them_in_the_order_listed(
        self, make_subject: MakeSubject
    ) -> None:
        shot = reuse_of("s01", 4, 8) | {"action": "A gull lands.", "camera": CARRIED["camera"]}

        issue = one(judged(make_subject, OWNER, shot))

        assert (issue.quote, issue.suggested_fix) == (
            "shots[1].take_from is s01 and shots[1] holds camera and action; a shot that shows a "
            "window of another take carries none of them",
            "Take camera and action out of the shot; s01 describes the picture. To describe "
            "another picture, drop take_from and let the shot make its own request.",
        )

    def test_a_list_member_with_nothing_in_it_is_no_description(
        self, make_subject: MakeSubject
    ) -> None:
        shot = reuse_of("s01", 4, 8) | {"characters": [], "causal_beats": []}

        assert judged(make_subject, OWNER, shot) == []

    def test_a_shot_that_makes_its_own_request_keeps_its_picture(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, OWNER, reuse_of("s01", 4, 8), {}) == []


class TestFaultsTogether:
    def test_a_reuse_of_nothing_that_also_describes_a_picture_is_told_both_ways(
        self, make_subject: MakeSubject
    ) -> None:
        shot = reuse_of("s77", 4, 8) | {"action": "A gull lands."}

        assert paths(judged(make_subject, OWNER, shot)) == ["shots[1].take_from", "shots[1]"]

    def test_each_reuse_is_judged_at_its_own_place(self, make_subject: MakeSubject) -> None:
        shots: tuple[dict[str, object], ...] = (
            OWNER,
            reuse_of("s77", 0, 4),
            {},
            reuse_of("s01", 0, 4) | {"props": ["boat"]},
        )

        assert paths(judged(make_subject, *shots)) == ["shots[1].take_from", "shots[3]"]


class TestTheRegistry:
    def test_the_check_is_the_one_the_rule_names(self) -> None:
        assert EVALUATORS["package.take_reuse"] is take_reuse
