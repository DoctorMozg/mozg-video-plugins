"""What the tests of adopting a redrawn take share: the shot, its redraws, a fixed first frame."""

from __future__ import annotations

from collections.abc import Sequence

from fal_adopt_docs import OLD_PLATE, OLD_SHOT, SHOT_FIELDS, plate_call, shot_call
from fal_adopt_fix_docs import FIX1_URL, fix_call, fix_request
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PLATE,
    Call,
    Json,
    clip_from,
    demo_marker,
    parsed,
    plan,
    plate,
    without_absent,
)
from falkit.plan_model import Plan

REDRAW_URLS = {
    "shot-redraw1": "https://v3.fal.media/files/shot-redraw1.mp4",
    "shot-redraw2": "https://v3.fal.media/files/shot-redraw2.mp4",
}
REDRAW_SHAS = {"shot-redraw1": "1" * 64, "shot-redraw2": "2" * 64}
REDRAW_CALLS = {"shot-redraw1": "r1", "shot-redraw2": "r2"}
SENTENCE = "The pier stays empty."
FLAGGED_SHOT = "a figure walks into the frame at two seconds"


def redraw_prompt(number: int) -> str:
    """The prompt of the first redraw, and of the second, which keeps what the first added."""
    return f"{OLD_SHOT}. {SENTENCE}" + (" The camera stays level." if number > 1 else "")


def take_redraw(name: str, *, frame: str = "plate", prompt: str = OLD_SHOT) -> Json:
    """A request that draws the shot again, as `judge redraw` adds it, from the picture `frame`."""
    fields: Json = {**SHOT_FIELDS, "prompt": prompt, "image_urls": [f"@ref:{frame}"]}
    return clip_from(frame, id=name, redraws="shot", input=without_absent(fields))


def plate_redraw(name: str = "plate-redraw1", *, prompt: str = OLD_PLATE) -> Json:
    """A request that draws the plate again; it copies the plate's request, its prompt amended."""
    return plate(id=name, redraws="plate", input={"prompt": f"{prompt}. {SENTENCE}"})


def redrawn_document(
    *redraws: tuple[str, str],
    fixed_plate: bool = False,
    plate_prompt: str = OLD_PLATE,
    shot_prompt: str = OLD_SHOT,
) -> Json:
    """The old plan: a plate (with its fix when asked), the shot, and `(name, frame)` redraws."""
    requests: list[Json] = [plate(input={"prompt": plate_prompt})]
    if fixed_plate:
        requests.append(fix_request("plate-fix1", "plate"))
    shot_fields: Json = {**SHOT_FIELDS, "prompt": shot_prompt, "image_urls": ["@ref:plate"]}
    requests.append(clip_from("plate", input=without_absent(shot_fields)))
    for number, (name, frame) in enumerate(redraws, start=1):
        requests.append(take_redraw(name, frame=frame, prompt=redraw_prompt(number)))
    return plan(*requests)


def redrawn_film(
    *redraws: tuple[str, str],
    fixed_plate: bool = False,
    plate_prompt: str = OLD_PLATE,
    shot_prompt: str = OLD_SHOT,
) -> Plan:
    return parsed(
        redrawn_document(
            *redraws, fixed_plate=fixed_plate, plate_prompt=plate_prompt, shot_prompt=shot_prompt
        )
    )


def redraw_call(name: str = "shot-redraw1", *, link: str = LINK, number: int = 1) -> Call:
    """The call of a redraw of the shot, sent from the picture at `link` under its own marker."""
    payload: Json = {
        "duration": "4",
        "image_urls": [link],
        "prompt": redraw_prompt(number),
        "end_user_id": demo_marker(name, 1),
    }
    return Call(
        REDRAW_CALLS[name],
        FROM_IMAGES,
        payload,
        started=300.0 + number,
        url=REDRAW_URLS[name],
        file_sha256=REDRAW_SHAS[name],
    )


def redrawn_run(
    *names: str, fixed_plate: bool = False, frames: Sequence[str] = ()
) -> tuple[Call, ...]:
    """The calls of the old film: the plate, its fix when asked, the shot, then each redraw."""
    calls = [plate_call()]
    if fixed_plate:
        calls.append(fix_call())
    calls.append(shot_call())
    for number, name in enumerate(names, start=1):
        link = frames[number - 1] if frames else LINK
        calls.append(redraw_call(name, link=link, number=number))
    return tuple(calls)


def plate_redraw_call(*, url: str = "https://v3.fal.media/files/plate-redraw1.png") -> Call:
    """The call of the plate drawn again: the plate's input with the amended prompt."""
    return Call(
        "pr1",
        PLATE,
        {"prompt": f"{OLD_PLATE}. {SENTENCE}"},
        started=250.0,
        url=url,
        file_sha256="3" * 64,
    )


__all__ = [
    "FIX1_URL",
    "FLAGGED_SHOT",
    "REDRAW_CALLS",
    "REDRAW_SHAS",
    "REDRAW_URLS",
    "plate_redraw",
    "plate_redraw_call",
    "redraw_call",
    "redrawn_document",
    "redrawn_film",
    "redrawn_run",
    "take_redraw",
]
