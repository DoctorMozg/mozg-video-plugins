"""Names for everything one run puts into a project, so a run is found and left alone as a whole."""

from __future__ import annotations

import re
from dataclasses import dataclass

RUN_PATTERN = re.compile(r"[a-z0-9]{1,12}")
PREFIX_PATTERN = re.compile(r"[a-z0-9]{1,8}")
ROLE_PATTERN = re.compile(r"[a-z0-9]+( [a-z0-9]+)*")
MAX_ROLE_LENGTH = 24


@dataclass(frozen=True)
class RunNames:
    """A run's bin and timeline names; a shared prefix lets the user find and delete a run."""

    run: str
    prefix: str = "dvr"

    def __post_init__(self) -> None:
        if not RUN_PATTERN.fullmatch(self.run):
            raise ValueError(f"run name {self.run!r} must be 1 to 12 lower-case letters or digits")
        if not PREFIX_PATTERN.fullmatch(self.prefix):
            raise ValueError(
                f"name prefix {self.prefix!r} must be 1 to 8 lower-case letters or digits"
            )

    @property
    def bin(self) -> str:
        return f"{self.prefix} {self.run}"

    def timeline(self, role: str) -> str:
        """The name of the run's timeline for a role such as `cut` or `reel music`."""
        if len(role) > MAX_ROLE_LENGTH or not ROLE_PATTERN.fullmatch(role):
            raise ValueError(
                f"timeline role {role!r} must be lower-case words of letters or digits, "
                f"separated by single spaces, up to {MAX_ROLE_LENGTH} characters"
            )
        return f"{self.bin} {role}"
