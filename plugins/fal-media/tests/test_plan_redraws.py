"""The redraws of a plan: a request draws an earlier image or take again, and is never edited."""

from __future__ import annotations

import pytest
from fal_plan_docs import Json, clip_from, linked, parsed, plan, plan_of, plate, request
from falkit.plan_loader import parse_plan
from falkit.plan_redraws import redraw_cap_notes, redraw_problems


def redrawing(name: str, target: str, **changes: object) -> Json:
    """An image request that draws `target` again from the same prompt."""
    return linked(name) | {"redraws": target} | changes


def take_again(name: str, target: str, **changes: object) -> Json:
    """A video request that draws the take of `target` again."""
    return request(id=name, redraws=target, **changes)


def problems_of(*requests: Json) -> tuple[str, ...]:
    return redraw_problems(plan_of(*requests))


class TestReadingRedraws:
    def test_a_request_that_redraws_nothing_has_none(self) -> None:
        assert parsed(plan(request())).steps[0].redraws is None

    def test_the_id_of_the_redrawn_request_is_kept(self) -> None:
        found = parsed(plan(plate(), plate(id="plate-redraw1", redraws="plate")))

        assert [step.redraws for step in found.steps] == [None, "plate"]

    @pytest.mark.parametrize("version", ["0.1.0", "0.3.0", "0.4.0", "0.5.0"])
    def test_a_plan_of_any_series_that_carries_one_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(plate(redraws="other"), contract_version=version))

        assert found.steps[0].redraws == "other"

    @pytest.mark.parametrize(
        ("redraws", "problem"),
        [
            pytest.param("", "requests[0]/redraws must be a non-empty text, got ''", id="empty"),
            pytest.param(7, "requests[0]/redraws must be a non-empty text, got 7", id="a number"),
            pytest.param(None, "requests[0]/redraws must be a non-empty text, got None", id="null"),
            pytest.param(
                "a b",
                "requests[0]/redraws must start with a letter or digit and hold only letters, "
                "digits, _ . and -, got 'a b'",
                id="a space in the id",
            ),
            pytest.param(
                "x" * 129,
                f"requests[0]/redraws must be at most 128 characters, got '{'x' * 56}...",
                id="an id that is too long",
            ),
        ],
    )
    def test_a_redraws_that_is_no_request_id_is_named_with_its_place(
        self, redraws: object, problem: str
    ) -> None:
        result = parse_plan(plan(request(redraws=redraws)))

        assert result.problems == (problem,)
        assert result.plan is None

    def test_a_request_with_both_fixes_and_redraws_is_refused_as_the_schema_does(self) -> None:
        result = parse_plan(plan(plate(fixes="a", redraws="b")))

        assert result.plan is None
        assert result.problems == (
            "requests[0] has both fixes and redraws; a redraw is never edited, "
            "so a request has the one or the other",
        )


class TestRedrawsThatHoldTogether:
    def test_a_plan_without_a_redraw_has_no_problem(self) -> None:
        assert problems_of(linked("a"), linked("b", "a")) == ()

    def test_a_picture_drawn_again_after_the_first_is_in_order(self) -> None:
        assert problems_of(linked("a"), redrawing("a-redraw1", "a")) == ()

    def test_a_take_drawn_again_after_the_first_is_in_order(self) -> None:
        assert problems_of(request(id="s1"), take_again("s1-redraw1", "s1")) == ()

    def test_two_redraws_of_one_request_are_allowed(self) -> None:
        found = problems_of(linked("a"), redrawing("a-redraw1", "a"), redrawing("a-redraw2", "a"))

        assert found == ()

    def test_a_redraw_of_a_redraw_is_allowed(self) -> None:
        found = problems_of(
            linked("a"), redrawing("a-redraw1", "a"), redrawing("a-redraw2", "a-redraw1")
        )

        assert found == ()


class TestRedrawsThatAreBroken:
    def test_a_redraw_of_no_request_names_both(self) -> None:
        found = problems_of(linked("a"), redrawing("b", "ghost"))

        assert found == ("b: redraws names ghost, but no request has that id",)

    def test_a_redraw_of_itself_is_named(self) -> None:
        assert problems_of(linked("a") | {"redraws": "a"}) == ("a: redraws names itself",)

    def test_a_redraw_that_stands_before_its_target_is_named(self) -> None:
        found = problems_of(redrawing("b", "a"), linked("a"))

        assert found == (
            "b: redraws names a, which comes later in the plan; "
            "a redraw stands after the request it draws again",
        )

    def test_a_take_does_not_redraw_a_picture(self) -> None:
        found = problems_of(linked("a"), take_again("s1", "a"))

        assert found == (
            "s1: redraws names a, which makes image, "
            "and a request that makes video draws only its own kind again",
        )

    def test_a_picture_does_not_redraw_a_take(self) -> None:
        found = problems_of(clip_from(), redrawing("a", "shot"))

        assert found == (
            "a: redraws names shot, which makes video, "
            "and a request that makes image draws only its own kind again",
        )

    def test_a_voice_line_is_not_redrawn(self) -> None:
        voice_again: Json = {
            "id": "line2",
            "kind": "speech",
            "endpoint": "fal-ai/elevenlabs/tts/eleven-v3",
            "input": {"text": "Hello"},
            "redraws": "line1",
        }

        found = problems_of(voice_again)

        assert found == (
            "line2: redraws is set, but the request makes speech; only an image or a take "
            "is redrawn",
        )

    def test_every_broken_redraw_is_listed_in_file_order(self) -> None:
        found = problems_of(
            linked("a") | {"redraws": "a"},
            redrawing("b", "ghost"),
        )

        assert [problem.split(":")[0] for problem in found] == ["a", "b"]


class TestRedrawCapNotes:
    def test_a_chain_within_the_cap_has_no_note(self) -> None:
        found = plan_of(plate(), redrawing("r1", "plate"), redrawing("r2", "plate"))

        assert redraw_cap_notes(found) == ()

    def test_a_chain_over_the_cap_is_named_with_its_count(self) -> None:
        found = plan_of(
            plate(), redrawing("r1", "plate"), redrawing("r2", "r1"), redrawing("restaged", "plate")
        )

        (note,) = redraw_cap_notes(found)

        assert note.startswith("plate: its chain holds 3 redraws, over the cap of 2")

    def test_each_chain_over_the_cap_gets_one_note(self) -> None:
        found = plan_of(
            plate(),
            redrawing("a1", "plate"),
            redrawing("a2", "plate"),
            redrawing("a3", "plate"),
            plate(id="other"),
            redrawing("b1", "other"),
        )

        assert [note.split(":")[0] for note in redraw_cap_notes(found)] == ["plate"]
