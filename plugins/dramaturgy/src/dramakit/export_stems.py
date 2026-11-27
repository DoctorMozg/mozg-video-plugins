"""The stems of a manifest: the voices, the song, and the music and sounds to place."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from dramakit.audio_timing import line_starts
from dramakit.export_beds import VoiceLeads, bed_fields
from dramakit.export_context import ExportContext
from dramakit.export_files import file_fields, planned_stem
from dramakit.export_index import Indexed
from dramakit.export_model import Entry, IdBook, JsonObject
from dramakit.export_text import seconds_of, text_or_none
from dramakit.package import AudioCue, NarrationLine, Song
from dramakit.package_terms import AudioContent, CueKind, DeliveryMode, Origin, Provision
from dramakit.plan_cues import blocked_by

LOG = logging.getLogger(__name__)

# Two moments on the timeline are the same one when they are less than a millisecond apart.
TOLERANCE_S = 0.001
# A song that no music cue of the user places is the stem of the brief that names it.
SONG_STEM_ID = "song"
SONG_PATH = "brief.song"


@dataclass(frozen=True)
class Voice:
    """Where the voice of a narration line sits in its shot, which a caption of the line follows."""

    stem_id: str
    shot_id: str
    text: str
    speaker_id: str | None
    offset_s: float | None
    duration_s: float | None


@dataclass(frozen=True)
class Stems:
    entries: tuple[Entry, ...]
    # The voice of each narration line that has a stem, by the id of the line.
    voices: Mapping[str, Voice]


def build_stems(ctx: ExportContext) -> Stems:
    """The voice stems, then the stems of the music and sounds, both in the order of the package."""
    ids = IdBook("stem", ctx.tally)
    voice_entries, voices = _voice_stems(ctx, ids)
    sound_entries = _sound_stems(ctx, ids)
    entries = (*voice_entries, *sound_entries)
    LOG.info("%d voice stems and %d sound stems", len(voice_entries), len(sound_entries))
    return Stems(entries, voices)


def _voice_priority(cues: Iterable[AudioCue]) -> int:
    """One above the highest cue priority (1 when none), so music, beds and hits dip under a voice;
    a cue that makes no stem counts too."""
    given = [cue.duck_priority for cue in cues if cue.duck_priority is not None]
    return max(given, default=0) + 1


def _voice_stems(ctx: ExportContext, ids: IdBook) -> tuple[list[Entry], dict[str, Voice]]:
    entries: list[Entry] = []
    priority = _voice_priority(ctx.package.audio_cues)
    LOG.info("voice stems take duck priority %d, above every cue", priority)
    leads = VoiceLeads(ctx)
    voices: dict[str, Voice] = {}
    starts = line_starts(ctx.package.narration)
    for line in ctx.index.lines:
        part = line.part
        shot = ctx.package.shot(part.shot_id)
        if shot is None:
            ctx.tally.problem(f"{line.path}.shot_id", f"names {part.shot_id}, which is no shot")
            continue
        if not ids.claim(part.id, line.path):
            continue
        start = starts[line.index]
        voices[part.id] = Voice(
            part.id, part.shot_id, part.text, part.speaker_ref, start, part.spoken_s
        )
        lead = leads.lead_s(line, start)
        data = _voice_entry(part, start, lead, priority)
        # Only a take made to say the line carries it; an animated take is silent.
        said = part.delivery_mode is DeliveryMode.LIP_SYNC
        if said and shot.take_sound is AudioContent.SPEECH_LIPSYNC:
            data["lip_sync"] = True
        elif said:
            LOG.info("%s: the take of %s is silent, so its voice is mixed", line.path, shot.id)
        entries.append(Entry(line.path, data))
    return entries, voices


def _voice_entry(
    line: NarrationLine, offset: float | None, lead: float, priority: int
) -> JsonObject:
    data: JsonObject = {
        "stem_id": line.id,
        "kind": "voice",
        "status": "planned",
        "shot_id": line.shot_id,
    }
    if offset:
        data["offset_s"] = seconds_of(offset)
    if line.spoken_s is not None:
        data["duration_s"] = seconds_of(line.spoken_s)
    if lead:
        data["lead_s"] = seconds_of(lead)
    data["duck_priority"] = priority
    spoken: JsonObject = {} if line.speaker_ref is None else {"speaker_id": line.speaker_ref}
    data["voice"] = {**spoken, "text": line.text}
    return data


@dataclass(frozen=True)
class SongPlay:
    """The song of the brief, and the music cue of the user that says where it plays, if any."""

    song: Song
    cue: Indexed[AudioCue] | None


def _sound_stems(ctx: ExportContext, ids: IdBook) -> list[Entry]:
    play = _song_play(ctx)
    entries = _song_alone(ctx, ids, play.song) if play is not None and play.cue is None else []
    for cue in ctx.index.cues:
        found = _cue_stem(ctx, ids, cue, play)
        if found is not None:
            entries.append(found)
    return entries


def _song_play(ctx: ExportContext) -> SongPlay | None:
    song = ctx.brief.song
    if song is None:
        return None
    cue = next((each for each in ctx.index.cues if _places_song(each.part, song)), None)
    LOG.info("the song %s is placed by %s", song.file, "no music cue" if cue is None else cue.path)
    return SongPlay(song, cue)


def _places_song(cue: AudioCue, song: Song) -> bool:
    """Music from the user that has no file of its own, or has the file of the song."""
    if cue.kind is not CueKind.MUSIC or cue.source is not Provision.USER:
        return False
    # Two spellings of one path are told apart only when both are relative or both absolute.
    return cue.file is None or os.path.normpath(cue.file) == os.path.normpath(song.file)


def _cue_stem(
    ctx: ExportContext, ids: IdBook, cue: Indexed[AudioCue], play: SongPlay | None
) -> Entry | None:
    """The stem of one cue, or None where it has none or the package must change first."""
    part = cue.part
    if not _source_gives_files(ctx, cue):
        return None
    reason = _left_out_reason(ctx, part)
    if reason is not None:
        ctx.tally.leave_out(cue.path, reason)
        return None
    if part.shot_id is not None and ctx.package.shot(part.shot_id) is None:
        ctx.tally.problem(f"{cue.path}.shot_id", f"names {part.shot_id}, which is no shot")
        return None
    if not ids.claim(part.id, cue.path):
        return None
    if play is not None and _places_song(part, play.song):
        return _song_stem(ctx, cue, play)
    place = _place(ctx, cue)
    if place is None:
        return None
    if part.file is None:
        return Entry(cue.path, _sound_entry(part, planned_stem(), place))
    fields = file_fields(ctx, part.file, f"{cue.path}.file")
    return None if fields is None else Entry(cue.path, _sound_entry(part, fields, place))


def _source_gives_files(ctx: ExportContext, cue: Indexed[AudioCue]) -> bool:
    """False, with a problem, for a cue that names a file that no one supplies."""
    part = cue.part
    if part.file is None or part.source in (Provision.USER, Provision.LIBRARY):
        return True
    source = "not given" if part.source is None else part.source.value
    ctx.tally.problem(
        f"{cue.path}.file",
        f"the cue names a file, but its source is {source}, and only a cue from the user or the "
        "library has one",
    )
    return False


def _song_stem(ctx: ExportContext, cue: Indexed[AudioCue], play: SongPlay) -> Entry | None:
    """The stem of the cue that places the song; a second such cue has no song left to place."""
    first = play.cue
    if first is not None and cue is not first:
        ctx.tally.problem(
            cue.path,
            f"the song is one stem and {first.path} already places it, so this second music cue "
            "from the user needs a file of its own or has to go",
        )
        return None
    fields = file_fields(ctx, play.song.file, f"{SONG_PATH}.file")
    place = _place(ctx, cue)
    if fields is None or place is None:
        return None
    return Entry(cue.path, _sound_entry(cue.part, fields, place))


def _song_alone(ctx: ExportContext, ids: IdBook, song: Song) -> list[Entry]:
    """The stem of a song that no cue places: it plays whole from the start of the timeline."""
    if not ids.claim(SONG_STEM_ID, SONG_PATH):
        return []
    fields = file_fields(ctx, song.file, f"{SONG_PATH}.file")
    if fields is None:
        return []
    data: JsonObject = {"stem_id": SONG_STEM_ID, "kind": CueKind.MUSIC.value, **fields}
    data["duration_s"] = seconds_of(song.length_s)
    return [Entry(SONG_PATH, data)]


def _left_out_reason(ctx: ExportContext, cue: AudioCue) -> str | None:
    """Why a cue has no stem: nothing to place, or the video of a generated shot has its sound."""
    if cue.kind is CueKind.SILENCE:
        return "a silence cue asks the mix for quiet, and has no sound to place"
    # A bed belongs to its location, so a shot_id it should not carry is a problem, not its place.
    generated = cue.source in (None, Provision.GENERATE) and cue.bed is None
    if cue.kind is not CueKind.MUSIC and generated:
        shot = None if cue.shot_id is None else ctx.package.shot(cue.shot_id)
        if shot is not None and shot.origin is Origin.GENERATED:
            blocked = blocked_by(shot)
            if blocked is not None:
                return f"shot {shot.id} {blocked}, so nothing makes the sound"
            return f"the video of shot {shot.id} carries the sound with the picture"
    return None


def _place(ctx: ExportContext, cue: Indexed[AudioCue]) -> JsonObject | None:
    """Where a stem plays: under the scenes of a bed's location, else by its shot or range."""
    if cue.part.bed is not None:
        return bed_fields(ctx, cue, cue.part.bed)
    shot_id, offset, duration = _placement(ctx, cue.part)
    data: JsonObject = {}
    if shot_id is not None:
        data["shot_id"] = shot_id
    if offset:
        data["offset_s"] = seconds_of(offset)
    if duration is not None:
        data["duration_s"] = seconds_of(duration)
    return data


def _sound_entry(cue: AudioCue, fields: JsonObject, place: JsonObject) -> JsonObject:
    data: JsonObject = {"stem_id": cue.id, "kind": cue.kind.value, **fields, **place}
    if cue.duck_priority is not None:
        data["duck_priority"] = cue.duck_priority
    note = _note(cue)
    if note is not None:
        data["note"] = note
    return data


def _placement(ctx: ExportContext, cue: AudioCue) -> tuple[str | None, float | None, float | None]:
    """The shot a stem hangs on, its offset and its length; a stem that outruns its shot hangs on
    the timeline, since the offset of a stem counts from its shot and the conform warns past it."""
    shot = None if cue.shot_id is None else ctx.package.shot(cue.shot_id)
    if cue.range_s is None:
        if shot is None:
            return None, None, None
        whole = None if cue.kind is CueKind.SFX else float(shot.planned_s)
        return shot.id, None, whole
    first, last = cue.range_s.start_s, cue.range_s.end_s
    start = None if shot is None else ctx.index.start_of(shot.id)
    if shot is not None and start is not None:
        inside = start - TOLERANCE_S <= first and last <= start + shot.planned_s + TOLERANCE_S
        if inside:
            return shot.id, max(first - start, 0.0), last - first
    return None, first, last - first


def _note(cue: AudioCue) -> str | None:
    intent = text_or_none(cue.intent)
    if cue.source in (Provision.USER, Provision.LIBRARY):
        origin = f"From the {cue.source.value}"
        return f"{origin}: {intent}" if intent else f"{origin}."
    return intent
