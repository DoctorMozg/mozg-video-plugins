"""Sound that runs past a cut: the ambience bed of a location under each of its scenes, and a
voice-over line that comes in ahead of the scene it opens. A take's own sound never moves.
"""

from __future__ import annotations

import logging
from itertools import pairwise

from dramakit.export_context import ExportContext
from dramakit.export_index import Indexed
from dramakit.export_model import JsonObject, needed
from dramakit.export_text import seconds_of
from dramakit.families import SoundDefaults
from dramakit.package import AudioCue, NarrationLine, Package, Shot
from dramakit.package_terms import AudioContent, DeliveryMode
from dramakit.shot_list import main_line

LOG = logging.getLogger(__name__)


def bed_fields(ctx: ExportContext, cue: Indexed[AudioCue], location_id: str) -> JsonObject | None:
    """The scenes a bed plays under, and how far it runs past a change of location; None with a
    problem for a bed that names a place of its own or whose location holds no scene.
    """
    if cue.part.shot_id is not None or cue.part.range_s is not None:
        ctx.tally.problem(
            f"{cue.path}.bed",
            "a bed plays under every scene of its location, so it takes no shot_id or range_s",
        )
        return None
    scenes = [scene.id for scene in ctx.package.scenes if scene.location_id == location_id]
    if not scenes:
        ctx.tally.problem(
            f"{cue.path}.bed", f"no scene is at {location_id}, so the bed has nowhere to play"
        )
        return None
    data: JsonObject = {"bed_for": scenes}
    enters, leaves = _changes(ctx.package, location_id)
    sound = _sound(ctx, f"{cue.path}.bed", "how far the bed runs past a cut is not known")
    if sound is not None and enters and sound.bed_lead_s:
        data["lead_s"] = seconds_of(sound.bed_lead_s)
    if sound is not None and leaves and sound.bed_tail_s:
        data["tail_s"] = seconds_of(sound.bed_tail_s)
    LOG.debug("%s: a bed of %s under %d scenes", cue.path, location_id, len(scenes))
    return data


def _changes(package: Package, location_id: str) -> tuple[bool, bool]:
    """Whether some run of the location's shots starts after a shot elsewhere, and whether some
    run ends before one; the start and the end of the film are no change of location.
    """
    where = {scene.id: scene.location_id for scene in package.scenes}
    places = [where.get(listed.shot.scene_id) for listed in main_line(package)]
    pairs = list(pairwise(places))
    enters = any(after == location_id != before for before, after in pairs)
    leaves = any(before == location_id != after for before, after in pairs)
    return enters, leaves


class VoiceLeads:
    """The lead of a voice-over line that opens a new scene, so its voice comes in over the cut.
    A lip-sync line keeps to its picture, and a cut out of a shot that holds a voice keeps both.
    """

    def __init__(self, ctx: ExportContext) -> None:
        self._ctx = ctx
        shots = [listed.shot for listed in main_line(ctx.package)]
        # The shot before the cut, by the id of each shot that opens a new scene.
        self._cut_from = {
            after.id: before
            for before, after in pairwise(shots)
            if after.scene_id != before.scene_id
        }
        self._defaults: SoundDefaults | None = None
        self._looked = False

    def lead_s(self, line: Indexed[NarrationLine], offset_s: float | None) -> float:
        """The seconds the line starts ahead of its shot; 0 unless it is a voice-over that opens
        its shot, the shot opens a scene, and the shot before the cut holds no voice.
        """
        part = line.part
        before = self._cut_from.get(part.shot_id)
        if part.delivery_mode is not DeliveryMode.VOICE_OVER or offset_s != 0 or before is None:
            return 0
        if self._holds_voice(before):
            LOG.debug("%s: no lead, since %s before the cut holds a voice", line.path, before.id)
            return 0
        sound = self._sound(line.path)
        return 0 if sound is None else sound.voice_over_lead_s

    def _holds_voice(self, shot: Shot) -> bool:
        lip_sync = shot.audio_content is AudioContent.SPEECH_LIPSYNC
        return lip_sync or bool(self._ctx.index.lines_in(shot.id))

    def _sound(self, path: str) -> SoundDefaults | None:
        # Looked up once, so a family the plugin lacks is one problem and not one per line.
        if not self._looked:
            self._looked = True
            self._defaults = _sound(self._ctx, path, "how far a voice-over leads is not known")
        return self._defaults


def _sound(ctx: ExportContext, path: str, why: str) -> SoundDefaults | None:
    params = needed(ctx.tally, path, lambda: ctx.subject.params, why)
    return None if params is None else params.sound
