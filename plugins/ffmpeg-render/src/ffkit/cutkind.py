"""What kind of cut ends a shot, from the plan alone: the render and the cut checks share it."""

from __future__ import annotations

from ffkit.plan import Piece

CONTIGUOUS = "contiguous"
MID_SENTENCE = "mid-sentence jump"
PHRASE_END = "phrase end"
# The next shot of the same source with voice starts within this many seconds of the cut: the
# speaker is still in the sentence. Heuristic, one clip, UNTESTED elsewhere.
SENTENCE_GAP_S = 1.5
# Two windows of one source this close are one stretch of sound.
JOIN_S = 0.02


def cut_kind(piece: Piece, after: Piece | None, rate: float, gap_s: float = SENTENCE_GAP_S) -> str:
    """How `piece` ends: into its own continuation, into another stretch of the same sentence,
    or at the end of a phrase (also the last shot, and a cut to another source)."""
    if after is None or piece.source is None or after.source is None:
        return PHRASE_END
    if piece.source.path != after.source.path:
        return PHRASE_END
    jump = after.seek_s - (piece.seek_s + piece.frames / rate)
    if abs(jump) < JOIN_S:
        return CONTIGUOUS
    return MID_SENTENCE if after.sound == "own" and abs(jump) < gap_s else PHRASE_END
