"""A file made on this machine from a file a call fetched, such as a crop of a take. It rides on a
note row, as a pick does, so an older falkit reads no damage; the export ties it to its call.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, get_args

from falkit.text import quoted
from falkit.validate import is_sha256, is_whole

DERIVED_TOPIC = "derived"

How = Literal["crop", "trim", "scale", "retime"]
HOWS: tuple[How, ...] = get_args(How)


@dataclass(frozen=True)
class DerivedFile:
    """The file, its source among the files of the call, and what was done to the source."""

    tool_use_id: str
    path: str
    size: int
    sha256: str
    from_sha256: str
    how: How

    def __post_init__(self) -> None:
        if not self.tool_use_id.strip() or not self.path.strip():
            raise ValueError("tool_use_id and path must be texts")
        if not is_whole(self.size) or self.size < 1:
            raise ValueError(f"bytes must be a whole number of 1 or more, got {quoted(self.size)}")
        if not (is_sha256(self.sha256) and is_sha256(self.from_sha256)):
            raise ValueError("sha256 and from_sha256 must be SHA-256 hex digests")
        if self.sha256 == self.from_sha256:
            raise ValueError("the file has the bytes of its source, so nothing was derived")
        if self.how not in HOWS:
            raise ValueError(f"how must be one of {', '.join(HOWS)}, got {quoted(self.how)}")

    def row_fields(self) -> dict[str, object]:
        return {
            "tool_use_id": self.tool_use_id,
            "path": self.path,
            "bytes": self.size,
            "sha256": self.sha256,
            "from_sha256": self.from_sha256,
            "how": self.how,
        }

    def as_file(self) -> dict[str, object]:
        """The file as the generation-ledger contract holds it."""
        return {
            "path": self.path,
            "bytes": self.size,
            "sha256": self.sha256,
            "derived_from": {"sha256": self.from_sha256, "how": self.how},
        }


def derived_of_row(fields: Mapping[str, object]) -> DerivedFile:
    """The derived file a note row holds; ValueError says why the row cannot be one."""
    call, path, size, sha, source, how = (
        fields.get(name)
        for name in ("tool_use_id", "path", "bytes", "sha256", "from_sha256", "how")
    )
    if not (isinstance(call, str) and isinstance(path, str) and isinstance(size, int)):
        raise ValueError("tool_use_id and path must be texts and bytes a whole number")
    if not (isinstance(sha, str) and isinstance(source, str) and how in HOWS):
        raise ValueError(f"sha256, from_sha256 and how ({', '.join(HOWS)}) must be given")
    return DerivedFile(call, path, size, sha, source, how)
