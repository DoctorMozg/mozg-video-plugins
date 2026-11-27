"""One change dvr-init proposes, and the plan that holds them: what is checked and how it shows."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dvrkit.init_files import digest, unified_diff
from dvrkit.report import clipped, one_line

# A path or a note comes from a file or an error message, so it is cut before it is shown.
MAX_SHOWN = 120
INDENT = " " * 10


class State(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    SAME = "same"
    BLOCKED = "blocked"


_TAGS = {
    State.CREATE: "[create ]",
    State.UPDATE: "[update ]",
    State.SAME: "[same   ]",
    State.BLOCKED: "[BLOCKED]",
}


@dataclass(frozen=True)
class Item:
    """One file and the text it would hold; `before` is None when the file does not exist."""

    id: str
    title: str
    path: Path
    state: State
    before: str | None = None
    after: str | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("an item needs an id")
        self._check_text()
        object.__setattr__(self, "note", one_line(self.note))

    def _check_text(self) -> None:
        kind = self.state.value
        if self.state is State.BLOCKED:
            if self.after is not None:
                raise ValueError("a blocked item has no text to write")
            if not self.note.strip():
                raise ValueError("a blocked item must say why")
            return
        if self.state is State.CREATE:
            if self.before is not None:
                raise ValueError("a create item has no text before")
        elif self.state is State.UPDATE and self.before is None:
            raise ValueError("an update item needs the text before")
        if self.state is not State.SAME and self.after is None:
            raise ValueError(f"a {kind} item needs the text to write")
        if self.state is State.UPDATE and self.after == self.before:
            raise ValueError("an update item must change the text")
        if self.state is State.SAME and self.after != self.before:
            raise ValueError("a same item must keep the text as it is")

    @property
    def to_write(self) -> str | None:
        """The text a create or an update would write; None when the item changes nothing."""
        return self.after if self.state in (State.CREATE, State.UPDATE) else None

    @property
    def digest(self) -> str | None:
        """What an approval names; only a change to write has one."""
        text = self.to_write
        return None if text is None else digest(self.id, self.path, text)

    @property
    def diff(self) -> str:
        text = self.to_write
        return "" if text is None else unified_diff(self.path, self.before, text)

    def render(self) -> list[str]:
        lines = [f"{_TAGS[self.state]} {self.id}: {clipped(str(self.path), MAX_SHOWN)}"]
        lines.append(f"{INDENT}{clipped(self.title, MAX_SHOWN)}")
        if self.note:
            lines.append(f"{INDENT}{clipped(self.note, 2 * MAX_SHOWN)}")
        if self.digest is not None:
            lines.append(f"{INDENT}approve with: {self.id}={self.digest}")
        # The diff is not indented, so that it can be copied as it is.
        lines.extend(self.diff.splitlines())
        return lines

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "path": str(self.path),
            "state": self.state.value,
            "digest": self.digest,
            "note": self.note,
            "diff": self.diff,
        }


@dataclass(frozen=True)
class Plan:
    """The items for one scope of one project."""

    scope: str
    project_dir: Path
    items: tuple[Item, ...]

    def __post_init__(self) -> None:
        if not self.scope.strip():
            raise ValueError("a plan needs a scope")
        if not self.project_dir.is_absolute():
            raise ValueError(f"project_dir must be an absolute path, got {str(self.project_dir)!r}")
        for item_id, count in Counter(item.id for item in self.items).items():
            if count > 1:
                raise ValueError(f"item ids must be unique, got {item_id!r} twice")

    def item(self, item_id: str) -> Item | None:
        return next((item for item in self.items if item.id == item_id), None)

    @property
    def exit_code(self) -> int:
        """1 when an item is blocked: it needs a person, and a retry will not change it."""
        return 1 if any(item.state is State.BLOCKED for item in self.items) else 0

    def summary(self) -> str:
        counts = Counter(item.state for item in self.items)
        return "plan: " + ", ".join(f"{counts[state]} {state.value}" for state in State)

    def render(self) -> str:
        header = f"plan: scope {self.scope}, project {clipped(str(self.project_dir), MAX_SHOWN)}"
        blocks = ["\n".join(item.render()) for item in self.items]
        return "\n\n".join([header, *blocks, self.summary()])

    def as_dict(self) -> dict[str, object]:
        return {
            "scope": self.scope,
            "project_dir": str(self.project_dir),
            "ok": self.exit_code == 0,
            "items": [item.as_dict() for item in self.items],
        }

    def as_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2)
