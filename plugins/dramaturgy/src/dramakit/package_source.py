"""What the command read of the package and script files, for checks that hold them to the text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from dramakit.validate import require_text

_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SuppliedScript:
    """The file the brief records as the user's own script, as the command read it."""

    file: str
    sha256: str
    text: str

    def __post_init__(self) -> None:
        require_text(self.file, "the file of a supplied script")
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError(
                f"the hash of a supplied script must be 64 lower-case hex digits, "
                f"got {self.sha256!r}"
            )


@dataclass(frozen=True)
class UnreadScript:
    """The file the brief records as the user's script, which the command could not read; that
    is a finding of the check, not a failed command, as the brief names the file.
    """

    file: str
    problem: str

    def __post_init__(self) -> None:
        require_text(self.file, "the file of a supplied script")
        require_text(self.problem, "the problem with a supplied script")


@dataclass(frozen=True)
class PackageSource:
    """The package file as decoded JSON, the hash of the bytes of the script file it names, and
    the supplied script the brief records, when it records one.
    """

    document: object
    script_sha256: str
    supplied: SuppliedScript | UnreadScript | None = None

    def __post_init__(self) -> None:
        if not _SHA256.fullmatch(self.script_sha256):
            raise ValueError(
                f"the hash of the script file must be 64 lower-case hex digits, "
                f"got {self.script_sha256!r}"
            )

    @classmethod
    def of(
        cls,
        document: object,
        script: bytes,
        supplied: SuppliedScript | UnreadScript | None = None,
    ) -> PackageSource:
        if not isinstance(script, bytes):
            raise ValueError(f"the script file must be given as bytes, got {type(script).__name__}")
        return cls(document, hashlib.sha256(script).hexdigest(), supplied)
