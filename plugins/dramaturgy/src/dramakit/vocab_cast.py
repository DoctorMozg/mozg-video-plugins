"""CHR-001 to CHR-005 and CHR-034: the cast is declared, spelled one way, and described well enough
to draw, and no identity description outgrows a prompt.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import fields
from difflib import get_close_matches
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Kind
from dramakit.package import Character, IdentityAnchors, Package
from dramakit.package_staged import is_written
from dramakit.package_terms import Origin
from dramakit.shot_list import listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, is_blank, shown, words

# Two names this alike are taken for one name spelled twice (nicknames and typos both).
_SIMILAR = 0.75
# CHR-002 asks for these five; `build` is optional, but any anchor at all marks a drawn character.
_ANCHORS = ("sex", "age_range", "hair", "outfit", "base_expression")
_ANY_ANCHOR = tuple(anchor.name for anchor in fields(IdentityAnchors))
# CHR-034: the words of one character's anchors that two or three people in a take can carry
# inside its 250 words; the plugin's choice from the anchors of eight bibles, UNTESTED as a limit.
ANCHOR_WORD_BUDGET = 40

# Only shots drawn from the character record count; footage shows the real person.
_DRAWN = (Origin.GENERATED, Origin.STILL)
_FOOTAGE_NOTE = "a character seen only in footage is not held to this"
NO_DRAWN_CHARACTER = (
    "no declared character is placed in a generated or still shot or has an identity anchor"
)
_SHOTS_SHOWN = 4


def name_key(text: str) -> str:
    """A name as the checks compare it: case, separators and a leading `the` do not count."""
    parts = words(folded(text))
    return " ".join(parts[1:] if parts[:1] == ["the"] and len(parts) > 1 else parts)


def _shot_list(ids: Sequence[str]) -> str:
    listed = ", ".join(shown(each) for each in ids[:_SHOTS_SHOWN])
    more = len(ids) - _SHOTS_SHOWN
    return listed if more <= 0 else f"{listed} and {more} more"


class _Reference(NamedTuple):
    """A name written in the package or the script, and what writes it."""

    path: str
    written: str
    lead: str
    is_id: bool


class _Cast:
    """The declared characters, and how a written name finds its character."""

    def __init__(self, characters: Sequence[Character]) -> None:
        self._ids = {character.id for character in characters}
        # Both the id and the name of a character lead to it.
        self._by_key: dict[str, Character] = {}
        for character in characters:
            for text in (character.id, character.name):
                self._by_key.setdefault(name_key(text), character)

    def declares(self, reference: _Reference) -> bool:
        if reference.is_id:
            return reference.written in self._ids
        return name_key(reference.written) in self._by_key

    def nearest(self, written: str) -> Character | None:
        """The character whose id or name the text is, or nearly is, spelled like."""
        close = get_close_matches(name_key(written), self._by_key, n=1, cutoff=_SIMILAR)
        return self._by_key[close[0]] if close else None


def _cues(subject: Subject) -> Iterator[_Reference]:
    """Each spelling of a speaker's cue once, where the script first writes it."""
    seen: set[str] = set()
    for element in subject.script.elements:
        if element.kind is Kind.CHARACTER and folded(element.text) not in seen:
            seen.add(folded(element.text))
            yield _Reference(
                subject.script.where(element.line), element.text, "The script gives lines to", False
            )


def _references(subject: Subject) -> Iterator[_Reference]:
    package = subject.package
    for listed in listed_shots(package):
        for place, character_id in enumerate(listed.shot.characters):
            yield _Reference(
                f"{listed.path}.characters[{place}]",
                character_id,
                f"Shot {shown(listed.shot.id)} places",
                True,
            )
    # The lines come after the shots, so the shots are judged before the audio stage writes them.
    for position, line in enumerate(package.narration if is_written(package, "narration") else ()):
        if line.speaker_ref is not None:
            yield _Reference(
                f"narration[{position}].speaker_ref",
                line.speaker_ref,
                f"Narration line {shown(line.id)} is spoken by",
                True,
            )
    # A package that keeps no cast has a narrator that is only a voice, so its cues are free.
    if package.characters:
        yield from _cues(subject)


def _unresolved(subject: Subject) -> list[tuple[_Reference, Character | None]]:
    """The references to nobody declared, each with the character it is nearly spelled like."""
    references = list(_references(subject))
    if not references:
        raise Unavailable(
            "no shot, narration line or speaker cue of the package refers to a character"
        )
    cast = _Cast(subject.package.characters)
    return [
        (reference, cast.nearest(reference.written))
        for reference in references
        if not cast.declares(reference)
    ]


def characters_exist(subject: Subject) -> list[Issue]:
    return [
        Issue(
            reference.path,
            f"{reference.lead} {shown(reference.written)}, who is not in the character list.",
            f"{reference.path} is {shown(reference.written)}, and no entry of characters[] "
            "has that id or name",
            FixKind.CREATIVE,
            "Declare the character in characters[], or name one that is declared.",
        )
        for reference, nearest in _unresolved(subject)
        if nearest is None
    ]


def _correction(reference: _Reference, character: Character) -> tuple[FixKind, str]:
    if not reference.is_id:
        return FixKind.CREATIVE, (
            f"Write the cue as the character list spells the name, {shown(character.name)}, "
            "or correct the character list."
        )
    # A difference of case, separators or a leading `the` alone has one possible correction.
    same_name = name_key(reference.written) in (name_key(character.id), name_key(character.name))
    kind = FixKind.MECHANICAL if same_name else FixKind.CREATIVE
    return kind, f"Write {shown(character.id)}, the id of {shown(character.name)}."


def _misspelt(reference: _Reference, character: Character) -> Issue:
    kind, fix = _correction(reference, character)
    return Issue(
        reference.path,
        f"{reference.lead} {shown(reference.written)}, but the character list spells the name "
        f"{shown(character.name)} (id {shown(character.id)}).",
        f"{reference.path} is {shown(reference.written)}, which is no id or name of characters[] "
        f"and is spelled like {shown(character.name)}",
        kind,
        fix,
    )


def names_identical(subject: Subject) -> list[Issue]:
    return [
        _misspelt(reference, nearest)
        for reference, nearest in _unresolved(subject)
        if nearest is not None
    ]


class _Drawn(NamedTuple):
    position: int
    character: Character
    shot_ids: tuple[str, ...]


def _in_shots(package: Package) -> dict[str, list[str]]:
    """The generated or still shots that place each character, once the shots are written."""
    in_shots: dict[str, list[str]] = {}
    if not is_written(package, "shots"):
        return in_shots
    for listed in listed_shots(package, *_DRAWN):
        for character_id in listed.shot.characters:
            in_shots.setdefault(character_id, []).append(listed.shot.id)
    return in_shots


def _has_anchor(character: Character) -> bool:
    anchors = character.identity_anchors
    return anchors is not None and any(not is_blank(getattr(anchors, name)) for name in _ANY_ANCHOR)


def _drawn(package: Package) -> list[_Drawn]:
    """The declared characters that a generated or still shot places or that have an identity
    anchor, which says the character is to be drawn before any shot places it.
    """
    in_shots = _in_shots(package)
    drawn = [
        _Drawn(position, character, tuple(in_shots.get(character.id, ())))
        for position, character in enumerate(package.characters)
        if character.id in in_shots or _has_anchor(character)
    ]
    if not drawn:
        raise Unavailable(NO_DRAWN_CHARACTER)
    return drawn


def _missing_anchors(character: Character) -> list[str]:
    anchors = character.identity_anchors
    return [name for name in _ANCHORS if anchors is None or is_blank(getattr(anchors, name))]


def _held_because(drawn: _Drawn) -> str:
    if drawn.shot_ids:
        return f"the check holds characters placed in generated or still shots ({_FOOTAGE_NOTE})"
    return "the character has identity anchors, so it is meant to be drawn"


def _anchor_issue(drawn: _Drawn, missing: list[str]) -> Issue:
    place = f"characters[{drawn.position}].identity_anchors"
    verb = "is" if len(missing) == 1 else "are"
    who, lacking = shown(drawn.character.id), ", ".join(missing)
    message = (
        f"Character {who}, placed in shots {_shot_list(drawn.shot_ids)}, "
        f"lacks identity anchors: {lacking}."
        if drawn.shot_ids
        else f"Character {who} has some identity anchors and lacks: {lacking}."
    )
    return Issue(
        place,
        message,
        f"{place} must hold {', '.join(_ANCHORS)}, and {lacking} {verb} empty; "
        f"{_held_because(drawn)}",
        FixKind.CREATIVE,
        "Fill every anchor, so the character looks the same in each generated shot.",
    )


def _anchor_word_count(character: Character) -> int:
    anchors = character.identity_anchors
    if anchors is None:
        return 0
    return sum(len(str(getattr(anchors, name) or "").split()) for name in _ANY_ANCHOR)


def _long_anchor_issue(drawn: _Drawn, count: int) -> Issue:
    place = f"characters[{drawn.position}].identity_anchors"
    who = shown(drawn.character.id)
    return Issue(
        place,
        f"Character {who} has {count} words of identity anchors, over the {ANCHOR_WORD_BUDGET} "
        "that a take of two or three people can carry.",
        f"{place} holds {count} words; every take that shows the character repeats them whole",
        FixKind.CREATIVE,
        "Keep only what the camera must hold identical (face, hair, build, clothes, one "
        "distinctive mark) and move the rest to the prose of the bible.",
    )


def _hook_issue(drawn: _Drawn) -> Issue:
    place = f"characters[{drawn.position}].silhouette_hook"
    who = shown(drawn.character.id)
    message = (
        f"Character {who}, placed in shots {_shot_list(drawn.shot_ids)}, has no silhouette hook."
        if drawn.shot_ids
        else f"Character {who} has identity anchors and no silhouette hook."
    )
    return Issue(
        place,
        message,
        f"{place} is empty; {_held_because(drawn)}",
        FixKind.CREATIVE,
        "Name one shape, object or clothing colour that tells the character apart at a glance.",
    )


def anchors_complete(subject: Subject) -> list[Issue]:
    gaps = [(drawn, _missing_anchors(drawn.character)) for drawn in _drawn(subject.package)]
    return [_anchor_issue(drawn, missing) for drawn, missing in gaps if missing]


def anchor_words(subject: Subject) -> list[Issue]:
    counted = [(drawn, _anchor_word_count(drawn.character)) for drawn in _drawn(subject.package)]
    return [
        _long_anchor_issue(drawn, count) for drawn, count in counted if count > ANCHOR_WORD_BUDGET
    ]


def silhouette_hook_filled(subject: Subject) -> list[Issue]:
    return [
        _hook_issue(drawn)
        for drawn in _drawn(subject.package)
        if is_blank(drawn.character.silhouette_hook)
    ]


def prop_independence_reason(subject: Subject) -> list[Issue]:
    independent = [
        (position, prop)
        for position, prop in enumerate(subject.package.props)
        if prop.independent is True
    ]
    if not independent:
        raise Unavailable("no prop of the package is marked independent")
    return [
        Issue(
            f"props[{position}].reason",
            f"Prop {shown(prop.id)} is marked independent but does not say why.",
            f"props[{position}].independent is true and props[{position}].reason is empty",
            FixKind.CREATIVE,
            "State why the prop needs an identity of its own: it acts, changes state, "
            "passes between hands or recurs across shots.",
        )
        for position, prop in independent
        if is_blank(prop.reason)
    ]
