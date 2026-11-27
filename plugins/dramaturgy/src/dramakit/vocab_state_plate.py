"""CHR-031: the brief of a state plate says the change as what is there now."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import states_started
from dramakit.ledger_text import holds_run, words_of
from dramakit.package import StateChanges, StateStarted
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The plugin's own short list of ways to word a change as an absence. UNTESTED against a corpus.
_ABSENCE = re.compile(r"\b(?:without|no longer|minus|missing|lacking|stripped of)\b", re.IGNORECASE)


def state_plate_brief(subject: Subject) -> list[Issue]:
    """CHR-031: a brief that words the change of its state as an absence (`without the hat`) draws
    what is missing, and one that does not say the change draws the old figure again.
    """
    package = subject.package
    started = [each for each in states_started(package) if each.plate is not None]
    if not started:
        raise Unavailable("the episode starts no state with a plate")
    issues: list[Issue] = []
    for state in started:
        position, asset = next(
            ((place, each) for place, each in enumerate(package.assets) if each.id == state.plate),
            (None, None),
        )
        if asset is None or position is None or not asset.brief:
            continue
        path = f"assets[{position}].brief"
        absence = _ABSENCE.search(asset.brief)
        if absence is not None:
            issues.append(_absent(path, state, absence.group(0), asset.brief))
        elif not _says_change(asset.brief, state.changes):
            issues.append(_silent(path, state, asset.brief))
    LOG.debug("%d of %d state plates word their change badly", len(issues), len(started))
    return issues


def _says_change(brief: str, changes: StateChanges | None) -> bool:
    if changes is None:
        return True
    written = words_of(brief)
    texts = [changes.outfit, changes.hair, changes.base_expression, changes.build]
    texts += [changes.marks, changes.condition]
    wanted = [words_of(text) for text in texts if text]
    return not wanted or any(holds_run(written, run) for run in wanted if run)


def _absent(path: str, state: StateStarted, absence: str, brief: str) -> Issue:
    return Issue(
        path,
        f"The brief of the plate of the state {shown(state.state)} words the change as an absence "
        f"({shown(absence)}), so the generator is told what to leave out, not what is there.",
        f"{path} is {shown(brief)}",
        FixKind.CREATIVE,
        "Write what is there now, as the state's changes say it, and repeat the anchors the "
        "state leaves alone; the edit of the parent plate carries the rest.",
    )


def _silent(path: str, state: StateStarted, brief: str) -> Issue:
    return Issue(
        path,
        f"The brief of the plate of the state {shown(state.state)} does not say the change of "
        "the state, so the edit would draw the parent plate again.",
        f"{path} is {shown(brief)}; none of the words of the state's changes stand in it",
        FixKind.CREATIVE,
        "Write the change in the words of series_delta.states_started[].changes, word for word.",
    )
