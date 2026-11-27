"""The cues of a manifest: the captions, the texts and the titles drawn over the picture."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from dramakit.export_context import ExportContext
from dramakit.export_graphics import Graphics
from dramakit.export_index import Indexed
from dramakit.export_model import Entry, IdBook, JsonObject
from dramakit.export_stems import TOLERANCE_S, Voice
from dramakit.export_text import one_line_text, seconds_of
from dramakit.package import Overlay, Shot, TimeRange
from dramakit.package_terms import OverlayKind

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Timing:
    # The shot the times count from, else the start of the timeline.
    shot_id: str | None
    start_s: float
    end_s: float
    source: str


def build_cues(ctx: ExportContext, voices: Mapping[str, Voice]) -> tuple[Entry, ...]:
    """One cue for each overlay, timed from its shot, its range or the voice it captions."""
    return _Cues(ctx, voices).build()


class _Cues:
    def __init__(self, ctx: ExportContext, voices: Mapping[str, Voice]) -> None:
        self._ctx = ctx
        self._voices = voices
        self._ids = IdBook("cue", ctx.tally)
        self._graphics = Graphics(ctx)

    def build(self) -> tuple[Entry, ...]:
        # An overlay of one version alone goes to the manifest of that version.
        master = [each for each in self._ctx.index.overlays if each.part.version is None]
        if len(master) < len(self._ctx.index.overlays):
            LOG.info(
                "%d overlays of versions wait for their own manifests",
                len(self._ctx.index.overlays) - len(master),
            )
        made = [self._entry(overlay) for overlay in master]
        entries = tuple(entry for entry in made if entry is not None)
        LOG.info("%d of %d overlays have a cue", len(entries), len(made))
        return entries

    def _entry(self, overlay: Indexed[Overlay]) -> Entry | None:
        part = overlay.part
        if not self._ids.claim(part.id, overlay.path):
            return None
        timing = self._timing(overlay)
        if timing is None:
            return None
        if timing.end_s <= timing.start_s:
            self._ctx.tally.problem(overlay.path, "the text would last no time at all")
            return None
        shown = self._graphics.blocks(overlay)
        if shown is None:
            return None
        voice = self._voice_of(overlay, timing)
        if voice is not None and timing.source == "shot":
            timing = self._by_voice(timing, voice)
        words = self._words(overlay)
        if words is None:
            return None
        data: JsonObject = {"cue_id": part.id, "kind": part.kind.value, **words}
        data.update(shown)
        if timing.shot_id is not None:
            data["shot_id"] = timing.shot_id
        if voice is not None:
            data["stem_id"] = voice.stem_id
            if voice.speaker_id is not None:
                data["speaker_id"] = voice.speaker_id
        data["start_s"] = seconds_of(timing.start_s)
        data["end_s"] = seconds_of(timing.end_s)
        data["timing_source"] = timing.source
        return Entry(overlay.path, data)

    def _words(self, overlay: Indexed[Overlay]) -> JsonObject | None:
        """The text of the cue: an end card and a legal super take theirs from the brief, which
        is the one place the user's words are kept; a logo shows a picture and has none.
        """
        part, brief, tally = overlay.part, self._ctx.brief, self._ctx.tally
        if part.kind is OverlayKind.LOGO:
            return {}
        if part.kind is OverlayKind.END_CARD:
            action = brief.call_to_action
            if action is None:
                tally.problem(
                    overlay.path,
                    "an end card shows the brief's call to action, and the brief gives none",
                )
                return None
            card: JsonObject = {"text": action.text}
            if action.link is not None:
                card["link"] = action.link
            return card
        if part.kind is OverlayKind.LEGAL:
            line = next((each for each in brief.legal if each.id == part.legal_id), None)
            if line is None:
                tally.problem(
                    f"{overlay.path}.legal_id",
                    f"names {part.legal_id}, which is no line of brief.legal",
                )
                return None
            return {"text": line.text}
        return {"text": part.text}

    def _timing(self, overlay: Indexed[Overlay]) -> _Timing | None:
        part, tally = overlay.part, self._ctx.tally
        if part.shot_id is not None:
            shot = self._ctx.package.shot(part.shot_id)
            if shot is None:
                tally.problem(f"{overlay.path}.shot_id", f"names {part.shot_id}, which is no shot")
                return None
            return _whole(shot) if part.range_s is None else self._in_shot(shot, part.range_s)
        if part.range_s is None:
            tally.problem(overlay.path, "an overlay needs a shot_id or a range_s to be placed")
            return None
        return self._on_timeline(part.range_s)

    def _in_shot(self, shot: Shot, span: TimeRange) -> _Timing:
        """A range inside a shot counts from the shot; one that leaves it stays on the timeline."""
        start = self._ctx.index.start_of(shot.id) or 0.0
        if (
            start - TOLERANCE_S <= span.start_s
            and span.end_s <= start + shot.planned_s + TOLERANCE_S
        ):
            first, last = max(span.start_s - start, 0.0), min(span.end_s - start, shot.planned_s)
            whole = first <= TOLERANCE_S and abs(last - shot.planned_s) <= TOLERANCE_S
            return _Timing(shot.id, first, last, "shot" if whole else "manual")
        return _Timing(None, span.start_s, span.end_s, "manual")

    def _on_timeline(self, span: TimeRange) -> _Timing:
        """A range that is exactly one shot is that shot's; any other stays on the timeline."""
        for listed in self._ctx.index.shots:
            start = self._ctx.index.start_of(listed.shot.id) or 0.0
            same_start = abs(start - span.start_s) <= TOLERANCE_S
            same_end = abs(start + listed.shot.planned_s - span.end_s) <= TOLERANCE_S
            if same_start and same_end:
                return _whole(listed.shot)
        return _Timing(None, span.start_s, span.end_s, "manual")

    def _voice_of(self, overlay: Indexed[Overlay], timing: _Timing) -> Voice | None:
        """The voice a caption writes down: a line of the same shot that says the same words."""
        part = overlay.part
        if part.kind is not OverlayKind.CAPTION or timing.shot_id is None:
            return None
        words = one_line_text(part.text)
        return next(
            (
                voice
                for voice in self._voices.values()
                if voice.shot_id == timing.shot_id and one_line_text(voice.text) == words
            ),
            None,
        )

    def _by_voice(self, timing: _Timing, voice: Voice) -> _Timing:
        """The caption lasts as long as the voice, but not past its shot; else it keeps the shot."""
        shot = None if timing.shot_id is None else self._ctx.package.shot(timing.shot_id)
        if shot is None or voice.offset_s is None or voice.duration_s is None:
            return timing
        end = min(voice.offset_s + voice.duration_s, float(shot.planned_s))
        if end <= voice.offset_s:
            return timing
        return _Timing(timing.shot_id, voice.offset_s, end, "estimate")


def _whole(shot: Shot) -> _Timing:
    return _Timing(shot.id, 0.0, float(shot.planned_s), "shot")
