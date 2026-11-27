"""Makes one test clip: ffmpeg writes a staging file that is checked, then placed."""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from dvrkit.cli_io import part_path
from dvrkit.commands import BytesRunner
from dvrkit.report import clipped
from dvrkit.testmedia_facts import ClipFacts, claim_problems, read_facts
from dvrkit.testmedia_files import (
    FreeSpace,
    free_bytes,
    place_without_replacing,
    refuse_taken,
    require_room,
    require_written,
    sha256_of,
)
from dvrkit.testmedia_kinds import ClipError, ClipPlan, require_instance
from dvrkit.testmedia_recipe import (
    DEFAULT_FONTS,
    FontPaths,
    build_command,
    ffmpeg_timeout,
    truncate_clip,
)
from dvrkit.testmedia_tools import run_media_tool

LOG = logging.getLogger(__name__)

CLIP_SUFFIX = ".mp4"


class ClipMismatchError(ClipError):
    """A finished file does not keep the claims of its kind; the message lists each difference."""


@dataclass(frozen=True)
class MadeClip:
    path: Path
    plan: ClipPlan
    facts: ClipFacts
    sha256: str
    size: int


class ClipMaker:
    """Writes clips one at a time; ffmpeg, ffprobe and the disk check can be swapped for fakes."""

    def __init__(
        self,
        fonts: FontPaths = DEFAULT_FONTS,
        run: BytesRunner = subprocess.run,
        free_space: FreeSpace = free_bytes,
    ) -> None:
        self._fonts = require_instance(fonts, FontPaths, "fonts")
        self._run = run
        self._free_space = free_space

    def check_ready(self, folder: Path) -> None:
        """Fails early on a missing font or a nearly full disk, before anything is written."""
        require_instance(folder, Path, "folder")
        self._fonts.require()
        require_room(folder, self._free_space)

    def make(self, plan: ClipPlan, target: Path) -> MadeClip:
        """Writes the clip of `plan` to `target`, which must not exist; the result is checked."""
        require_instance(plan, ClipPlan, "plan")
        require_instance(target, Path, "target")
        if target.suffix.lower() != CLIP_SUFFIX:
            raise ClipError(
                f"a clip is an MP4 file, so its name must end in {CLIP_SUFFIX}: {target.name}"
            )
        partial = part_path(target)
        refuse_taken(target)
        refuse_taken(partial)
        self.check_ready(target.parent)
        LOG.info("making %s as %s, %s", target.name, plan.kind.name, plan.scale.value)
        try:
            self._render(plan, target, partial)
            facts = self._verify(plan, target, partial)
            place_without_replacing(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return MadeClip(target, plan, facts, sha256_of(target), target.stat().st_size)

    def _render(self, plan: ClipPlan, target: Path, partial: Path) -> None:
        argv = build_command(plan, partial, self._fonts)
        run_media_tool(argv, ffmpeg_timeout(plan), self._run, f"make {target.name}")
        require_written(partial, target.name)
        if plan.kind.truncated:
            truncate_clip(partial)

    def _verify(self, plan: ClipPlan, target: Path, partial: Path) -> ClipFacts:
        facts = read_facts(partial, self._run)
        problems = claim_problems(facts, plan.expected())
        if problems:
            LOG.warning("%s breaks its claims: %s", target.name, problems)
            raise ClipMismatchError(
                clipped(
                    f"{target.name} ({plan.kind.name}) breaks its claims: {'; '.join(problems)}"
                )
            )
        return facts
