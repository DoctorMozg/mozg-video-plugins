"""The questions of the brief that are still open: no value, and no reason recorded."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from dramakit.errors import PackageError
from dramakit.package import Brief
from dramakit.rules import Mode
from dramakit.text import counted, one_line


@dataclass(frozen=True)
class Exemption:
    """A field the brief need not answer or explain when `holds` is true of it."""

    field: str
    reason: str
    holds: Callable[[Brief], bool]


def _always(_brief: Brief) -> bool:
    return True


def _footage(brief: Brief) -> bool:
    return brief.mode is Mode.FOOTAGE


def _wordless(brief: Brief) -> bool:
    return brief.is_wordless


def _not_an_ad(brief: Brief) -> bool:
    return brief.family != "ad"


# Not questions: inputs the user brings, and what the mode or the speech of the piece leaves out.
EXEMPTIONS = (
    Exemption(
        "source_script", "an input the user brings, read by SCR-035 when it is there", _always
    ),
    Exemption("song", "an input the user brings, which PKG-012 asks of a music video", _always),
    Exemption("series", "written by dramakit series open on an episode of a series", _always),
    Exemption("register", "chosen only when the tone fits one of the five registers", _always),
    Exemption(
        "keywords",
        "the user names search words only when they want the upload text to use any",
        _always,
    ),
    Exemption(
        "allowances",
        "the user's words ask for a brand, a likeness, a vehicle or a lyric image only sometimes",
        _always,
    ),
    Exemption("style_line", "footage keeps the look of its clips", _footage),
    Exemption("palette", "footage keeps the colour of its clips", _footage),
    Exemption("style_family", "footage keeps the medium of its clips", _footage),
    Exemption("generator_profile", "footage generates nothing", _footage),
    Exemption("image_profile", "footage draws no reference plate", _footage),
    Exemption("voice_profile", "the piece is wordless", _wordless),
    Exemption("call_to_action", "only an ad asks the viewer for an action", _not_an_ad),
    Exemption("brand", "only an ad shows a brand kit", _not_an_ad),
    Exemption("legal", "the user brings legal lines only when the ad needs them", _always),
    Exemption("versions", "the user asks for cut-downs only sometimes", _always),
    Exemption("aspects", "the user asks for other aspect ratios only sometimes", _always),
)


@dataclass(frozen=True)
class NotAsked:
    field: str
    reason: str


@dataclass(frozen=True)
class Completeness:
    package_id: str
    family: str
    mode: Mode
    # Fields that hold a value; those with none, but an `assumptions` entry that starts with their
    # name; those with neither; and those with neither that this brief need not answer.
    answered: tuple[str, ...]
    explained: tuple[str, ...]
    missing: tuple[str, ...]
    not_asked: tuple[NotAsked, ...]

    @property
    def asked(self) -> int:
        return len(self.answered) + len(self.explained) + len(self.missing)

    def text(self) -> str:
        answered = self.asked - len(self.missing)
        lines = [
            f"{one_line(self.package_id)} ({one_line(self.family)}, {self.mode}): "
            f"{answered} of {counted(self.asked, 'question')} answered"
        ]
        lines += [f"missing: {name}" for name in self.missing]
        if self.missing:
            lines.append(
                "answer each in brief, or add an assumptions entry that starts with its name "
                "and a colon"
            )
        lines += [f"not asked: {each.field} ({each.reason})" for each in self.not_asked]
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "family": self.family,
            "mode": self.mode.value,
            "asked": self.asked,
            "answered": list(self.answered),
            "explained": list(self.explained),
            "missing": list(self.missing),
            "not_asked": [{"field": each.field, "reason": each.reason} for each in self.not_asked],
        }


def completeness(package_id: str, brief: Brief, held: Mapping[str, object]) -> Completeness:
    """Sorts the fields of the brief, in the order of the contract, by how the package answers
    them. `held` is the `brief` member as the package file has it, so an absent field is seen
    where the model would fill in a default.
    """
    explained = _explained(brief)
    exempt = {each.field: each.reason for each in EXEMPTIONS if each.holds(brief)}
    answered: list[str] = []
    explaining: list[str] = []
    missing: list[str] = []
    not_asked: list[NotAsked] = []
    for field in dataclasses.fields(Brief):
        name = field.name
        if not is_blank(held.get(name)):
            answered.append(name)
        elif name in explained:
            explaining.append(name)
        elif name in exempt:
            not_asked.append(NotAsked(name, exempt[name]))
        else:
            missing.append(name)
    return Completeness(
        package_id=package_id,
        family=brief.family,
        mode=brief.mode,
        answered=tuple(answered),
        explained=tuple(explaining),
        missing=tuple(missing),
        not_asked=tuple(not_asked),
    )


def _explained(brief: Brief) -> frozenset[str]:
    """The names that open an `assumptions` entry, such as `audience: [BRIEF GAP: ...]`."""
    return frozenset(entry.split(":", 1)[0].strip() for entry in brief.assumptions if ":" in entry)


def is_blank(value: object) -> bool:
    """No answer: nothing, an empty list, object or text. False and 0 are answers."""
    if isinstance(value, str):
        return not value.strip()
    return value is None or (isinstance(value, (list, dict)) and not value)


def brief_member(document: object, source: str) -> dict[str, object]:
    """The brief as the package file has it; a package read from the same document has one."""
    held = document.get("brief") if isinstance(document, dict) else None
    if not isinstance(held, dict):
        raise PackageError(f"{source}: the brief of the package file is not a JSON object")
    return held
