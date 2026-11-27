"""The clip inventory and the transcript as text, one line to a clip or a segment."""

from __future__ import annotations

from collections.abc import Sequence

from dramakit.footage_inventory import FORMAT_LIST, Inventory, LeftOut
from dramakit.footage_merge import Placement, Written
from dramakit.footage_transcript import Segment, Transcript
from dramakit.package import Clip
from dramakit.text import counted
from dramakit.validate import require_text

_UNKNOWN = "-"


def inventory_text(inventory: Inventory, source: str) -> str:
    """The headline, then the clips, then the files that gave no clip and why."""
    require_text(source, "source")
    lines = [_inventory_headline(inventory, source)]
    if inventory.clips:
        lines += ["", "clips:", *_clip_rows(inventory.clips)]
    if inventory.not_probed:
        lines += ["", "not probed, so not a clip:", *_not_probed_rows(inventory)]
    if inventory.not_footage:
        lines += ["", "not footage, so not a clip:", *_reason_rows(inventory.not_footage)]
    return "\n".join(lines)


def written_text(written: Written) -> str:
    """What became of each clip of the inventory in the package, and what the package now holds."""
    clips, added = counted(len(written.merged.footage), "clip"), written.merged.added
    outcome = f"{added} added" if added else "nothing added, the file is as it was"
    return "\n".join(
        [
            f"into {written.package}:",
            *(f"  {_placement_text(each)}" for each in written.merged.placements),
            f"footage of {written.package}: {clips}, {outcome}",
        ]
    )


def transcript_text(transcript: Transcript, source: str) -> str:
    """The headline, then a line for each segment with its start and end in seconds."""
    require_text(source, "source")
    headline = _transcript_headline(transcript, source)
    if not transcript.segments:
        return f"{headline}\nthe file holds no speech"
    number_width = len(str(len(transcript.segments)))
    time_width = len(f"{transcript.end_s:.3f}")
    rows = [
        _segment_row(index, segment, number_width, time_width)
        for index, segment in enumerate(transcript.segments, start=1)
    ]
    return "\n".join([headline, "", *rows])


def _placement_text(placement: Placement) -> str:
    renamed = placement.id != placement.source_id
    if placement.added:
        note = f" ({placement.source_id} is the id of another clip)" if renamed else ""
        return f"added {placement.id}{note}"
    file = f"the file of {placement.source_id}" if renamed else "the file"
    return f"kept {placement.id} ({file} is in footage already)"


def _inventory_headline(inventory: Inventory, source: str) -> str:
    return (
        f"{source}: {inventory.format} inventory, {counted(len(inventory.clips), 'clip')}, "
        f"{len(inventory.not_probed)} not probed, {len(inventory.not_footage)} not footage"
    )


def _clip_rows(clips: Sequence[Clip]) -> list[str]:
    cells = [(clip.id, f"{clip.duration_s:g} s", _fps(clip), _audio(clip)) for clip in clips]
    widths = [max(len(cell) for cell in column) for column in zip(*cells, strict=True)]
    return [
        "  "
        + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        + f"  {clip.file}"
        for row, clip in zip(cells, clips, strict=True)
    ]


def _fps(clip: Clip) -> str:
    return _UNKNOWN if clip.fps is None else f"{clip.fps:g} fps"


def _audio(clip: Clip) -> str:
    if clip.has_audio is None:
        return _UNKNOWN
    return "audio" if clip.has_audio else "no audio"


def _not_probed_rows(inventory: Inventory) -> list[str]:
    if inventory.format != FORMAT_LIST:
        return _reason_rows(inventory.not_probed)
    # A plain list gives no file a duration, so that is told once and not at every file.
    files = [f"    {each.file}" for each in inventory.not_probed]
    return [f"  {inventory.not_probed[0].reason}", *files]


def _reason_rows(left_out: Sequence[LeftOut]) -> list[str]:
    return [f"  {each.file}: {each.reason}" for each in left_out]


def _transcript_headline(transcript: Transcript, source: str) -> str:
    return (
        f"{source}: {transcript.format}, {counted(len(transcript.segments), 'segment')}, "
        f"{counted(transcript.word_count, 'timed word')}, ends at {transcript.end_s:g} s"
    )


def _segment_row(index: int, segment: Segment, number_width: int, time_width: int) -> str:
    times = f"{segment.start:{time_width}.3f} - {segment.end:{time_width}.3f}"
    return f"{index:>{number_width}}  {times}  {segment.text}".rstrip()
