"""Runs Rhubarb Lip Sync on a voice line and hands back its mouth cues as a lipsync action."""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

from animkit.errors import AnimError
from animkit.lipsync import BASIC_MOUTHS, EXTENDED_MOUTHS, read_cues
from animkit.mediarun import Runner, ToolError, run_tool
from animkit.scene_model import Part, SceneError

LOG = logging.getLogger(__name__)

# Rhubarb reads WAV and Ogg only and works at 16 kHz mono (Rhubarb Lip Sync 1.14.0 README).
SAMPLE_RATE = 16000
CONVERT_TIMEOUT_S = 120.0
# PocketSphinx runs slower than real time on long lines; a voice line of a shot is under a minute.
RHUBARB_TIMEOUT_S = 600.0


@dataclass(frozen=True)
class LipsyncRequest:
    audio: Path
    mouth: Part
    dialog: Path | None = None
    phonetic: bool = False
    at_s: float = 0.0


class Rhubarb:
    def __init__(
        self, program: str = "rhubarb", ffmpeg: str = "ffmpeg", run: Runner | None = None
    ) -> None:
        self._program = program
        self._ffmpeg = ffmpeg
        self._run = run

    def action(self, request: LipsyncRequest) -> dict[str, object]:
        """The lipsync action for the scene's actions list, with Rhubarb's cues inline."""
        missing = [mouth for mouth in BASIC_MOUTHS if mouth not in request.mouth.swaps]
        if missing:
            raise AnimError(
                f"part {request.mouth.id} has no mouth drawing {', '.join(missing)}; "
                "name its swaps A to F, with G, H and X as it has them"
            )
        if not request.audio.is_file():
            raise AnimError(f"the voice line {request.audio} is not a file")
        if request.dialog is not None and not request.dialog.is_file():
            raise AnimError(f"the dialog text {request.dialog} is not a file")
        extended = "".join(m for m in EXTENDED_MOUTHS if m in request.mouth.swaps)
        with tempfile.TemporaryDirectory(prefix="animkit-lipsync-") as folder:
            wav = Path(folder) / "voice.wav"
            self._tool(
                [self._ffmpeg, "-v", "error", "-nostdin", "-i", str(request.audio), "-vn",
                 "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(wav)],
                CONVERT_TIMEOUT_S,
            )  # fmt: skip
            argv = [self._program, "-q", "-f", "json", "--extendedShapes", extended]
            if request.dialog is not None:
                argv += ["-d", str(request.dialog)]
            if request.phonetic:
                argv += ["-r", "phonetic"]
            LOG.info("rhubarb on %s with extended shapes %r", request.audio, extended)
            written = self._tool([*argv, str(wav)], RHUBARB_TIMEOUT_S)
        try:
            raw = json.loads(written)["mouthCues"]
            read_cues(raw, "mouthCues")
        except (ValueError, KeyError, TypeError, SceneError) as error:
            raise AnimError(
                f"rhubarb wrote no usable mouth cues for {request.audio}: {error}"
            ) from error
        return {"do": "lipsync", "part": request.mouth.id, "at": request.at_s, "cues": raw}

    def _tool(self, argv: list[str], timeout_s: float) -> str:
        try:
            return run_tool(argv, timeout_s, run=self._run).stdout_text
        except ToolError as error:
            hint = ""
            if error.kind == "missing" and error.program == Path(self._program).name:
                hint = "; `animkit doctor` gives the install line"
            raise AnimError(f"{error}{hint}") from error
