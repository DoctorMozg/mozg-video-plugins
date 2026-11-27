"""The fixes of a plan: an edit names an image request and starts from the picture it made."""

from __future__ import annotations

from fal_plan_docs import Json, clip_from, linked, plan, plan_of, request, shipped_checker
from falkit.plan_fixes import fix_problems
from falkit.plan_loader import parse_plan


def fixing(name: str, target: str, **changes: object) -> Json:
    """An image request that edits the picture of `target`, starting from it as a fix does."""
    return linked(name, target) | {"fixes": target} | changes


def problems_of(*requests: Json) -> tuple[str, ...]:
    return fix_problems(plan_of(*requests))


class TestAFixThatHoldsTogether:
    def test_plans_without_a_fix_have_no_problem(self) -> None:
        assert problems_of(linked("a"), linked("b", "a")) == ()

    def test_an_edit_of_an_image_that_starts_from_it_is_in_order(self) -> None:
        assert problems_of(linked("a"), fixing("a-fix", "a")) == ()

    def test_a_fix_of_a_fix_is_allowed(self) -> None:
        found = problems_of(linked("a"), fixing("a-fix", "a"), fixing("a-fix-2", "a-fix"))

        assert found == ()

    def test_two_fixes_of_one_picture_are_allowed(self) -> None:
        assert problems_of(linked("a"), fixing("one", "a"), fixing("two", "a")) == ()

    def test_a_reference_among_others_counts(self) -> None:
        edit = fixing("a-fix", "a") | {
            "input": {"prompt": "fix", "image_urls": ["@ref:b", "@ref:a"]},
            "depends_on": ["b", "a"],
        }

        assert problems_of(linked("a"), linked("b"), edit) == ()


class TestAFixThatIsBroken:
    def test_a_fix_of_no_request_names_both(self) -> None:
        found = problems_of(linked("a"), linked("b") | {"fixes": "ghost"})

        assert found == ("b: fixes names ghost, but no request has that id",)

    def test_a_fix_of_itself_is_named(self) -> None:
        assert problems_of(linked("a") | {"fixes": "a"}) == ("a: fixes names itself",)

    def test_a_fix_of_a_video_names_what_it_makes(self) -> None:
        found = problems_of(clip_from(), linked("pic", "shot") | {"fixes": "shot"})

        assert found == ("pic: fixes names shot, which makes video, and only an image is fixed",)

    def test_a_fix_that_is_no_image_request_is_named(self) -> None:
        found = problems_of(linked("a"), request(id="clip", fixes="a"))

        assert found == ("clip: fixes is set, but the request makes video; only an image is fixed",)

    def test_an_edit_that_does_not_start_from_the_picture_is_named(self) -> None:
        found = problems_of(linked("a"), linked("a-fix") | {"fixes": "a"})

        assert found == (
            "a-fix: fixes names a, but its input holds no @ref:a; "
            "the edit starts from the picture it repairs",
        )

    def test_a_reference_to_another_picture_is_no_reference_to_the_fixed_one(self) -> None:
        found = problems_of(linked("a"), linked("b"), fixing("b-fix", "b") | {"fixes": "a"})

        assert found == (
            "b-fix: fixes names a, but its input holds no @ref:a; "
            "the edit starts from the picture it repairs",
        )

    def test_each_broken_fix_has_its_own_line_in_file_order(self) -> None:
        found = problems_of(
            linked("a") | {"fixes": "a"},
            linked("b") | {"fixes": "ghost"},
        )

        assert found == (
            "a: fixes names itself",
            "b: fixes names ghost, but no request has that id",
        )


class TestACycleOfFixes:
    def test_two_fixes_of_one_another_form_a_cycle_told_once(self) -> None:
        found = problems_of(fixing("a", "b"), fixing("b", "a"))

        assert found == ("fix cycle: a fixes b, b fixes a",)

    def test_three_fixes_in_a_ring_are_told_once_from_the_first(self) -> None:
        found = problems_of(fixing("a", "c"), fixing("b", "a"), fixing("c", "b"))

        assert found == ("fix cycle: a fixes c, c fixes b, b fixes a",)

    def test_a_fix_that_leads_into_a_cycle_but_is_not_in_it_adds_no_message(self) -> None:
        found = problems_of(fixing("a", "b"), fixing("b", "a"), fixing("c", "a"))

        assert found == ("fix cycle: a fixes b, b fixes a",)

    def test_a_chain_is_no_cycle(self) -> None:
        assert problems_of(linked("a"), fixing("b", "a"), fixing("c", "b")) == ()

    def test_a_broken_fix_is_not_walked_as_a_link_of_a_cycle(self) -> None:
        found = problems_of(fixing("a", "b"), linked("b") | {"fixes": "a"})

        assert found == (
            "b: fixes names a, but its input holds no @ref:a; "
            "the edit starts from the picture it repairs",
        )


class TestTheCheckOfAPlan:
    def test_a_broken_fix_is_a_problem_of_the_plan_and_stops_every_request(self) -> None:
        found = shipped_checker().review(plan_of(linked("a"), linked("b") | {"fixes": "ghost"}))

        expected = ("b: fixes names ghost, but no request has that id",)
        assert found.problems == expected
        assert found.plan_problems == expected

    def test_a_plan_with_a_sound_fix_has_no_problem(self) -> None:
        found = shipped_checker().check(parse_plan(plan(linked("a"), fixing("a-fix", "a"))))

        assert found.problems == ()
