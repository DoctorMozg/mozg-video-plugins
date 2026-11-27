"""Pictures made by ffmpeg for the colour check: a colourful source and three edits of it."""

from __future__ import annotations

import atexit
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# ffmpeg 6.1.1 on 2026-11-02 measured SATAVG 62.3 for the source, 4.78 for the bleached edit
# (8 % kept) and 0 for the grey one.
SOURCE_SATURATION = 62.3333
BLEACHED_SHARE = 0.08


@dataclass(frozen=True)
class Plates:
    source: Path
    # 90 % of the source's saturation: an edit that kept its colour.
    kept: Path
    bleached: Path
    grey: Path


def _ffmpeg(*args: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *args]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)


@lru_cache(maxsize=1)
def plates() -> Plates:
    """The shared pictures are made on first use and removed when the test run ends."""
    root = Path(tempfile.mkdtemp(prefix="fal-colour-plates-"))
    atexit.register(shutil.rmtree, root, True)
    source = root / "source.png"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(source))
    edits = {"kept": "0.9", "bleached": str(BLEACHED_SHARE), "grey": "0"}
    for name, share in edits.items():
        _ffmpeg("-i", str(source), "-vf", f"hue=s={share}", str(root / f"{name}.png"))
    return Plates(source, root / "kept.png", root / "bleached.png", root / "grey.png")


@dataclass(frozen=True)
class GroundPlates:
    """Edits of `plates().source` that put a colourful subject on a plain grey ground."""

    # The subject kept its colours, on a ground that fades from darker to lighter grey.
    kept: Path
    # The subject was drawn nearly grey; the ground is as before.
    bleached: Path
    # The subject is nearly grey on a ground more colourful than it.
    on_colour: Path


GREY_GROUND = "gradients=s=192x108:c0=0x707070:c1=0x909090:x0=0:y0=0:x1=0:y1=108:d=1"
ORANGE_GROUND = "color=c=0xd08040:s=192x108:d=1"


def _subject_on_ground(root: Path, name: str, subject: str, ground: str = GREY_GROUND) -> Path:
    # A quarter of the picture is subject, so the ground dominates the whole-picture mean.
    graph = f"[1]scale=96:54,{subject}[s];[0][s]overlay=48:27"
    path = root / f"{name}.png"
    command = ["-f", "lavfi", "-i", ground, "-i", str(plates().source)]
    _ffmpeg(*command, "-filter_complex", graph, "-frames:v", "1", str(path))
    return path


@lru_cache(maxsize=1)
def ground_plates() -> GroundPlates:
    """Made on first use, beside the shared plates, and removed with them."""
    root = plates().source.parent
    return GroundPlates(
        kept=_subject_on_ground(root, "ground-kept", "null"),
        bleached=_subject_on_ground(root, "ground-bleached", "hue=s=0.08"),
        on_colour=_subject_on_ground(root, "ground-on-colour", "hue=s=0.08", ORANGE_GROUND),
    )
