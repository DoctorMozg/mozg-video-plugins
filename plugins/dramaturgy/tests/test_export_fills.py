"""A shot that fills a gap: its request says which take it follows and how it opens, and a fill
that cannot work is a problem of the package, not a request."""

from __future__ import annotations

import pytest
from export_docs import (
    Json,
    MakeSubject,
    manifest_of,
    plan_of,
    problem_lines,
    problems_at,
    request,
    section,
)
from frame_docs import ON_FRAME

# Shot s04 follows s03 in scene sc2 and picks up where its take ends.
CONTINUE_S03: Json = {
    "shots[3].fills": {"after": "s03", "kind": "continue", "seconds": 2},
    "shots[3].continuity_from": "s03",
    "shots[3].first_frame_source": "take_end",
}
# The same shot opening on the end of s01 instead, so the film cuts back to the first scene.
CUTBACK_TO_S01: Json = {
    "shots[3].fills": {"after": "s03", "kind": "cutback", "seconds": 2},
    "shots[3].continuity_from": "s01",
    "shots[3].first_frame_source": "take_end",
}


class TestTheRequestOfAFill:
    def test_a_continue_fill_names_the_request_it_follows_and_the_seconds_it_covers(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, CONTINUE_S03)

        assert problem_lines(plan) == []
        assert request(plan, "s04")["fills"] == {"after": "s03", "kind": "continue", "seconds": 2}
        assert request(plan, "s04")["input"]["image_url"].startswith("@frame:s03:")

    def test_a_cutback_fill_opens_on_a_shot_before_its_parent(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, CUTBACK_TO_S01)

        assert problem_lines(plan) == []
        assert request(plan, "s04")["fills"] == {"after": "s03", "kind": "cutback", "seconds": 2}
        assert request(plan, "s04")["input"]["image_url"].startswith("@frame:s01:")

    def test_a_cutback_fill_may_open_on_a_first_frame_asset(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **ON_FRAME,
            "shots[3].fills": {"after": "s03", "kind": "cutback", "seconds": 2},
            "shots[3].first_frame": "frame-1",
        }

        plan = plan_of(make_subject, edits)

        assert problem_lines(plan) == []
        assert request(plan, "s04")["fills"]["kind"] == "cutback"

    def test_a_shot_that_fills_nothing_has_no_fills(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, CONTINUE_S03)

        ids = [each for each in ("s01", "s02", "s03", "s04") if "fills" in request(plan, each)]
        assert ids == ["s04"]

    def test_two_fills_of_one_shot_play_one_after_the_other(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[2].fills": {"after": "s02", "kind": "continue", "seconds": 2},
            "shots[2].transition": "cut",
            "shots[2].continuity_from": "s02",
            "shots[2].first_frame_source": "take_end",
            "shots[3].fills": {"after": "s02", "kind": "cutback", "seconds": 2},
            "shots[3].continuity_from": "s01",
            "shots[3].first_frame_source": "take_end",
        }

        plan = plan_of(make_subject, edits)

        assert problem_lines(plan) == []
        assert [request(plan, each)["fills"]["after"] for each in ("s03", "s04")] == ["s02"] * 2


class TestTheRowOfAFill:
    def rows(self, make_subject: MakeSubject, edits: Json) -> Json:
        manifest = manifest_of(make_subject, edits)
        assert problem_lines(manifest) == []
        return {each["shot_id"]: each for each in section(manifest, "shots")}

    def test_it_names_the_shot_it_fills_after_and_stays_on_the_main_line(
        self, make_subject: MakeSubject
    ) -> None:
        rows = self.rows(make_subject, CONTINUE_S03)

        assert rows["s04"]["fills"] == "s03"
        assert "insert_over" not in rows["s04"]
        assert rows["s04"]["order"] == 4

    def test_a_shot_that_fills_nothing_has_no_such_member(self, make_subject: MakeSubject) -> None:
        rows = self.rows(make_subject, CONTINUE_S03)

        assert [each for each, row in rows.items() if "fills" in row] == ["s04"]


class TestAFillThatCannotWork:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"after": "s99"}, "names s99, which is no shot"),
            ({"after": "s04"}, "names the shot itself"),
            ({"after": "s01"}, "plays right after s01 or after another fill of it"),
            ({"seconds": 5}, "the gap is 5 s, and the shot plays 4 s"),
            ({"seconds": 0}, "the gap is 0 s, and the shot plays 4 s"),
        ],
    )
    def test_the_parent_the_place_and_the_seconds_are_told_at_the_fills_field(
        self, make_subject: MakeSubject, changes: Json, message: str
    ) -> None:
        fills = {"after": "s03", "kind": "continue", "seconds": 2, **changes}
        edits = {**CONTINUE_S03, "shots[3].fills": fills}

        found = problems_at(plan_of(make_subject, edits), "shots[3].fills")

        assert any(message in line for line in found), found

    def test_a_continue_fill_has_to_open_on_the_take_of_its_parent(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[3].fills": {"after": "s03", "kind": "continue", "seconds": 2}}

        found = problems_at(plan_of(make_subject, edits), "shots[3].fills.kind")

        assert len(found) == 1
        assert "set continuity_from to s03 and first_frame_source to take_end" in found[0]

    def test_a_cutback_fill_may_not_open_on_its_parent_or_on_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        on_parent = {**CONTINUE_S03, "shots[3].fills": CUTBACK_TO_S01["shots[3].fills"]}
        on_nothing = {"shots[3].fills": CUTBACK_TO_S01["shots[3].fills"]}

        for edits in (on_parent, on_nothing):
            found = problems_at(plan_of(make_subject, edits), "shots[3].fills.kind")
            assert len(found) == 1
            assert "a cutback fill opens on a picture of a shot before s03" in found[0]

    def test_a_fill_after_a_fill_is_refused(self, make_subject: MakeSubject) -> None:
        edits = {
            **CONTINUE_S03,
            "shots[2].fills": {"after": "s02", "kind": "continue", "seconds": 2},
            "shots[2].transition": "cut",
            "shots[2].continuity_from": "s02",
            "shots[2].first_frame_source": "take_end",
        }

        found = problems_at(plan_of(make_subject, edits), "shots[3].fills.after")

        assert len(found) == 1
        assert "names s03, which is no generated shot of the main line" in found[0]

    def test_a_shot_that_reuses_a_take_cannot_fill_a_gap(self, make_subject: MakeSubject) -> None:
        edits = {
            "shots[1].take_from": "s01",
            "shots[1].in_s": 0,
            "shots[1].out_s": 2,
            "shots[1].fills": {"after": "s01", "kind": "continue", "seconds": 2},
        }

        found = problems_at(plan_of(make_subject, edits), "shots[1].fills")

        assert len(found) == 1
        assert "s02 is a reuse of another take" in found[0]
