"""CAN-002, CAN-005 and CAN-007: the secrets, loops, exits and facts an episode's series delta
records, held to the canon of its series."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import SeriesDelta, StoryTime
from dramakit.package_terms import ExitStatus
from dramakit.series_model import Loop, Secret, SeriesCharacter
from dramakit.series_subject import CanonFacts, moment_text
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

RETCON_FIX = "Keep it out of the episode, or propose a retcon to the owner."


def _delta(subject: Subject) -> SeriesDelta:
    delta = subject.package.series_delta
    return SeriesDelta() if delta is None else delta


def secret_known(subject: Subject) -> list[Issue]:
    """CAN-002: a secret the episode reveals is one of the bible's, and some character knows it
    by the time the episode ends; revealed earlier, the secret is used before anyone has it.
    """
    canon = subject.series
    reveals = _delta(subject).secrets_revealed
    if not reveals:
        raise Unavailable("the episode's series_delta reveals no secret")
    secrets = {each.id: each for each in canon.bible.secrets}
    issues: list[Issue] = []
    for place, reveal in enumerate(reveals):
        path = f"series_delta.secrets_revealed[{place}].secret"
        secret = secrets.get(reveal.secret)
        if secret is None:
            issues.append(_no_such(canon, path, "secret", reveal.secret))
        elif not canon.index.knowers_of(secret.id, canon.end):
            issues.append(_known_by_nobody(canon, path, secret))
    return issues


def _known_by_nobody(canon: CanonFacts, path: str, secret: Secret) -> Issue:
    when = moment_text(canon.end)
    first = min((each.since for each in secret.known_by), default=None)
    learnt = (
        "no character ever knows it"
        if first is None
        else f"the first character learns it at {moment_text(first)}"
    )
    return Issue(
        path,
        f"Episode {canon.episode} reveals the secret {secret.id} by {when}, and in the bible of "
        f"{canon.bible.series_id} nobody knows it yet: {learnt}.",
        f"{path} is {secret.id}; its known_by holds no one as of {when}",
        FixKind.CREATIVE,
        RETCON_FIX,
    )


def loop_windows(subject: Subject) -> list[Issue]:
    """CAN-005: the episode closes only loops that are open as it begins or that it opens itself,
    and closes every open loop whose window ended before it, unless the owner moved the window.
    """
    canon = subject.series
    delta = _delta(subject)
    open_now = {loop.id for loop in canon.index.open_loops(canon.episode)}
    if not open_now and not delta.loops_closed:
        raise Unavailable("no loop is open as the episode begins, and the episode closes none")
    opened_here = {each.loop for each in delta.loops_opened}
    loops = {loop.id: loop for loop in canon.bible.loops}
    issues = [
        _not_open(canon, f"series_delta.loops_closed[{place}].loop", closing.loop, loops)
        for place, closing in enumerate(delta.loops_closed)
        if closing.loop not in open_now and closing.loop not in opened_here
    ]
    closed = {each.loop for each in delta.loops_closed}
    issues.extend(
        _overdue(canon, loop)
        for loop in canon.index.overdue_loops(canon.episode)
        if loop.id not in closed
    )
    return issues


def _not_open(canon: CanonFacts, path: str, loop_id: str, loops: dict[str, Loop]) -> Issue:
    loop = loops.get(loop_id)
    if loop is None:
        return _no_such(canon, path, "loop", loop_id)
    if loop.opened_in >= canon.episode:
        why = f"the bible has it open in episode {loop.opened_in}"
    else:
        why = f"episode {loop.closed_in} closed it already"
    return Issue(
        path,
        f"Episode {canon.episode} closes the loop {loop.id}, which is not open as it begins: "
        f"{why}.",
        f"{path} is {loop.id}; {why}",
        FixKind.CREATIVE,
        "Close a loop that is open, or open it in this episode first.",
    )


def _overdue(canon: CanonFacts, loop: Loop) -> Issue:
    path = "series_delta.loops_closed"
    return Issue(
        path,
        f"The loop {loop.id} ({shown(loop.text)}) should have closed by episode "
        f"{loop.window.last}, and episode {canon.episode} leaves it open.",
        f"{path} does not name {loop.id}; its window is episodes {loop.window.first} to "
        f"{loop.window.last}",
        FixKind.CREATIVE,
        "Close the loop in this episode, or ask the owner to move its window.",
    )


def _no_such(canon: CanonFacts, path: str, kind: str, written: str) -> Issue:
    return Issue(
        path,
        f"Episode {canon.episode} names the {kind} {shown(written)}, which the bible of "
        f"{canon.bible.series_id} does not hold.",
        f"{path} is {shown(written)}; the bible has no {kind} with that id",
        FixKind.MECHANICAL,
        f"Name a {kind} of the bible.",
    )


def flashback_facts(subject: Subject) -> list[Issue]:
    """CAN-007: an episode set before canon that is already told changes none of it: no exit of a
    character the bible shows later, no fact replaced that lies after the episode, and no secret
    learnt by a character the bible has learn it later.
    """
    canon = subject.series
    delta = _delta(subject)
    if not (delta.exits or delta.facts_superseded or delta.secrets_revealed):
        raise Unavailable(
            "the episode's series_delta records no exit, replaced fact or revealed secret"
        )
    return [
        *_late_exits(canon, delta),
        *_late_replacements(canon, delta),
        *_early_learners(canon, delta),
    ]


def _late_exits(canon: CanonFacts, delta: SeriesDelta) -> list[Issue]:
    """Exits of characters the bible holds after the episode; one the episode also brings back
    is answered within it, unless it is a death."""
    returning = {each.subject for each in delta.returns}
    issues: list[Issue] = []
    for place, leaving in enumerate(delta.exits):
        if leaving.status is ExitStatus.EXITED and leaving.subject in returning:
            continue
        character = canon.bible.character(leaving.subject)
        later = None if character is None else _last_seen(canon, character)
        if later is not None and later > canon.end:
            LOG.debug("%s leaves by %s and is seen at %s", leaving.subject, canon.end, later)
            issues.append(_exit_before(canon, place, leaving.status, leaving.subject, later))
    return issues


def _late_replacements(canon: CanonFacts, delta: SeriesDelta) -> list[Issue]:
    facts = canon.bible.facts_by_id
    issues: list[Issue] = []
    for place, replaced in enumerate(delta.facts_superseded):
        fact = facts.get(replaced.fact)
        if fact is not None and fact.story_time > canon.end:
            path = f"series_delta.facts_superseded[{place}].fact"
            issues.append(_replaces_later(canon, path, fact.id, fact.story_time))
    return issues


def _early_learners(canon: CanonFacts, delta: SeriesDelta) -> list[Issue]:
    """Characters told a secret whom the bible has learn it only after the episode."""
    secrets = {each.id: each for each in canon.bible.secrets}
    issues: list[Issue] = []
    for place, reveal in enumerate(delta.secrets_revealed):
        secret = secrets.get(reveal.secret)
        if secret is None:
            continue
        for spot, who in enumerate(reveal.to):
            learns = min((each.since for each in secret.known_by if each.who == who), default=None)
            if learns is not None and learns > canon.end:
                path = f"series_delta.secrets_revealed[{place}].to[{spot}]"
                issues.append(_learns_early(canon, path, who, secret.id, learns))
    return issues


def _last_seen(canon: CanonFacts, character: SeriesCharacter) -> StoryTime | None:
    """The latest moment the bible gives the character: a state, a status mark or a fact that
    holds when it is set."""
    index = canon.index
    moments = [
        *(state.from_story_time for state in character.states),
        *(mark.from_story_time for mark in character.status),
        *(
            fact.story_time
            for fact in index.facts_of(character.id)
            if index.holds(fact.id, fact.story_time)
        ),
    ]
    return max(moments, default=None)


def _exit_before(
    canon: CanonFacts, place: int, status: ExitStatus, who: str, later: StoryTime
) -> Issue:
    path = f"series_delta.exits[{place}]"
    goes = "die" if status is ExitStatus.DEAD else "leave the story"
    return Issue(
        path,
        f"Episode {canon.episode}, set at {moment_text(canon.start)}, has {who} {goes}, and the "
        f"bible of {canon.bible.series_id} holds them later, at {moment_text(later)}.",
        f"{path} is {status.value} for {who}; the bible's last moment of {who} is "
        f"{moment_text(later)}",
        FixKind.CREATIVE,
        RETCON_FIX,
    )


def _replaces_later(canon: CanonFacts, path: str, fact: str, at: StoryTime) -> Issue:
    return Issue(
        path,
        f"Episode {canon.episode}, set at {moment_text(canon.start)}, replaces the fact {fact} "
        f"of {moment_text(at)}, which lies after it; an episode set earlier cannot change it.",
        f"{path} is {fact}, set at {moment_text(at)}",
        FixKind.CREATIVE,
        "Propose a retcon to the owner instead of replacing the fact in this episode.",
    )


def _learns_early(canon: CanonFacts, path: str, who: str, secret: str, at: StoryTime) -> Issue:
    return Issue(
        path,
        f"Episode {canon.episode}, set at {moment_text(canon.start)}, has {who} learn the secret "
        f"{secret}, and the bible has them learn it later, at {moment_text(at)}.",
        f"{path} is {who}; the bible's known_by has {who} since {moment_text(at)}",
        FixKind.CREATIVE,
        RETCON_FIX,
    )
