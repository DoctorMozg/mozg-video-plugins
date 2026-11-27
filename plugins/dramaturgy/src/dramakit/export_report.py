"""What the export command says of a run: a few lines for a person, or a summary as JSON."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.export_carry import Carried
from dramakit.export_model import WHOLE_PACKAGE, Export, ExportKind, ExportProblem
from dramakit.text import counted

NOTHING_TO_GENERATE = ExportProblem(
    WHOLE_PACKAGE,
    "the package asks for nothing to generate, and a generation plan holds one request at least",
)
_ENTRY_NOUNS = {"shots": "shot", "stems": "stem", "cues": "cue"}


def blocking(export: Export) -> tuple[ExportProblem, ...]:
    """Why an export cannot be written; a plan of no request has no problem of its own."""
    if export.ok and export.is_empty:
        return (NOTHING_TO_GENERATE,)
    return export.problems


@dataclass(frozen=True)
class ExportReport:
    """The outcome of one export: the file it was meant for, and why it could not be written."""

    package_id: str
    out: str
    export: Export
    # The requests the plan repeats from the export before it; none for any other document.
    carried: Carried | None = None

    @property
    def problems(self) -> tuple[ExportProblem, ...]:
        return blocking(self.export)

    @property
    def written(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict[str, object]:
        return {
            "out": self.out,
            "kind": self.export.kind.value,
            "package_id": self.package_id,
            "written": self.written,
            "counts": dict(self.export.counts),
            "left_out": [part.as_dict() for part in self.export.left_out],
            "problems": [problem.as_dict() for problem in self.problems],
        } | self._told_entries()

    def _told_entries(self) -> dict[str, object]:
        """What the export says besides the counts, left out of the summary where there is none."""
        told: dict[str, object] = {}
        if self.export.notes:
            told["notes"] = [note.as_dict() for note in self.export.notes]
        if self.carried is not None:
            found = {"from": str(self.carried.earlier), "requests": list(self.carried.requests)}
            told["carried_over"] = found
        return told

    def text(self) -> str:
        lines = [self._headline(), *(problem.line for problem in self.problems)]
        lines.extend(f"left out {part.path}: {part.reason}" for part in self.export.left_out)
        if self.written:
            lines.extend(f"note {note.line}" for note in self.export.notes)
        if self.carried is not None and self.written:
            lines.append(
                f"carried over from {self.carried.earlier}: {', '.join(self.carried.requests)}; "
                "the same endpoint and input, so their takes and verdicts stay with them"
            )
        return "\n".join(lines)

    def _headline(self) -> str:
        subject = f"the {self.export.kind.label} of {self.package_id}"
        if self.written:
            return f"wrote {self.out}: {subject}, {_counts_text(self.export)}"
        found = counted(len(self.problems), "problem")
        return f"did not write {self.out}: {subject} cannot be made ({found})"


def _counts_text(export: Export) -> str:
    counts = dict(export.counts)
    if export.kind is ExportKind.ASSEMBLY_MANIFEST:
        return ", ".join(counted(counts[name], noun) for name, noun in _ENTRY_NOUNS.items())
    total = counted(counts.pop("requests"), "request")
    kinds = ", ".join(f"{number} {kind}" for kind, number in counts.items() if number)
    return f"{total} ({kinds})"
