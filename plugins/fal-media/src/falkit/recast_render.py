"""How the `falkit recast` command reports the request it wrote."""

from __future__ import annotations

from pathlib import Path

from falkit.estimate_render import Priced, outcome_text
from falkit.media_forms import seconds_text
from falkit.media_look import named
from falkit.recast_plan import RecastRequest
from falkit.text import one_line

# What is known of a recast before one has run, for the person who decides on it.
UNTESTED_NOTE = (
    "UNTESTED: whether the lip-sync and the wardrobe of the take survive the swap is not "
    "measured yet; look at the result before it replaces the take"
)
PHOTO_NOTE = (
    "the photo goes up to fal with the take, and fal's storage is public to anyone who has the "
    "address; consent to upload is given by default"
)
NO_SHOT_NOTE = (
    "the take has no links.shot_id, so the recast carries none, and the manifest bind cannot "
    "tie it to a shot"
)
UPLOAD_PRICE_NOTE = (
    "until the take is uploaded, `falkit plan check` and `falkit estimate` count the 30 s limit "
    "for it; the price above is for its measured length"
)


def long_shot_note(seconds: float, shot_max: float) -> str:
    return (
        f"the take lasts {seconds_text(seconds)} s; fal takes no single shot over "
        f"{seconds_text(shot_max)} s, and falkit cannot see cuts in a file"
    )


def recast_text(
    request: RecastRequest, priced: Priced, landing: Path, written: Path, notes: tuple[str, ...]
) -> str:
    """The request, its price, where the result lands, and the notes that go with it."""
    take = request.take
    lines = [
        f"wrote {named(written)}",
        f"request {request.id}: the face of {one_line(take.step.id)} (try {take.attempt}, "
        f"{seconds_text(take.seconds)} s) replaced by the photo, at {request.resolution}",
        f"  take:  {named(take.file)}",
        f"  photo: {named(request.photo)}",
    ]
    if request.prompt is not None:
        lines.append(f"  prompt: {one_line(request.prompt)}")
    lines += ["price:", *(outcome_text(priced).rstrip("\n").splitlines())]
    lines.append(
        f"the result lands in {named(landing)}, as {request.id}-t<N>.<ext> "
        "(N is the number of the try)"
    )
    lines += [f"note: {one_line(note)}" for note in notes]
    return "\n".join(lines) + "\n"
