"""A video among a request's inputs, shown to the judge as one strip of frames."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from falkit.config import MAX_DOWNLOAD_BYTES, SCAN_TIMEOUT_SECONDS
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.judge_contact import CELL_WIDTH
from falkit.judge_files import ReferenceFile
from falkit.media_look import look_at
from falkit.text import clipped

LOG = logging.getLogger(__name__)

# One picture of eight frames keeps the sheet small however long the reference runs.
FRAMES = 8
_COLUMNS = 4
_ROWS = 2


def video_strips(
    references: Sequence[ReferenceFile], folder: Path, runner: ProcessRunner
) -> list[ReferenceFile]:
    """The references with each video one replaced by its strip; a strip that cannot be drawn
    leaves the reference with the reason, so the sheet says so."""
    return [_strip(ref, folder, runner) if ref.video is not None else ref for ref in references]


def _strip(ref: ReferenceFile, folder: Path, runner: ProcessRunner) -> ReferenceFile:
    video = ref.video
    assert video is not None
    look = look_at(video, MAX_DOWNLOAD_BYTES, runner)
    seconds = None if look.found is None else look.found.probe.duration_s
    if seconds is None or seconds <= 0:
        return replace(ref, problem=f"{video.name} is a video whose length cannot be read")
    target = folder / f"reference-{ref.label}-strip.png"
    graph = (
        f"fps={FRAMES}/{seconds:.6f},scale=min({CELL_WIDTH}\\,iw):-2,"
        f"tile={_COLUMNS}x{_ROWS}:padding=3:color=black"
    )
    command = [
        FFMPEG,
        *["-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(video)],
        *["-an", "-sn", "-dn", "-vf", graph, "-frames:v", "1", "-update", "1", "-y", str(target)],
    ]
    done = runner.run(command, SCAN_TIMEOUT_SECONDS)
    if done.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        LOG.warning("no strip of the reference video %s: %s", video.name, reason)
        return replace(ref, problem=f"{video.name} is a video whose frames could not be drawn")
    step = seconds / FRAMES
    shown = (
        f"video: {FRAMES} frames from 0.00 s to {step * (FRAMES - 1):.2f} s of {seconds:.2f} s, "
        "every grid read row by row, left to right"
    )
    LOG.info("the reference video %s is drawn as %s", video.name, target.name)
    return replace(ref, path=target, problem=None, frames=shown)
