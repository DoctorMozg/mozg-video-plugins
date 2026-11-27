"""SHT-020: what the action of a generated shot asks for that generators fail at."""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown
from dramakit.vocab_shared import ShotText, shot_texts

# The word lists are ours, made from the categories of design 2.4; no vendor publishes one.
_APOSTROPHE = r"['\N{RIGHT SINGLE QUOTATION MARK}]"
_NOT = rf"(?:\s+not|n{_APOSTROPHE}t)"
_GERUND_AHEAD = r"(?=\s+(?:\w+ly\s+)?\w+ing\b)"
_ADVERB = r"(?:(?:\w+ly|very|so|too|quite|rather|really)\s+)?"
_NEGATED = re.compile(
    rf"\b(?:(?:do|does|did|will|would|could|should|must|may|might|shall){_NOT}"
    rf"|won{_APOSTROPHE}t|can{_APOSTROPHE}t|cannot|(?:has|have|had){_NOT}"
    rf"|(?:is|are|was|were){_NOT}{_GERUND_AHEAD}"
    rf"|never|no\s+longer|(?:refus|fail)(?:e|es|ed|ing|s)?\s+to|without{_GERUND_AHEAD})"
    r"\s+\w+",
    re.IGNORECASE,
)
# Negated camera phrases hold as well as the positive ones, so a clause about the camera is spared.
_CAMERA = re.compile(r"\b(?:camera|lens|zoom|dolly|handheld|framing)\b", re.IGNORECASE)
_CLAUSES = re.compile(r"[,;:.!?\n]")
_MENTAL = (
    r"think(?:s|ing)?|thought|wonder(?:s|ed|ing)?|realis(?:e|es|ed|ing)|realiz(?:e|es|ed|ing)"
    r"|remember(?:s|ed|ing)?|recall(?:s|ed|ing)?|decid(?:e|es|ed|ing)|knows?|knew"
    r"|understand(?:s|ing)?|understood|believ(?:e|es|ed|ing)|hop(?:e|es|ed|ing)|wish(?:es|ed|ing)?"
    r"|imagin(?:e|es|ed|ing)|suspect(?:s|ed|ing)?|doubt(?:s|ed|ing)?|worr(?:y|ies|ied|ying)"
)
_FEELING = (
    r"nervous|anxious|sad|happy|afraid|scared|guilty|lonely|hopeful|relieved|jealous|proud"
    r"|ashamed|confident|uneasy|tense|melancholy|nostalgic|angry|excited|bored|worried|desperate"
)
_LINKING = r"(?:is|are|was|were|feels?|feeling|seems?|becomes?)"
_INVISIBLE = re.compile(
    rf"\b(?:{_MENTAL})\b|\b{_LINKING}\s+{_ADVERB}(?:{_FEELING})\b", re.IGNORECASE
)
_INTERCEPTING = re.compile(
    r"\bintercept\w*|\bmid-?air\b|\bmid-?flight\b|\bout of the air\b|\bsplit[- ]second\b"
    r"|\b(?:at )?the exact moment\b|\bjust in time\b|\bjuggl\w*"
    r"|\b(?:catch(?:es|ing)?|caught) (?:the )?(?:thrown|tossed|falling|flying)\b",
    re.IGNORECASE,
)
# A strike that breaks something, with a spin, in a far size: the strike lands short of what it
# breaks. Matched in 5 shots of one package, 4 of whose takes failed so (UNTESTED as a rule).
STRIKE_WORDS = re.compile(
    r"\b(?:swing|swings|swinging|swung|strike|strikes|striking|struck|hit|hits|hitting"
    r"|smash(?:es|ed|ing)?|punch(?:es|ed|ing)?|kick(?:s|ed|ing)?|slam(?:s|med|ming)?)\b",
    re.IGNORECASE,
)
BREAK_WORDS = re.compile(
    r"\b(?:burst(?:s|ing)?|shatter(?:s|ed|ing)?|crack(?:s|ed|ing)?|break(?:s|ing)?|broke|broken"
    r"|splinter(?:s|ed|ing)?|explod(?:e|es|ed|ing))\b",
    re.IGNORECASE,
)
_SPIN = re.compile(r"\b(?:spin|spins|spinning|spun|pivot(?:s|ed|ing)?|twirl(?:s|ed|ing)?)\b", re.I)
_FAR_SIZES = frozenset({"wide", "extreme wide"})
_MONTAGE = re.compile(
    r"\b(?:rapid|quick|fast|flash|staccato)[- ](?:cuts?|cutting|edits?|editing|montage)\b"
    r"|\bmontage\b|\b(?:cuts?|cutting)\s+(?:rapidly|quickly)\b",
    re.IGNORECASE,
)
_HAND_VERBS = """
    pick grab take place put pour open fold tie untie unscrew wipe turn twist lift lower cut
    insert remove flip stir chop slice shuffle unlock unload tear wrap
"""
_IRREGULAR = {
    "took": "take",
    "taken": "take",
    "tore": "tear",
    "torn": "tear",
    "tying": "tie",
    "untying": "untie",
}
_MIN_STEPS = 3
_SENTENCES = re.compile(r"(?<=[.!?])\s+|[;\n]")
_WORDS = re.compile(r"[a-z]+", re.IGNORECASE)
# Signs and spoken words are not actions, whatever they say.
_QUOTED = re.compile(
    r"\"[^\"]*\"|\N{LEFT DOUBLE QUOTATION MARK}[^\N{RIGHT DOUBLE QUOTATION MARK}]*"
    r"\N{RIGHT DOUBLE QUOTATION MARK}"
)


class _Category(NamedTuple):
    what: str
    fix: str
    find: Callable[[str], str | None]


def _forms(verb: str) -> list[str]:
    """The ways a verb is written, with a few forms nobody writes, which do no harm."""
    last = verb[-1]
    return [
        verb,
        f"{verb}s",
        f"{verb}d",
        f"{verb}ed",
        f"{verb.removesuffix('e')}ing",
        f"{verb}{last}ed",
        f"{verb}{last}ing",
    ]


_VERB_OF = {
    **{form: verb for verb in _HAND_VERBS.split() for form in _forms(verb)},
    **_IRREGULAR,
}


def _first(pattern: re.Pattern[str], text: str) -> str | None:
    found = pattern.search(text)
    return found.group(0) if found else None


def _negated(text: str) -> str | None:
    clauses = (clause for clause in _CLAUSES.split(text) if not _CAMERA.search(clause))
    return next(filter(None, (_first(_NEGATED, clause) for clause in clauses)), None)


def _strike_with_spin(text: str) -> str | None:
    """The strike, the break and the spin, when the text holds all three."""
    found = [_first(pattern, text) for pattern in (STRIKE_WORDS, BREAK_WORDS, _SPIN)]
    return ", ".join(word for word in found if word) if all(found) else None


def _choreography(text: str) -> str | None:
    for sentence in _SENTENCES.split(text):
        words = (word.casefold() for word in _WORDS.findall(sentence))
        steps = dict.fromkeys(_VERB_OF[word] for word in words if word in _VERB_OF)
        if len(steps) >= _MIN_STEPS:
            return ", ".join(steps)
    return None


_CATEGORIES = (
    _Category(
        "a negated action",
        "Say what the character does instead, as an action someone could mime at once.",
        _negated,
    ),
    _Category(
        "an invisible state",
        "Show it through something the camera can see: a posture, a glance or a gesture.",
        partial(_first, _INVISIBLE),
    ),
    _Category(
        "a precise interception",
        "Use a common whole-body action in its place, such as reaching, stepping or turning.",
        partial(_first, _INTERCEPTING),
    ),
    _Category(
        "hand work in many steps",
        "Keep one or two visible hand steps in the shot and give the rest to other shots.",
        _choreography,
    ),
    _Category(
        "a rapid-cut montage inside one clip",
        "Keep one continuous action in the clip and put the cuts between separate shots.",
        partial(_first, _MONTAGE),
    ),
)


# Only a far size: the same words at medium size drew no failure in that package.
_STRIKE_IN_A_WIDE_TAKE = _Category(
    "a spin into a strike that breaks something, in a wide take",
    "End the shot at the top of the backswing and put the contact in a close insert, or stage the "
    "strike at medium size with a sentence on where it meets its target; a spin goes before the "
    "wind-up or after the impact.",
    _strike_with_spin,
)


def _issue(listed: ListedShot, part: ShotText, category: _Category, phrase: str) -> Issue:
    return Issue(
        part.path,
        f"Shot {shown(listed.shot.id)} asks for {category.what} ({shown(phrase)}), "
        "and generators fail at it.",
        f"{part.path} holds {shown(phrase)}, which is {category.what}",
        FixKind.CREATIVE,
        category.fix,
    )


def generability(subject: Subject) -> list[Issue]:
    issues = []
    for listed in generated_shots(subject.package):
        camera = listed.shot.camera
        far = camera is not None and camera.size in _FAR_SIZES
        categories = (*_CATEGORIES, _STRIKE_IN_A_WIDE_TAKE) if far else _CATEGORIES
        for part in shot_texts(listed):
            text = _QUOTED.sub(" ", part.text)
            for category in categories:
                phrase = category.find(text)
                if phrase:
                    issues.append(_issue(listed, part, category, phrase))
    return issues
