"""`ffkit cuts snap`: moves the out points of flagged spoken shots later, past the decay of the
voice plus a hold of room tone, and their in points earlier when a word is already begun. The
result is a new reel file; a cut with no room, or one that would run into another window of the
same source, is left and said."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path

from ffkit.cutkind import PHRASE_END
from ffkit.cutsettings import CutError, TailSettings
from ffkit.cuttails import CutRow, TailAnalyser
from ffkit.plan import Piece, RenderPlan
from ffkit.reel import ReelEdit
from ffkit.reframe import write_new

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Window:
    """Frames of the source a shot shows."""

    shot_id: str
    first: int
    last: int


class CutSnapper:
    def __init__(self, analyser: TailAnalyser, settings: TailSettings) -> None:
        self._analyser = analyser
        self._settings = settings

    def snap(self, edit: ReelEdit, plan: RenderPlan, document: dict[str, object]) -> list[str]:
        """Edits `document` (the parsed reel file) in place and returns the report lines."""
        rows = {row.shot_id: row for row in self._analyser.analyse(edit, plan)}
        pieces = {piece.shot_id: piece for piece in plan.pieces}
        fps = int(plan.grid)
        windows = [self._window(piece, fps) for piece in plan.pieces if piece.source is not None]
        entries = {entry["id"]: entry for entry in document["shots"]}  # type: ignore[attr-defined]
        lines: list[str] = []
        grown = 0
        for shot in edit.shots:
            row = rows.get(shot.shot_id)
            if row is None or not (row.flag_out or row.flag_in):
                continue
            piece = pieces[shot.shot_id]
            first, last = round(piece.seek_s * fps), round(piece.seek_s * fps) + piece.frames
            new_first, new_last = first, last
            if row.flag_out:
                moved, text = self._later(row, piece, windows, fps)
                lines.append(f"shot {shot.shot_id} out: {text}")
                new_last = last + moved
            if row.flag_in:
                moved, text = self._earlier(row, piece, windows, fps)
                lines.append(f"shot {shot.shot_id} in: {text}")
                new_first = first - moved
            if (new_first, new_last) != (first, last):
                self._write(entries[shot.shot_id], (new_first, new_last), (first, last), fps)
                grown += (new_last - new_first) - (last - first)
        if not lines:
            lines.append("no cut is flagged; nothing moved")
        elif grown:
            lines.append(
                f"the reel is {grown} frame(s) longer: beds, captions and music timing were made "
                "for the old length; make the captions and the cut-to-music fit again"
            )
        return lines

    @staticmethod
    def _window(piece: Piece, fps: int) -> Window:
        first = round(piece.seek_s * fps)
        return Window(piece.shot_id, first, first + piece.frames)

    def _later(self, row: CutRow, piece: Piece, windows: list[Window], fps: int) -> tuple[int, str]:
        """Frames to add to the out point, and the report text."""
        s = self._settings
        hold = s.hold_phrase_ms if row.kind == PHRASE_END else s.hold_jump_ms
        limit = math.inf
        if row.voice_returns_at is not None:
            limit = row.voice_returns_at - s.guard_ms / 1000
        if limit < row.decayed_at:
            return 0, (
                f"left, no room: the voice decays by {row.decayed_at:.2f} s of the source and "
                f"returns at {row.voice_returns_at:.2f} s (guard {s.guard_ms:g} ms)"
            )
        want = min(row.decayed_at + hold / 1000, limit)
        target = math.ceil(want * fps - 1e-6)
        if target / fps > limit:
            target = math.floor(want * fps + 1e-6)
        heard = round(row.source_out * fps)
        add = target - heard
        if add <= 0:
            return 0, "left, already past the decay and the hold"
        last = round(piece.seek_s * fps) + piece.frames
        clash = self._clash(windows, piece.shot_id, last, last + add)
        if clash is not None:
            return 0, f"left, the move would run into shot {clash.shot_id} of the same source"
        return add, (
            f"{row.source_out:.3f} -> {target / fps:.3f} s of the source (+{add} frame(s); "
            f"{row.tail_kept_ms} ms kept, {row.decay_lost_ms} ms of decay lost before)"
        )

    def _earlier(
        self, row: CutRow, piece: Piece, windows: list[Window], fps: int
    ) -> tuple[int, str]:
        """Frames to take from the in point, and the report text."""
        assert row.onset_starts is not None
        want = row.onset_starts - self._settings.onset_lead_ms / 1000
        target = max(math.floor(want * fps + 1e-6), 0)
        heard = round(row.source_in * fps)
        add = heard - target
        if add <= 0:
            return 0, "left, nothing to add"
        first = round(piece.seek_s * fps)
        clash = self._clash(windows, piece.shot_id, first - add, first)
        if clash is not None:
            return 0, f"left, the move would run into shot {clash.shot_id} of the same source"
        return add, (
            f"{row.source_in:.3f} -> {target / fps:.3f} s of the source (-{add} frame(s); the "
            f"word starts at {row.onset_starts:.2f} s)"
        )

    @staticmethod
    def _clash(windows: list[Window], own: str, begin: int, end: int) -> Window | None:
        """A window of another shot that the frames `begin` to `end` would run into."""
        return next(
            (w for w in windows if w.shot_id != own and w.first < end and begin < w.last), None
        )

    @staticmethod
    def _write(
        entry: dict[str, object], moved: tuple[int, int], was: tuple[int, int], fps: int
    ) -> None:
        """Only the fields that carry a moved edge are rewritten."""
        first, last = moved
        if first != was[0]:
            entry["in_s"] = round(first / fps, 4)
        if "out_s" in entry:
            if last != was[1]:
                entry["out_s"] = round(last / fps, 4)
        else:
            entry["frames"] = last - first


def snap_reel(
    edit: ReelEdit, plan: RenderPlan, analyser: TailAnalyser, settings: TailSettings, out: Path
) -> list[str]:
    """Writes the snapped copy of `edit.path` to the new file `out`; the input is never touched."""
    if out.exists():
        raise CutError(f"{out} exists; ffkit never overwrites a file")
    document = json.loads(edit.path.read_text(encoding="utf-8"))
    lines = CutSnapper(analyser, settings).snap(edit, plan, document)
    if out.resolve().parent != edit.path.resolve().parent:
        _absolute(document, edit.path.resolve().parent)
    write_new(out, document)
    return [*lines, str(out)]


def _absolute(document: dict[str, object], base: Path) -> None:
    """Paths in a reel are read from its own folder, so a copy elsewhere must name them in full."""

    def full(text: str) -> str:
        return str(base / text) if not Path(text).is_absolute() else text

    sources = document["sources"]
    assert isinstance(sources, dict)
    for key, value in sources.items():
        sources[key] = full(value)
    for row in document.get("beds", []):  # type: ignore[attr-defined]
        row["file"] = full(row["file"])
    captions = document.get("captions")
    if isinstance(captions, dict):
        for key in ("file", "fonts_dir"):
            if key in captions:
                captions[key] = full(captions[key])
