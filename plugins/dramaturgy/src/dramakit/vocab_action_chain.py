"""SHT-067: the action of a long take that does not carry it in one direction."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.budget_common import seconds
from dramakit.family_terms import ActionWords
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown, spelling_key

LOG = logging.getLogger(__name__)

# The plugin's craft default, written in the evidence of actions.one_shot; UNTESTED.
LONG_TAKE_S = 4.0
# The words that join one move to the next are ours, UNTESTED. A comma joins none, so
# "stands at the rail, watching the boats" stays one still clause.
_JOINS = re.compile(r"[.!?;]+|\b(?:and|then|before|after|until|while|as|but)\b", re.IGNORECASE)


class _Move(NamedTuple):
    """A listed move as written in a clause, with the span of words it covers there."""

    phrase: str
    start: int
    end: int

    def inside(self, other: _Move) -> bool:
        longer = other.end - other.start > self.end - self.start
        return longer and other.start <= self.start and self.end <= other.end


def known_moves(actions: ActionWords) -> tuple[str, ...]:
    """Every move the action words list once, in the order of their lists."""
    listed = [
        *actions.one_shot,
        *actions.static,
        *(move for pair in actions.opposites for move in pair),
        *actions.take_verbs,
        *(pose.verb for pose in actions.pre_poses),
    ]
    kept: dict[str, str] = {}
    for move in listed:
        kept.setdefault(spelling_key(move), move)
    return tuple(kept.values())


def _found(clause: str, moves: Sequence[str]) -> list[_Move]:
    words = spelling_key(clause).split()
    found = [
        _Move(move, at, at + len(run))
        for move in moves
        if (run := spelling_key(move).split())
        for at in range(len(words) - len(run) + 1)
        if words[at : at + len(run)] == run
    ]
    return sorted(
        (each for each in found if not any(each.inside(other) for other in found)),
        key=lambda each: each.start,
    )


def clause_moves(action: str, moves: Sequence[str]) -> list[list[str]]:
    """The listed moves of each clause of the action, in order; a longer move covers a shorter
    one inside it, so `stands up` is not `stands`. A clause with no listed move is an empty list.
    """
    clauses = [part for part in _JOINS.split(action) if spelling_key(part)]
    return [[each.phrase for each in _found(clause, moves)] for clause in clauses]


def _undone(said: list[str], actions: ActionWords) -> list[str]:
    """The first pair of moves the action holds that undo each other, in the order it says them."""
    keys = [spelling_key(move) for move in said]
    pair = next(
        (pair for pair in actions.opposites if {spelling_key(move) for move in pair} <= set(keys)),
        None,
    )
    return [] if pair is None else sorted(pair, key=lambda move: keys.index(spelling_key(move)))


def _listed(phrase: str, row: Sequence[str]) -> bool:
    return spelling_key(phrase) in {spelling_key(each) for each in row}


def _alone(clauses: list[list[str]], actions: ActionWords) -> str | None:
    """The one quick move of an action that is a single clause holding nothing else listed."""
    if len(clauses) != 1 or len(clauses[0]) != 1:
        return None
    [move] = clauses[0]
    return move if _listed(move, actions.one_shot) else None


def _still(clauses: list[list[str]], actions: ActionWords) -> list[str]:
    # A clause with no listed move may move by a verb nobody listed, so it counts as moving.
    said = [move for clause in clauses for move in clause]
    if not all(clauses) or not all(_listed(move, actions.static) for move in said):
        return []
    return list(dict.fromkeys(said))


def action_chain(subject: Subject) -> list[Issue]:
    """SHT-067: a long take whose action is undone, is one quick move, or is no move at all.
    A generator plays such a take back and forth or freezes it; a chain in one direction fills it.
    """
    actions = subject.catalog.families.actions
    if actions is None:
        raise Unavailable("the family table lists no action words")
    moves = known_moves(actions)
    issues = [
        issue
        for listed in generated_shots(subject.package)
        if listed.shot.asked_s > LONG_TAKE_S
        and (action := listed.shot.action) is not None
        and not is_blank(action)
        for issue in _shot_issues(listed, clause_moves(action, moves), actions)
    ]
    LOG.debug("%d actions of long takes break the one-way chain", len(issues))
    return issues


def _shot_issues(listed: ListedShot, clauses: list[list[str]], actions: ActionWords) -> list[Issue]:
    said = [move for clause in clauses for move in clause]
    issues: list[Issue] = []
    if pair := _undone(said, actions):
        issues.append(_undone_issue(listed, pair))
    if move := _alone(clauses, actions):
        issues.append(_alone_issue(listed, move))
    if still := _still(clauses, actions):
        issues.append(_still_issue(listed, still))
    return issues


def _undone_issue(listed: ListedShot, pair: list[str]) -> Issue:
    first, second = (shown(move) for move in pair)
    return Issue(
        f"{listed.path}.action",
        f"Shot {shown(listed.shot.id)} holds two moves that undo each other ({first} and "
        f"{second}), so its take of {seconds(listed.shot.asked_s)} plays back and forth instead "
        "of in one direction.",
        f"{listed.path}.action holds {first} and {second}",
        FixKind.CREATIVE,
        "Keep the moves of the take in one direction and give the move back to the next shot.",
    )


def _alone_issue(listed: ListedShot, move: str) -> Issue:
    length = seconds(listed.shot.asked_s)
    return Issue(
        f"{listed.path}.action",
        f"Shot {shown(listed.shot.id)} asks for one quick move ({shown(move)}) in a take of "
        f"{length}, so the move ends early and the generator fills the rest by waiting or by "
        "playing the move back.",
        f"{listed.path}.action holds only {shown(move)}; the take is {length}",
        FixKind.CREATIVE,
        "Chain 2 or 3 moves that lead on in one direction across the take, such as a nod, a step "
        f"to the rail and a look out to sea; or ask for a take of {seconds(LONG_TAKE_S)} or less.",
    )


def _still_issue(listed: ListedShot, still: list[str]) -> Issue:
    verbs = and_list([shown(verb) for verb in still])
    return Issue(
        f"{listed.path}.action",
        f"Shot {shown(listed.shot.id)} rests its action on verbs of no move ({verbs}), so its "
        f"take of {seconds(listed.shot.asked_s)} comes out as a still picture.",
        f"{listed.path}.action holds {verbs} and no move",
        FixKind.CREATIVE,
        "Give the take a move that carries through it, such as walking to the rail or turning to "
        "the door, and keep stillness for a shorter take or a held insert.",
    )
