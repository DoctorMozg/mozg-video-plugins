"""The drama section of the review page: the film, its beats, song, shots, sound and assets, with
the findings that stand and what changed since the last approved gate."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dramakit.export_text import seconds_of
from dramakit.package import AudioCue, Package, Song
from dramakit.package_terms import CueKind, Provision
from dramakit.page_carry import carried_states
from dramakit.page_changes import Approval, Changes, changes_since
from dramakit.page_findings import PageFinding, badges_by_shot
from dramakit.page_shots import refs_of, shot_cards
from dramakit.review_page_io import CONTRACT_VERSION, Gate, ReviewFolder
from dramakit.rules import AREAS, CANON_AREA
from dramakit.text import one_line, title_of

LOG = logging.getLogger(__name__)

_CUE_KINDS = {CueKind.MUSIC: "music", CueKind.SFX: "sound", CueKind.AMBIENCE: "sound"}


@dataclass(frozen=True)
class DramaInput:
    package: Package
    # The folder the package file lies in; the files it names count from there.
    package_dir: Path
    folder: ReviewFolder
    findings: Sequence[PageFinding]
    written_at: str
    writer: str
    gate: Gate | None = None
    approval: Approval | None = None
    # The takes held against the plan; None when none was observed, so the field is left out.
    observed: Sequence[Mapping[str, object]] | None = None


@dataclass(frozen=True)
class DramaSection:
    document: dict[str, object]
    shots: int
    needs: int
    changes: Changes | None


def drama_section(given: DramaInput) -> DramaSection:
    package = given.package
    made = shot_cards(package, given.folder, badges_by_shot(given.findings))
    needs = [finding.as_need() for finding in given.findings] + made.unplaced
    document: dict[str, object] = {
        "contract_version": CONTRACT_VERSION,
        "section": "drama",
        "written_at": given.written_at,
        "writer": given.writer,
        "needs": needs,
    }
    if given.gate is not None:
        document["gate"] = given.gate.as_dict()
    document["film"] = _film(package, given.package_dir)
    document["beats"] = _beats(package)
    song = package.brief.song
    if song is not None:
        document["song"] = _song(song, given)
    document["shots"] = made.cards
    document["audio"] = _speech(package) + _cues(package)
    document["assets"] = _assets(given)
    if kept := _kept_out(package):
        document["keep_out"] = kept
    if package.brief.series is not None:
        document["canon"] = _canon(given.findings)
    changes = None if given.approval is None else changes_since(given.approval, made.cards)
    if changes is not None:
        for card in made.cards:
            mark = changes.mark_of(str(card["id"]))
            if mark is not None:
                card["change"] = mark
        document["changes"] = changes.as_dict()
    if given.observed is not None:
        document["observed"] = [dict(row) for row in given.observed]
    LOG.info(
        "drama section of %s: %d shots, %d needs", package.package_id, len(made.cards), len(needs)
    )
    return DramaSection(document, len(made.cards), len(needs), changes)


def _kept_out(package: Package) -> list[dict[str, object]]:
    """Each thing kept out of a place, a scene or a shot, so the owner can have one lifted."""
    owners = (
        ("place", package.locations),
        ("scene", package.scenes),
        ("shot", package.shots),
    )
    return [
        {"scope": scope, "id": owner.id, "what": entry.what, "instead": entry.instead}
        for scope, items in owners
        for owner in items
        for entry in owner.keep_out
    ]


def _canon(findings: Sequence[PageFinding]) -> list[dict[str, object]]:
    """The canon rules an episode breaks, as the checks and the canon round left them. Each one
    stands, so each is open and is among the needs too."""
    entries: list[dict[str, object]] = []
    for finding in findings:
        if AREAS.get(finding.rule.partition("-")[0]) != CANON_AREA:
            continue
        entry: dict[str, object] = {
            "rule": finding.rule,
            "kind": "scripted" if finding.scripted else "judged",
            "level": finding.level,
            "text": finding.text,
        }
        if finding.where is not None:
            entry["path"] = finding.where
        if finding.fix is not None:
            entry["fix"] = finding.fix
        entries.append(entry)
    return entries


def _film(package: Package, package_dir: Path) -> dict[str, object]:
    brief = package.brief
    film: dict[str, object] = {
        "title": title_of(package.package_id),
        "package_id": package.package_id,
        "mode": brief.mode.value,
        "runtime_s": seconds_of(brief.runtime_s),
        "aspect_ratio": brief.aspect_ratio,
        "resolution": brief.resolution,
        "brief": _brief_summary(package),
    }
    if carried := carried_states(package, package_dir):
        film["carried"] = carried
    return film


def _brief_summary(package: Package) -> dict[str, str]:
    """What the brief asks for, as the person approved it at G1; a field left blank is left out."""
    brief = package.brief
    said = {
        "idea": brief.idea,
        "outcome": brief.outcome,
        "tone": brief.tone,
        "audience": brief.audience,
        "platform": brief.platform,
        "language": brief.language,
        "style_line": brief.style_line,
    }
    return {name: one_line(text) for name, text in said.items() if text and text.strip()}


def _beats(package: Package) -> list[dict[str, object]]:
    beats: list[dict[str, object]] = []
    for beat in package.script.beats:
        entry: dict[str, object] = {
            "id": beat.id,
            "start_s": seconds_of(beat.start_s),
            "end_s": seconds_of(beat.end_s),
        }
        if beat.act is not None:
            entry["act"] = beat.act
        if beat.function:
            entry["function"] = one_line(beat.function)
        if beat.state_change and beat.state_change.strip():
            entry["text"] = one_line(beat.state_change)
        beats.append(entry)
    return beats


def _song(song: Song, given: DramaInput) -> dict[str, object]:
    starts = [section.start_s for section in song.sections]
    ends = [*starts[1:], song.length_s]
    entry: dict[str, object] = {
        "length_s": seconds_of(song.length_s),
        "sections": [
            {
                "name": section.name,
                "start_s": seconds_of(section.start_s),
                "end_s": seconds_of(end),
                "silent": section.silent,
            }
            for section, end in zip(song.sections, ends, strict=True)
        ],
    }
    file = _on_disk(given, song.file)
    if file is not None:
        entry["file"] = file
    if song.bpm is not None:
        entry["bpm"] = song.bpm
        entry["beats_per_bar"] = song.beats_per_bar
    return entry


def _speech(package: Package) -> list[dict[str, object]]:
    """Each line where it is spoken: lines of a shot follow one another from its start, and a
    line whose length is not given lasts to the end of its shot."""
    cues: list[dict[str, object]] = []
    cursor: dict[str, float] = {}
    for line in package.narration:
        shot = package.shot(line.shot_id)
        if shot is None or package.timeline.placement_fault(shot) is not None:
            continue
        shot_start = package.timeline.start_of(shot)
        shot_end = shot_start + shot.planned_s
        start = min(cursor.get(shot.id, shot_start), shot_end)
        length = line.spoken_s
        end = shot_end if length is None else min(start + length, shot_end)
        cursor[shot.id] = end
        speaker = f"{line.speaker_ref}: " if line.speaker_ref else ""
        cues.append(
            {
                "id": line.id,
                "kind": "speech",
                "label": one_line(f"{speaker}{line.text}"),
                "start_s": seconds_of(start),
                "end_s": seconds_of(end),
            }
        )
    return cues


def _cues(package: Package) -> list[dict[str, object]]:
    cues: list[dict[str, object]] = []
    for cue in package.audio_cues:
        kind = _CUE_KINDS.get(cue.kind)
        span = _span_of(package, cue)
        if kind is None or span is None:
            continue
        label = one_line(cue.intent) if cue.intent and cue.intent.strip() else cue.id
        start, end = span
        cues.append(
            {
                "id": cue.id,
                "kind": kind,
                "label": label,
                "start_s": seconds_of(start),
                "end_s": seconds_of(end),
            }
        )
    return cues


def _span_of(package: Package, cue: AudioCue) -> tuple[float, float] | None:
    """Where a cue sounds: its range, else its shot, else the whole film for music."""
    if cue.range_s is not None:
        return cue.range_s.start_s, cue.range_s.end_s
    shot = None if cue.shot_id is None else package.shot(cue.shot_id)
    if shot is not None and package.timeline.placement_fault(shot) is None:
        start = package.timeline.start_of(shot)
        return start, start + shot.planned_s
    if cue.kind is CueKind.MUSIC and cue.shot_id is None:
        return 0.0, package.brief.runtime_s
    return None


def _assets(given: DramaInput) -> list[dict[str, object]]:
    package = given.package
    users: dict[str, list[str]] = {asset.id: [] for asset in package.assets}
    for shot in package.in_play_order():
        for ref in refs_of(package, shot):
            users.setdefault(ref, []).append(shot.id)
    assets: list[dict[str, object]] = []
    for asset in package.assets:
        entry: dict[str, object] = {
            "id": asset.id,
            "kind": one_line(asset.kind),
            "source": asset.source.value,
            "generated": asset.generated or asset.source is Provision.GENERATE,
            "used_by": users[asset.id],
        }
        if asset.subject_id is not None:
            entry["subject_id"] = asset.subject_id
        if asset.brief and asset.brief.strip():
            entry["brief"] = one_line(asset.brief)
        file = None if asset.file is None else _on_disk(given, asset.file)
        if file is not None:
            entry["file"] = file
        assets.append(entry)
    return assets


def _on_disk(given: DramaInput, file: str) -> str | None:
    """A file the package names, linked from the review folder, or None while it is not there."""
    where = Path(file) if Path(file).is_absolute() else given.package_dir / file
    return given.folder.link(where.resolve()) if where.is_file() else None
