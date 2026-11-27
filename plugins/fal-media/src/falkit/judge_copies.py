"""The question whether a picture copies the reference it was sent, asked only of a request that
sent one."""

from __future__ import annotations

from falkit.judge_shows import Asked
from falkit.plan_model import Step

# The id of the question whether a picture copies a reference it was sent instead of making one.
COPIES_KEY = "copies_reference"
_ASK = "Is the picture a new one, not a copy of a reference picture it was sent?"
_LOOK_FOR = (
    "Open each reference and set it beside the picture. Fail when the picture is a reference "
    "again or nearly so: the same printed lines, lettering, name, border, markings, layout or "
    "crop, cut out or pasted in whole, even with a colour changed. A picture that keeps what the "
    "prompt asked to keep (a face, a garment, a place) and makes the rest new is not a copy. A "
    "fix of this fault never edits the picture, since an edit repeats the copy; the sentence "
    "says what the new picture is, in words that need no reference."
)


def copy_questions(step: Step) -> list[Asked]:
    """One critical question for a picture whose input sends reference pictures; none otherwise."""
    sent = step.input.get("image_urls")
    if step.kind != "image" or not isinstance(sent, list) or not sent:
        return []
    return [Asked(COPIES_KEY, "critical", "artefact", _ASK, _LOOK_FOR)]
