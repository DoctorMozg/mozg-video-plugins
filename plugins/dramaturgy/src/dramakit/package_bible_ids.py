"""CHR-012: the bible gives each character, look, location, prop and asset an id of its own."""

from __future__ import annotations

import logging

from dramakit.findings import Issue
from dramakit.package_ids import IdGroup, repeated
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)


def bible_ids(subject: Subject) -> list[Issue]:
    """An asset shows a character, a look, a location or a prop by one id, so those share a set."""
    package = subject.package
    subjects = [
        IdGroup("characters", "character", package.characters),
        IdGroup("locations", "location", package.locations),
        IdGroup("props", "prop", package.props),
        *(
            IdGroup(f"characters[{place}].looks", "look", character.looks)
            for place, character in enumerate(package.characters)
        ),
    ]
    assets = [IdGroup("assets", "asset", package.assets)]
    if not any(group.records for group in (*subjects, *assets)):
        raise Unavailable("the package lists no character, location, prop or asset")
    issues = [
        *repeated(subjects, "the characters, locations, props and looks together"),
        *repeated(assets, "its list"),
    ]
    LOG.debug("%s: %d ids taken twice in the bible", package.package_id, len(issues))
    return issues
