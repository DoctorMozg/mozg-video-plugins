"""Where the files of the requests land in the folder of the film, one folder for each kind."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import replace

from dramakit.export_requests import Request, RequestKind

LOG = logging.getLogger(__name__)

PLATES = "media/plates"
FRAMES = "media/frames"
TAKES = "media/takes"
VOICE = "media/audio/voice"
MUSIC = "media/audio/music"
AMBIENCE = "media/audio/ambience"


def out_of(request: Request, frames: frozenset[str]) -> str:
    """The `out` of a request: a drawn first or last frame is no plate, and each shot has a folder
    of its own, since every take of it is kept beside its last frame.
    """
    match request.kind:
        case RequestKind.IMAGE:
            return FRAMES if request.id in frames else PLATES
        case RequestKind.VIDEO:
            return f"{TAKES}/{request.id}"
        case RequestKind.SPEECH:
            return VOICE
        case RequestKind.MUSIC:
            return MUSIC
        case RequestKind.SOUND:
            return AMBIENCE


def placed(requests: Iterable[Request], frames: frozenset[str]) -> list[Request]:
    """The requests in the same order, each with the folder for its files."""
    found = [replace(request, out=out_of(request, frames)) for request in requests]
    LOG.debug("%d requests placed in the folder of the film", len(found))
    return found
