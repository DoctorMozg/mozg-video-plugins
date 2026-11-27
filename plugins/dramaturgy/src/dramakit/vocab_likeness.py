"""SHT-022: where a generated shot may trip the likeness filter of its generator."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import NamedTuple

from dramakit.allowance import Allowance, allow_issue
from dramakit.facts import Fact
from dramakit.findings import Issue
from dramakit.package import Asset, Package
from dramakit.package_terms import Provision
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import clipped, shown
from dramakit.vocab_shared import ShotText, shot_texts, shown_as

LOG = logging.getLogger(__name__)

_LIKENESS_ROW = "likeness_filter"
# A finding names this many shots and counts the rest, so that a long piece keeps it one line.
_SHOTS_NAMED = 3
_APOSTROPHES = r"'\N{RIGHT SINGLE QUOTATION MARK}"
_NOT_A_NAME = "the|a|an|it|this|that|there|he|she|they|we|you|i|his|her|their|some|any|one"
_CAPITALISED = rf"[A-Z][\w{_APOSTROPHES}-]*"
_NAME = rf"(?!(?i:{_NOT_A_NAME})\b){_CAPITALISED}(?:\s+{_CAPITALISED}){{0,2}}"
# Our own wording for a request to look like a real person; the provider publishes no word list.
_LEAD_IN = (
    r"(?i:\b(?:(?:looks?|looking)\s+like|resembl(?:e|es|ed|ing)"
    r"|(?:modell?ed|patterned)\s+(?:on|after)|(?:played|portrayed)\s+by))"
)
_PLAIN = (
    r"(?i:\b(?:likenesses|likeness|look-?alikes?|doppelg[a\N{LATIN SMALL LETTER A WITH DIAERESIS}]"
    r"ngers?|impersonat(?:e|es|ed|ing|ion|or|ors)|celebrit(?:y|ies)|public figures?"
    r"|real (?:person|people)|famous (?:people|(?:actor|actress|singer|politician|athlete|person)"
    r"(?:es|s)?))\b)"
)
_CUE = re.compile(rf"{_PLAIN}|{_LEAD_IN}\s+{_NAME}")
_SOURCES = {
    Provision.USER: "the user supplied",
    Provision.LIBRARY: "comes from the library",
}


class _Reason(NamedTuple):
    said: str
    quoted: str


@dataclass
class _Risk:
    """One finding being gathered: its place, its reasons and its shots in play order."""

    path: str
    reasons: list[_Reason]
    shots: list[str] = field(default_factory=list)
    # The characters, assets and shots the risk stands on, which an allowance may name.
    things: tuple[str, ...] = ()


def _statements(row: Fact | None) -> Iterator[tuple[str, str]]:
    evidence = row.evidence if row is not None else ()
    for item in evidence:
        statement = (item.note or "").split(";", 1)[0].strip()
        if statement:
            yield item.kind.value, statement


def _recorded(generator: GeneratorProfile) -> str:
    first = next(_statements(generator.facts.facts.get(_LIKENESS_ROW)), None)
    if first is None:
        return f"{generator.ref} records no measurement of its likeness filter"
    kind, statement = first
    return f"{generator.ref} records ({kind}) that {clipped(statement)}"


def _placed(listed: ListedShot) -> list[str]:
    return list(dict.fromkeys(listed.shot.characters))


def _photos_behind(package: Package) -> dict[str, Asset]:
    """For each supplied picture that is a real photo or drawn from one, by its id, that photo."""
    places = {place.id for place in package.locations}
    # A photo of a place carries no face, so a chain through it reaches no person.
    by_id = {asset.id: asset for asset in package.assets if asset.subject_id not in places}
    found = {asset.id: _photo_behind(asset, by_id) for asset in by_id.values()}
    return {asset_id: photo for asset_id, photo in found.items() if photo is not None}


def _photo_behind(asset: Asset, by_id: Mapping[str, Asset]) -> Asset | None:
    """The real photo a picture the shots get is, or the first one its `depends_on` chain is drawn
    from: a plate drawn from a photo carries its face. A source photo reaches no shot itself.
    """
    if asset.is_source_photo:
        return None
    seen: set[str] = set()
    waiting = [asset]
    while waiting:
        current = waiting.pop(0)
        if current.id in seen:
            continue
        seen.add(current.id)
        if current.source in _SOURCES and not current.generated:
            return current
        waiting.extend(by_id[parent] for parent in current.depends_on if parent in by_id)
    return None


def _reference_reason(who: str, asset: Asset, photo: Asset) -> _Reason:
    subject = f"the subject_id {shown(asset.subject_id or who)}"
    if asset.subject_id != who:
        subject += f", a look of {shown(who)},"
    held = f"the asset {shown(asset.id)} has {subject} and the source {asset.source.value}"
    if photo is asset:
        origin = _SOURCES[asset.source]
        return _Reason(
            f"{shown(who)} stands on the reference {shown(asset.id)}, which {origin}", held
        )
    return _Reason(
        f"{shown(who)} stands on the reference {shown(asset.id)}, a generated plate drawn from "
        f"{shown(photo.id)}, which {_SOURCES[photo.source]}",
        f"{held}, is generated and is drawn from the asset {shown(photo.id)}, which has the source "
        f"{photo.source.value}",
    )


def _reference_risks(
    listed: ListedShot, package: Package, photos: Mapping[str, Asset]
) -> Iterator[tuple[tuple[str, ...], _Risk]]:
    """One risk for each placed character and each reference of theirs that is a real photo or a
    kept plate drawn from one; the same pair in another shot is the same risk.
    """
    for who in _placed(listed):
        shown_ids = shown_as(package, listed.shot, who)
        for position, asset in enumerate(package.assets):
            photo = photos.get(asset.id) if asset.subject_id in shown_ids else None
            if photo is not None:
                reason = _reference_reason(who, asset, photo)
                risk = _Risk(f"assets[{position}]", [reason], things=(who, asset.id, *shown_ids))
                yield ("reference", who, asset.id), risk


def _character_risk(package: Package, who: str) -> _Risk | None:
    for position, character in enumerate(package.characters):
        if character.id == who:
            fields = (
                ("name", character.name),
                ("role", character.role),
                ("silhouette_hook", character.silhouette_hook),
            )
            parts = [
                ShotText(f"characters[{position}].{name}", text) for name, text in fields if text
            ]
            reasons = _cue_reasons(parts)
            return _Risk(f"characters[{position}]", reasons, things=(who,)) if reasons else None
    return None


def _cue_reason(path: str, cue: str) -> _Reason:
    return _Reason(f"{path} asks for a likeness ({shown(cue)})", f"{path} holds {shown(cue)}")


def _cue_reasons(parts: list[ShotText]) -> list[_Reason]:
    cues = [(part.path, _CUE.search(part.text)) for part in parts]
    return [_cue_reason(path, found[0]) for path, found in cues if found]


def _risks(
    listed: ListedShot, package: Package, photos: Mapping[str, Asset]
) -> Iterator[tuple[tuple[str, ...], _Risk]]:
    """The risks of one shot, references first, then its own words, then those of its characters."""
    yield from _reference_risks(listed, package, photos)
    own = _cue_reasons(shot_texts(listed))
    if own:
        yield ("shot", listed.path), _Risk(listed.path, own)
    for who in _placed(listed):
        character = _character_risk(package, who)
        if character is not None:
            yield ("character", who), character


def _shots_named(shots: list[str]) -> str:
    named = [shown(shot) for shot in shots[:_SHOTS_NAMED]]
    rest = len(shots) - len(named)
    if rest:
        return f"Shots {', '.join(named)} and {rest} more"
    if len(named) == 1:
        return f"Shot {named[0]}"
    return f"Shots {', '.join(named[:-1])} and {named[-1]}"


def _issue(risk: _Risk, generator: GeneratorProfile, allowances: tuple[Allowance, ...]) -> Issue:
    said = "; ".join(reason.said for reason in risk.reasons)
    quoted = "; ".join(reason.quoted for reason in risk.reasons)
    issue = Issue(
        risk.path,
        f"{_shots_named(risk.shots)} may trip the likeness filter of {generator.ref}: {said}.",
        # The text view shows the first 240 characters of a quote, so the measurement leads; the
        # shots stay out of it, so that a waiver holds while shots are added or cut.
        f"{_recorded(generator)}; {quoted}",
    )
    return allow_issue(issue, "SHT-022", allowances, (*risk.things, *risk.shots), quoted)


def likeness_risk(subject: Subject) -> list[Issue]:
    """One finding for each character and reference, each character's own words and each shot's
    words that may trip the filter, naming the generated shots it stands for.
    """
    generator, package = subject.generator, subject.package
    photos = _photos_behind(package)
    risks: dict[tuple[str, ...], _Risk] = {}
    for listed in generated_shots(package):
        for key, risk in _risks(listed, package, photos):
            gathered = risks.setdefault(key, risk)
            if listed.shot.id not in gathered.shots:
                gathered.shots.append(listed.shot.id)
    LOG.info("%d likeness risks over the generated shots", len(risks))
    allowances = package.brief.allowances
    return [_issue(risk, generator, allowances) for risk in risks.values()]
