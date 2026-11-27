"""The caption windows of a reel edit: where the voice of its voiced shots sits in the source
recording and on the output timeline, so cards need no hand-built windows file."""

from __future__ import annotations

import logging
from itertools import pairwise
from pathlib import Path

from ffkit.captionwords import Word
from ffkit.cards import Window, WindowError
from ffkit.plan import Piece, RenderPlan
from ffkit.reel import ReelEdit

LOG = logging.getLogger(__name__)


class ReelWindows:
    """Windows of the shots that have voice on, in output order. A window is the shot's voice span:
    its picture widened by `audio_lead_s` and `audio_tail_s`, minus the stretch a neighbour's J or
    L cut borrows from its sound. A shot with voice off carries no caption but still takes its
    time, so the windows after it keep their output offsets."""

    def __init__(self, edit: ReelEdit, plan: RenderPlan) -> None:
        self._edit = edit
        self._plan = plan

    def for_words(self, tag: str | None, pick: str | None = None) -> list[Window]:
        """`tag` is the media name a words file records, `pick` a source id given by the user."""
        source = self.source_for(tag, pick)
        voiced = {shot.shot_id for shot in self._edit.shots if shot.source == source and shot.voice}
        windows = [
            self._voice_span(number, piece)
            for number, piece in enumerate(self._plan.pieces)
            if piece.shot_id in voiced
        ]
        if not windows:
            raise WindowError(
                f"{self._edit.path}: no shot of source {source!r} has voice on, so nothing "
                "is captioned"
            )
        LOG.info("reel windows: %d voiced shot(s) of source %s", len(windows), source)
        return windows

    def voice_spans(self) -> list[tuple[Path, Window]]:
        """The voice span of every voiced shot, whatever its source, with the file it is read from,
        in output order."""
        return [(path, window) for _, path, window in self.shot_spans()]

    def shot_spans(self) -> list[tuple[str, Path, Window]]:
        """Like `voice_spans`, with the id of each shot."""
        voiced, spans = self._voiced(), []
        for number, piece in enumerate(self._plan.pieces):
            if piece.shot_id in voiced and piece.source is not None:
                spans.append((piece.shot_id, piece.source.path, self._voice_span(number, piece)))
        return spans

    def _voiced(self) -> set[str]:
        return {shot.shot_id for shot in self._edit.shots if shot.voice}

    def _voice_span(self, number: int, piece: Piece) -> Window:
        pieces, rate = self._plan.pieces, float(self._plan.rate)
        before = pieces[number - 1] if number else None
        after = pieces[number + 1] if number + 1 < len(pieces) else None
        # The sound a neighbour's J or L cut takes over is not this shot's voice any more.
        begin = piece.start - piece.audio_lead
        if not piece.audio_lead and before is not None:
            begin += before.audio_tail
        end = piece.end + piece.audio_tail
        if not piece.audio_tail and after is not None:
            end -= after.audio_lead
        return Window(
            piece.seek_s + (begin - piece.start) / rate,
            piece.seek_s + (end - piece.start) / rate,
            begin / rate,
        )

    def silenced(self, words: list[Word], tag: str | None, pick: str | None = None) -> list[str]:
        """One line for each voiced shot whose own sound a neighbour's tail or lead mutes where
        words of `words` are spoken."""
        source = self.source_for(tag, pick)
        rate = float(self._plan.rate)
        shots = {shot.shot_id: shot for shot in self._edit.shots}
        pieces = self._plan.pieces
        lines = []
        for number, piece in enumerate(pieces):
            stretches = []
            if piece.audio_tail and number + 1 < len(pieces):
                after = pieces[number + 1]
                begin = after.seek_s
                stretches.append((after, begin, begin + piece.audio_tail / rate, "audio_tail_s"))
            if piece.audio_lead and number:
                before = pieces[number - 1]
                end = before.seek_s + before.frames / rate
                stretches.append((before, end - piece.audio_lead / rate, end, "audio_lead_s"))
            for muted, start, end, key in stretches:
                shot = shots[muted.shot_id]
                if shot.source != source or not shot.voice:
                    continue
                lost = [w.text for w in words if start <= (w.start + w.end) / 2 < end]
                if lost:
                    lines.append(
                        f"shot {muted.shot_id}: {key} of shot {piece.shot_id} silences "
                        f"{start:.2f} to {end:.2f} s of the source, where the words "
                        f"{' '.join(lost)!r} are spoken"
                    )
        return lines

    def in_voice(self, words: list[Word]) -> tuple[list[Word], list[Word]]:
        """Words in output time split into those inside a voiced shot and those outside every one;
        a transcriber hears words in the silence a voice-off shot leaves."""
        spans = [(window.offset, window.output_end) for _, _, window in self.shot_spans()]
        kept: list[Word] = []
        dropped: list[Word] = []
        for word in words:
            middle = (word.start + word.end) / 2
            inside = any(start <= middle < end for start, end in spans)
            (kept if inside else dropped).append(word)
        if dropped:
            LOG.info("%d word(s) lie outside every voiced shot and are dropped", len(dropped))
        return kept, dropped

    def cuts(self) -> list[float]:
        """Output times of the picture cuts where no caption card may continue. A J or L cut that
        carries the voice over the picture cut is left out: the card follows the voice."""
        rate, pieces = float(self._plan.rate), self._plan.pieces
        return [
            piece.start / rate
            for before, piece in pairwise(pieces)
            if not (before.audio_tail or piece.audio_lead)
        ]

    def source_for(self, tag: str | None, pick: str | None) -> str:
        sources = self._edit.sources
        if pick is not None:
            if pick not in sources:
                raise WindowError(
                    f"--source {pick!r} is not a source of {self._edit.path} ({', '.join(sources)})"
                )
            return pick
        if len(sources) == 1:
            return next(iter(sources))
        named = [key for key, file in sources.items() if tag in (key, file.name)]
        if tag and len(named) == 1:
            return named[0]
        said = f"names {tag!r}, which matches no source" if tag else "carries no source tag"
        raise WindowError(
            f"{self._edit.path} has {len(sources)} sources ({', '.join(sources)}) and the words "
            f"file {said}; pass --source ID"
        )
