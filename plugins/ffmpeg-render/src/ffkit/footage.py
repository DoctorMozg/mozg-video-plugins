"""Footage windows in seconds. A bound footage shot states its range as frames of the clip at the
clip's own rate (the assembly-manifest contract and `dvr-manifest bind` count them so), which is
not the timeline's rate for a 25 fps camera on a 24 fps timeline; the render reads seconds."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction

from ffkit.manifest import Manifest, Shot
from ffkit.probe import MediaFacts

LOG = logging.getLogger(__name__)


def footage_in_seconds(manifest: Manifest, probe: Callable[[Shot], MediaFacts]) -> Manifest:
    """The manifest with the frame ranges of its usable footage shots turned into seconds at the
    rate of each clip; a clip that states no rate keeps the timeline's, as before."""
    timeline = Fraction(str(manifest.project.fps))
    shots = []
    for shot in manifest.shots:
        if shot.origin != "footage" or shot.source_frames is None or not shot.usable:
            shots.append(shot)
            continue
        rate = probe(shot).fps or timeline
        first, last = shot.source_frames
        LOG.info("footage %s: frames %d-%d of a %s fps clip", shot.shot_id, first, last, rate)
        shots.append(
            replace(
                shot,
                source_frames=None,
                source_seconds=(float(first / rate), float(last / rate)),
            )
        )
    return replace(manifest, shots=tuple(shots))
