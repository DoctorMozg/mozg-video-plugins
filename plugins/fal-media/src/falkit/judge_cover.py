"""What the judge asks of a cover: where the subject sits against the central 3:4 band, the
title as written, sound faces, and the box the subject fills, for a reader that crops the cover.

The wording is UNTESTED on a model; the band is the crop a 3:4 grid takes from a 9:16 picture.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.judge_shows import Asked
from falkit.plan_model import Step
from falkit.plan_shows import ShownCover
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

SUBJECT_BOX_KEY = "subject_box"
BOX_FIELDS = ("x", "y", "w", "h")
_SLACK = 1e-6


@dataclass(frozen=True)
class SubjectBox:
    """The box the subject fills, as the judge gave it: fractions of the picture's width and
    height, from its top left corner."""

    x: float
    y: float
    w: float
    h: float

    def in_pixels(self, width: int, height: int) -> PixelBox:
        """The box in pixels of a picture `width` by `height`, kept inside its edges."""
        left, top = round(self.x * width), round(self.y * height)
        right, bottom = round((self.x + self.w) * width), round((self.y + self.h) * height)
        return PixelBox(left, top, max(1, right - left), max(1, bottom - top))


@dataclass(frozen=True)
class PixelBox:
    """The subject's box in pixels of the cover file, as the ledger keeps it."""

    x: int
    y: int
    w: int
    h: int

    def as_document(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}


def read_subject_box(
    raw: object, name: str = SUBJECT_BOX_KEY
) -> tuple[SubjectBox | None, list[str]]:
    """The judge's box and every fault in it, said under `name`; all four numbers must lie
    inside the picture."""
    if not isinstance(raw, Mapping):
        return None, [f"{name} must be an object with x, y, w and h, got {quoted(raw)}"]
    problems = [f"{name} has fields nobody reads: {key}" for key in raw if key not in BOX_FIELDS]
    problems += [
        f"{name} needs {field}, a number from 0 to 1"
        for field in BOX_FIELDS
        if not is_number(raw.get(field))
    ]
    if problems:
        return None, problems
    x, y, w, h = (float(raw[field]) for field in BOX_FIELDS)
    if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1):
        problems.append(
            f"{name} is in fractions of the picture: x and y from 0 up to 1, w and h "
            f"above 0 and at most 1, got {quoted(dict(raw))}"
        )
    elif x + w > 1 + _SLACK or y + h > 1 + _SLACK:
        problems.append(f"{name} runs past the edge of the picture: {quoted(dict(raw))}")
    return (None, problems) if problems else (SubjectBox(x, y, w, h), [])


def is_cover(step: Step) -> bool:
    return step.shows is not None and step.shows.cover is not None


def cover_questions(cover: ShownCover) -> list[Asked]:
    """The questions that only a cover is asked, on top of the general ones."""
    asked = [
        Asked(
            "cover_band",
            "major",
            "framing",
            "Is the subject inside the central 3:4 band of the picture, with the top left free "
            "for a title?",
            "The band is the full width and the middle three quarters of the height: the part "
            "a grid of 3:4 pictures crops to. Fail when the head, the main body or the hands "
            "that matter cross the edge of the band, when the picture is not taller than wide, "
            "or when the open space at the top holds the subject or busy detail instead of calm "
            "background where a title can be read.",
        ),
        Asked(
            "cover_faces",
            "major",
            "anatomy",
            "Are the faces and hands sound at the size of a small thumbnail?",
            "Shrink the picture in your mind to the size of a thumbnail. Fail when a face is "
            "smeared, melted or turned away so that nobody could be told apart, when an eye or "
            "a mouth is missing or doubled, or when a hand that shows has a wrong count of "
            "fingers or bends the wrong way. A person who is not in the picture is no fault.",
        ),
    ]
    if cover.title is None:
        asked.append(
            Asked(
                "cover_no_text",
                "major",
                "artefact",
                "Is the picture free of text, letters, logos and watermarks?",
                "Look at the whole picture, signs and clothes included. Fail on any lettering "
                "the picture was not asked for: a title, a caption, a logo, a watermark, or "
                "invented script on a sign that stands out as text.",
            )
        )
    else:
        asked.append(
            Asked(
                "cover_title",
                "major",
                "artefact",
                f"Does the picture carry the title {quoted(cover.title)} and no other text?",
                "Copy the text you see into the evidence, letter by letter, and compare it with "
                f"{quoted(cover.title)}. Fail on a missing, extra, swapped or malformed letter, "
                "a second line, any other lettering, a logo or a watermark, or a title cut by "
                "the edge of the picture. The spelling is the thing that goes wrong most often.",
                evidence_required=True,
            )
        )
    return asked


def box_lines(step: Step) -> list[str]:
    """The block of a cover's sheet that asks for the box the subject fills."""
    if not is_cover(step):
        return []
    return [
        "subject box: where the subject fills the picture, for a reader that crops the cover; "
        f'give it as "{SUBJECT_BOX_KEY}" in the answer, or leave it out',
        "  x and y are the top left corner of the smallest box that holds the head and the body "
        "of the subject, w and h its width and height; all four are fractions of the picture "
        "(0 to 1), counted from its top left corner",
        f'  for example "{SUBJECT_BOX_KEY}": {{"x": 0.12, "y": 0.28, "w": 0.76, "h": 0.5}}',
    ]


def box_document(step: Step) -> dict[str, object] | None:
    return None if not is_cover(step) else {"key": SUBJECT_BOX_KEY, "fields": list(BOX_FIELDS)}
