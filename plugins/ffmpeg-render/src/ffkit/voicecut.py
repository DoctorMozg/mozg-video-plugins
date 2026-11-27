"""The voice of a reel edit on the output timeline, before any music: the source audio of every
voiced shot (J and L leads and tails included) at its output time, silence under the rest. This is
the recording `captions check --audio` asks for and the best one to transcribe."""

from __future__ import annotations

import logging
from pathlib import Path

from ffkit.cards import Window
from ffkit.errors import RenderError
from ffkit.mediarun import ToolError, run_tool
from ffkit.plan import RenderPlan
from ffkit.reelwindows import ReelWindows
from ffkit.render import STDERR_SHOWN, timeout_for

LOG = logging.getLogger(__name__)

STEM_RATE = 16000


class VoiceCutter:
    def __init__(self, windows: ReelWindows, plan: RenderPlan, program: str = "ffmpeg") -> None:
        self._spans = windows.voice_spans()
        self._plan = plan
        self._program = program

    def write(self, out: Path) -> None:
        """A mono WAV as long as the film, at a path that does not exist yet."""
        if out.exists():
            raise RenderError(f"{out} exists; ffkit never overwrites a file")
        total = self._plan.seconds
        files = list(dict.fromkeys(path for path, _ in self._spans))
        argv = [self._program, "-nostdin", "-nostats", "-v", "error", "-n"]
        for path in files:
            argv += ["-i", str(path)]
        argv += ["-filter_complex", self._graph(files, total), "-map", "[voice]"]
        argv += ["-map_metadata", "-1", "-c:a", "pcm_s16le", str(out)]
        LOG.info("voice cut: %d voiced shot(s), %.2f s", len(self._spans), total)
        try:
            run_tool(argv, timeout_for(total))
        except ToolError as error:
            out.unlink(missing_ok=True)
            reason = error.stderr.strip()[-STDERR_SHOWN:] if error.kind == "exit" else str(error)
            raise RenderError(
                f"ffmpeg failed making the voice cut of {total:g} s: {reason}"
            ) from error

    def _graph(self, files: list[Path], total: float) -> str:
        chains, labels, cursor = [], [], 0.0
        for number, (path, window) in enumerate(self._spans):
            gap = window.offset - cursor
            if gap > 0:
                chains.append(self._silence(f"g{number}", gap))
                labels.append(f"[g{number}]")
            chains.append(self._take(files.index(path), number, window))
            labels.append(f"[t{number}]")
            cursor = max(cursor, window.offset) + window.source_out - window.source_in
        chains.append(self._silence("tail", max(total - cursor, 0.0) + 1.0))
        labels.append("[tail]")
        chains.append(
            f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1,atrim=end={total:.6f},"
            f"asetpts=PTS-STARTPTS[voice]"
        )
        return ";".join(chains)

    @staticmethod
    def _silence(label: str, seconds: float) -> str:
        return f"anullsrc=r={STEM_RATE}:cl=mono,atrim=end={seconds:.6f}[{label}]"

    @staticmethod
    def _take(index: int, number: int, window: Window) -> str:
        return (
            f"[{index}:a:0]atrim=start={window.source_in:.6f}:end={window.source_out:.6f},"
            f"asetpts=PTS-STARTPTS,aresample={STEM_RATE},aformat=channel_layouts=mono[t{number}]"
        )
