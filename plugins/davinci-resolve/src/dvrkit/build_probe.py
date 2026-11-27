"""Sorts the traps ledger by what is known about one Resolve build."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from dvrkit.traps import Trap, is_build_number


@dataclass(frozen=True)
class BuildView:
    build: str
    confirmed: tuple[Trap, ...]
    gone: tuple[Trap, ...]
    elsewhere: tuple[Trap, ...]
    unchecked: tuple[Trap, ...]

    @property
    def checked_here(self) -> int:
        return len(self.confirmed) + len(self.gone)

    def render(self, *, everything: bool = False) -> str:
        """The counts, then the entries to re-verify; unchecked ones only when asked for."""
        lines = [
            f"Resolve build {self.build}: {len(self.confirmed)} confirmed, {len(self.gone)} gone, "
            f"{len(self.elsewhere)} checked only on other builds, {len(self.unchecked)} unchecked"
        ]
        sections = [
            ("Gone on this build, the trap may be fixed:", self.gone),
            ("Checked only on other builds, verify before relying on them:", self.elsewhere),
        ]
        if everything:
            sections.append(("Never checked on any build:", self.unchecked))
        for title, traps in sections:
            if traps:
                lines += ["", title, *(f"  {trap.id}: {trap.symbol}" for trap in traps)]
        return "\n".join(lines)


def classify(traps: Iterable[Trap], build: str) -> BuildView:
    """A trap is confirmed or gone on `build` when it has a note for it, else it is unknown."""
    if not is_build_number(build):
        raise ValueError(f"{build!r} is not a dotted build number such as 21.1.1.10")
    confirmed: list[Trap] = []
    gone: list[Trap] = []
    elsewhere: list[Trap] = []
    unchecked: list[Trap] = []
    for trap in traps:
        verdicts = {note.version: note.verdict for note in trap.builds}
        if verdicts.get(build) == "confirmed":
            confirmed.append(trap)
        elif verdicts.get(build) == "gone":
            gone.append(trap)
        elif verdicts:
            elsewhere.append(trap)
        else:
            unchecked.append(trap)
    return BuildView(build, tuple(confirmed), tuple(gone), tuple(elsewhere), tuple(unchecked))
