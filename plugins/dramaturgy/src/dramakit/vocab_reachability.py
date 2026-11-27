"""SHT-069: what a take shows comes into it, and a shot starts where the one before it ended."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from itertools import pairwise
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.shot_list import ListedShot, generated_shots, main_line
from dramakit.subject import Subject
from dramakit.text import is_blank, shown, words

LOG = logging.getLogger(__name__)

# The word lists of this module are ours, UNTESTED. A thing that comes into the picture by itself:
_APPEARS = re.compile(
    r"\b(?:appear(?:s|ed|ing)?|materiali[sz](?:e|es|ed|ing)|(?:pops?|popped|popping) up"
    r"|(?:shows?|showed|showing) up|emerg(?:e|es|ed|ing)|out of nowhere)\b",
    re.IGNORECASE,
)
# Where it comes from, said right after it, as in "appears from behind the boat":
_SOURCE = re.compile(
    r"\s+(?:\w+ly\s+)?(?:from|through|behind|around|round|over|beyond|out of (?!nowhere))\b",
    re.IGNORECASE,
)
# A way in that the take can play, anywhere in the text:
_ENTRANCE = re.compile(
    r"\b(?:enter(?:s|ed|ing)?|(?:walks?|walked|walking|steps?|stepped|stepping|comes?|came|coming"
    r"|runs?|ran|running|flies|flew|flying|drives?|drove|driving|swims?|swam|swimming|climbs?"
    r"|climbed|climbing|rolls?|rolled|rolling) (?:in|into|onto|through|out of)\b"
    r"|into (?:frame|view|shot)\b|lands?\b|landed\b|landing\b|arriv(?:e|es|ed|ing)\b)",
    re.IGNORECASE,
)
# Words of three letters or more that two states share by grammar alone; shorter ones are dropped.
_PLAIN = frozenset(
    {"the", "and", "but", "not", "from", "with", "into", "onto", "over", "under", "are", "was"}
    | {"were", "been", "his", "her", "its", "she", "him", "they", "them", "their", "this", "that"}
    | {"these", "those", "than", "then", "there", "here", "one", "now", "still", "just", "all"}
)


class _Appearance(NamedTuple):
    path: str
    phrase: str


def _unexplained(listed: ListedShot) -> Iterator[_Appearance]:
    """Each text of the take where a thing appears with no source after it and no way in."""
    shot = listed.shot
    texts = [
        (f"{listed.path}.action", shot.action),
        *(
            (f"{listed.path}.causal_beats[{place}]", beat)
            for place, beat in enumerate(shot.causal_beats)
        ),
    ]
    for path, text in texts:
        if text is None or is_blank(text) or _ENTRANCE.search(text):
            continue
        found = _APPEARS.search(text)
        if found and not _SOURCE.match(text, found.end()):
            yield _Appearance(path, found.group(0))


# Two states fit when they share a word that names what is shown: a weak test (0 of 2 fires true,
# 12 packages, 2026-11-19), so it warns only where no such word is shared at all.
def _content(text: str) -> set[str]:
    """The words of a state that name what is shown, a plural read as its singular."""
    kept = (word.casefold() for word in words(text))
    return {word.removesuffix("s") for word in kept if len(word) > 2 and word not in _PLAIN}


def _follows(before: ListedShot, after: ListedShot) -> bool:
    """Whether the take of `after` starts from the picture `before` ends on: it continues that
    shot, or plays next in the same scene with a subject of it.
    """
    first, second = before.shot, after.shot
    if second.continuity_from == first.id:
        return True
    return first.scene_id == second.scene_id and bool(_shown(first) & _shown(second))


def _shown(shot: Shot) -> set[str]:
    staged = set() if shot.staging is None else {each.id for each in shot.staging.subjects}
    return staged | set(shot.characters)


def reachability(subject: Subject) -> list[Issue]:
    """SHT-069: a generated take brings in what appears in it, and starts from the state the shot
    before it ends on. The state check is a word overlap, a weak measure of fit (0 of 2 fires
    true, 2026-11-19).
    """
    package = subject.package
    requests = {listed.position for listed in generated_shots(package)}
    issues = [
        _appearance_issue(listed, found)
        for listed in generated_shots(package)
        for found in _unexplained(listed)
    ]
    line = main_line(package)
    issues.extend(
        issue
        for before, after in pairwise(line)
        if after.position in requests and (issue := _state_issue(before, after)) is not None
    )
    LOG.debug("%d findings of a take that cannot reach what it shows", len(issues))
    return issues


def _state_issue(before: ListedShot, after: ListedShot) -> Issue | None:
    ended, started = before.shot.end_state, after.shot.start_state
    if ended is None or started is None or is_blank(ended) or is_blank(started):
        return None
    if not _follows(before, after) or _content(ended) & _content(started):
        return None
    path = f"{after.path}.start_state"
    return Issue(
        path,
        f"Shot {shown(after.shot.id)} starts from {shown(started)}, which shares no word with "
        f"{shown(ended)}, the end of shot {shown(before.shot.id)} before it, so its take may "
        "start from a state the last one never reached.",
        f"{before.path}.end_state and {path} share no word that names what is shown",
        FixKind.CREATIVE,
        "Write the start state from the end state before it, with the same subjects where that "
        "shot left them, or keep the shot with a reason when time passes at the cut.",
    )


def _appearance_issue(listed: ListedShot, found: _Appearance) -> Issue:
    return Issue(
        found.path,
        f"Shot {shown(listed.shot.id)} has a thing come into the picture in mid-take "
        f"({shown(found.phrase)}) with no way in, so the model pops it into the picture.",
        f"{found.path} holds {shown(found.phrase)} with no source after it and no entrance",
        FixKind.CREATIVE,
        "Bring it in with a move the take can play, such as a gull landing on the rail or a "
        "woman stepping in from the left, or put it in the first frame.",
    )
