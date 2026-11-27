"""Two critical questions no shared one covers: what a mirror or glass may hold, and a frame the
prompt keeps clear. A figure inside a mirror passed every question, and a head that came into a
clear frame failed only a minor one."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence

from falkit.judge_shows import Asked
from falkit.plan_model import Premise
from falkit.plan_shows import RequestShows
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)

REFLECTION_KEY = "reflection"
OWN_REFLECTION_KEY = "reflection_of"
STAYS_CLEAR_KEY = "stays_clear"
_GLASS = re.compile(r"\b(?:mirror|mirrors|mirrored|glass)\b", re.IGNORECASE)
# As in "no head, shoulder or body comes into the frame", "nobody enters", "the frame stays empty".
_CLEAR = re.compile(
    r"\b(?:no one|no-one|nobody|no (?:other )?(?:person|people|figure|head|body|hand)s?)\b"
    r"[^.;:!?]{0,60}?\b(?:enters?|comes? into|walks? into|steps? into|appears?)\b"
    r"|\b(?:frame|shot|view)\s+(?:stays|remains|is kept|keeps)\s+(?:clear|empty)\b"
    # As in "her head and her shoulders stay out of the frame".
    r"|\b(?:head|shoulders?|body|face|hands?|arms?|figure|person)\b[^.;:!?]{0,60}?"
    r"\bstays?\s+(?:out of|outside)\s+(?:the\s+)?(?:frame|shot|view)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+")
_REFLECTION_LOOK = (
    "Find every mirror, glass pane and glass wall in view. A figure in one must copy a person or "
    "a thing that stands in front of it: the same clothes and pose, turned left for right, moving "
    "with them. Fail on a figure inside the glass that copies nobody in front of it, on a "
    "reflection that moves on its own or wears or holds something else, and on a person close in "
    "front of a mirror with no reflection where the angle clearly shows one. A figure seen "
    "through clear glass, standing behind it, is not inside it. Fail too on a person who stands "
    "in front of the glass and is drawn inside it, in a space behind the pane, instead of "
    "reflected on its face; the pane then reads as an opening, not a surface."
)


def _names_glass(shows: RequestShows) -> bool:
    place = shows.place
    said = [] if place is None else [place.name, place.spec or ""]
    said += [prop.name for prop in shows.props or ()]
    return any(_GLASS.search(text) for text in said)


def reflection_questions(
    shows: RequestShows | None, premise: Sequence[Premise] = ()
) -> list[Asked]:
    """The reflection question, where the shows name a mirror or glass, a person is meant to be
    seen in one, or the premise is a reflection; none elsewhere."""
    if shows is not None and not isinstance(shows, RequestShows):
        raise ValueError(f"shows must be RequestShows or None, got {quoted(shows)}")
    seen_in = [] if shows is None else [p for p in shows.people or () if p.seen_in is not None]
    on_purpose = "reflection" in premise
    if not (on_purpose or seen_in or (shows is not None and _names_glass(shows))):
        return []
    look = _REFLECTION_LOOK + "".join(
        f" {person.name} is meant to be seen in {person.seen_in} and has a question of their own: "
        "judge everyone else here."
        for person in seen_in
    )
    if on_purpose:
        look += (
            " The shot's premise puts a figure in the glass on purpose: the one the prompt places "
            "inside it, with nobody in front, is no fault. Judge everyone else as above: a person "
            "the prompt stands in front of the glass must show on its face as a reflection, never "
            "inside it, and a reflection that breaks up or smears is a fault."
        )
    LOG.debug("a reflection question, %d person(s) meant to be in the glass", len(seen_in))
    ask = (
        "Does each mirror and glass in view show only what stands in front of it, with nobody "
        "inside it?"
    )
    return [
        Asked(REFLECTION_KEY, "critical", "artefact", ask, look),
        *(_own_question(person.name, str(person.seen_in)) for person in seen_in),
    ]


def _own_question(name: str, glass: str) -> Asked:
    """The question of one person the plan means to show in a glass: only their figure there."""
    ask = (
        f"Is {name} seen in {glass} only as a reflection of {name} standing in front of it, and "
        f"nowhere inside it as a person? With nobody in front: is the figure inside it {name}, "
        "and nobody else?"
    )
    look = (
        f"Find {name} in front of {glass}, then look in the glass. Pass only when the figure "
        f"there copies {name}: the same clothes and pose, turned left for right, moving with "
        "them, drawn on the face of the glass. Fail when a figure of "
        f"{name} stands inside the glass, in a space behind the pane, as a person; when the "
        "figure moves on its own or wears or holds something else; or when it breaks up, "
        f"smears or tears. Judge {name} only: any other figure or glass belongs to the question "
        f"{REFLECTION_KEY}. When {name} stands in front of the glass nowhere in the picture, the "
        f"plan puts {name} inside it: do not answer unverified. Pass when the figure seen in the "
        f"glass is {name}, in the planned clothes and build, with nobody else in it, and fail on "
        "any person who stands inside the glass and should not be there, and on a figure that "
        "wears or holds something else than planned, breaks up or smears."
    )
    return Asked(f"{OWN_REFLECTION_KEY}:{name}", "critical", "artefact", ask, look)


def clear_clause(prompt: str | None) -> str | None:
    """The sentence of the prompt that keeps the frame clear of people; None when none does."""
    if prompt is None:
        return None
    if not isinstance(prompt, str):
        raise ValueError(f"prompt must be a text or None, got {quoted(prompt)}")
    for sentence in _SENTENCE.split(prompt):
        if _CLEAR.search(sentence):
            return one_line(sentence).rstrip(".;!? ")
    return None


def stays_clear_questions(prompt: str | None) -> list[Asked]:
    """The question of a take whose prompt keeps the frame clear of people; none elsewhere."""
    clause = clear_clause(prompt)
    if clause is None:
        return []
    LOG.debug("a stays-clear question from %s", quoted(clause))
    return [
        Asked(
            STAYS_CLEAR_KEY,
            "critical",
            "extra_person",
            f'Does the frame stay clear as the prompt says: "{clause}"?',
            "Look at every cell, the edges of the frame and the background included. Fail on any "
            "person, or any head, shoulder, hand or body, that comes into the part of the frame "
            "the prompt keeps clear, even for one cell, and name the cells where it shows. The "
            "people the prompt places in the frame are no fault while they stay where it puts "
            "them.",
            timed=True,
        )
    ]
