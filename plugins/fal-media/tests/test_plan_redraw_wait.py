"""Which requests a redraw in the plan answers, so `plan status` stops waiting on them."""

from __future__ import annotations

from fal_plan_docs import parsed, plan, plate
from falkit.plan_redraw_wait import redraw_answered

EDIT = "fal-ai/nano-banana-pro/edit"


def fix_of(target: str, step_id: str) -> dict[str, object]:
    return {
        "id": step_id,
        "kind": "image",
        "endpoint": EDIT,
        "fixes": target,
        "depends_on": [target],
        "input": {"prompt": "repair", "image_urls": [f"@ref:{target}"]},
    }


def redraw_of(root: str, number: int) -> dict[str, object]:
    return plate(id=f"{root}-redraw{number}", input={"prompt": "a pier at dusk"}) | {
        "redraws": root
    }


class TestRedrawAnswered:
    def test_a_redraw_added_after_a_fix_answers_the_fix_and_the_root(self) -> None:
        # `judge redraw --step root-fix1` adds a redraw of the root right after the fix.
        found = redraw_answered(
            parsed(plan(plate(id="root"), fix_of("root", "root-fix1"), redraw_of("root", 1)))
        )

        assert found == {"root", "root-fix1"}

    def test_a_fix_with_no_redraw_after_it_is_not_answered(self) -> None:
        assert redraw_answered(parsed(plan(plate(id="root"), fix_of("root", "root-fix1")))) == set()

    def test_a_later_redraw_answers_the_earlier_one(self) -> None:
        document = plan(plate(id="root"), redraw_of("root", 1), redraw_of("root", 2))

        assert redraw_answered(parsed(document)) == {"root", "root-redraw1"}

    def test_a_fix_of_the_redraw_stands_after_it_and_is_not_answered(self) -> None:
        document = plan(plate(id="root"), redraw_of("root", 1), fix_of("root-redraw1", "root-fix1"))

        assert redraw_answered(parsed(document)) == {"root"}

    def test_another_chain_is_untouched(self) -> None:
        document = plan(plate(id="root"), plate(id="other"), redraw_of("root", 1))

        assert "other" not in redraw_answered(parsed(document))
