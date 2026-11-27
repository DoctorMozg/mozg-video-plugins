"""Plans for the tests of the money kept for the judge: stills, fixes and redraws in a chain."""

from __future__ import annotations

from fal_judge_docs import still, toy_plan
from fal_plan_docs import Json, parsed, plate
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.plan_model import Plan


def plan_of(*requests: Json) -> Plan:
    return parsed(toy_plan(*requests))


def fix_of(target: str, number: int, **changes: object) -> Json:
    """`scene-fix<number>` as `judge fix` writes it, repairing `target`."""
    return (
        plate(
            id=f"scene-fix{number}",
            endpoint=EDIT_ENDPOINT,
            fixes=target,
            depends_on=[target],
            input={"prompt": "repair", "image_urls": [f"@ref:{target}"], "num_images": 1},
        )
        | changes
    )


def redraw_of(root: str, number: int, **changes: object) -> Json:
    """`<root>-redraw<number>` as `judge redraw` writes it: the root again."""
    return (
        still(f"{root}-redraw{number}", input={"prompt": "a pier", "resolution": "1K"})
        | {"redraws": root}
        | changes
    )


def stills(*sizes: str | None) -> list[Json]:
    return [
        still(f"s{n}", input={"prompt": "a pier"} | ({} if size is None else {"resolution": size}))
        for n, size in enumerate(sizes, start=1)
    ]
