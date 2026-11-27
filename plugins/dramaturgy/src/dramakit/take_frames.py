"""One frame of the generator, the slack that the checks of takes allow in a length or a place."""

from __future__ import annotations

import logging

from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

# A cut lands on a frame, so a length is only as exact as one; the rate of a typical generator.
DEFAULT_FPS = 24


def frame_s(subject: Subject) -> float:
    """One frame of the generator of the brief, or of 24 fps when none of its profiles loads."""
    try:
        return 1 / subject.generator.output_fps
    except Unavailable as unknown:
        LOG.debug("%s: a frame of 1/%d s: %s", subject.package.package_id, DEFAULT_FPS, unknown)
        return 1 / DEFAULT_FPS
