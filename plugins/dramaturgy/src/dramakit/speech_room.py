"""The lines a script speaks, and the shots that carry them."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from dramakit.fountain import DIALOGUE_PARTS, Element, Kind, Script
from dramakit.pacing import spoken_words
from dramakit.package import Package, Shot
from dramakit.package_staged import is_written
from dramakit.text import folded

_NON_WORD = re.compile(r"\W+")
# What the id of a line is made from when the cue holds no letter or digit.
_UNNAMED = "speaker"


@dataclass(frozen=True)
class SpokenLine:
    """One dialogue block of the script, with the id a lip-sync shot names it by."""

    speaker: str
    # As the script writes it, with its brackets: `(V.O.)`.
    extension: str | None
    text: str
    words: int
    ref: str

    @property
    def cue(self) -> str:
        return self.speaker if self.extension is None else f"{self.speaker} {self.extension}"

    @property
    def is_voice_over(self) -> bool:
        if self.extension is None:
            return False
        return _NON_WORD.sub("", self.extension).casefold() == "vo"

    def says(self, text: str) -> bool:
        """Whether the text is this line, as two spellings of the same words are compared."""
        return folded(self.text) == folded(text)


@dataclass(frozen=True)
class Carriage:
    """Which shot carries which line, and which line a shot carries."""

    shot_of: Mapping[str, Shot]
    line_of: Mapping[str, SpokenLine]


def spoken_lines(script: Script) -> tuple[SpokenLine, ...]:
    """The dialogue blocks of the script, in order, that say at least a word. A lip-sync shot
    names its line `line_<speaker>`, numbered from 1 when the speaker has several lines.
    """
    heard = [(cue, text, spoken_words(text)) for cue, text in _blocks(script)]
    heard = [each for each in heard if each[2] > 0]
    totals = Counter(_key(cue.text) for cue, _, _ in heard)
    counted: Counter[str] = Counter()
    lines: list[SpokenLine] = []
    for cue, text, words in heard:
        key = _key(cue.text)
        counted[key] += 1
        ref = f"line_{key}" if totals[key] == 1 else f"line_{key}_{counted[key]}"
        lines.append(SpokenLine(cue.text, cue.extension, text, words, ref))
    return tuple(lines)


def carriage(lines: Sequence[SpokenLine], package: Package) -> Carriage:
    """Gives each line the shot that carries it: the first, in play order, whose `speech_ref`
    names it, else the shot of the narration record that holds the same words; a package whose
    narration is not written yet has the names alone.
    """
    named: dict[str, Shot] = {}
    for shot in package.in_play_order():
        if shot.speech_ref is not None:
            named.setdefault(shot.speech_ref, shot)
    unused = list(package.narration) if is_written(package, "narration") else []
    shot_of: dict[str, Shot] = {}
    line_of: dict[str, SpokenLine] = {}
    for line in lines:
        written = next((each for each in unused if line.says(each.text)), None)
        if written is not None:
            unused.remove(written)
        carrier = named.get(line.ref)
        if carrier is None and written is not None:
            carrier = package.shot(written.shot_id)
        if carrier is not None:
            shot_of[line.ref] = carrier
            line_of.setdefault(carrier.id, line)
    return Carriage(shot_of, line_of)


def _blocks(script: Script) -> Iterator[tuple[Element, str]]:
    """Each dialogue block with its cue; `turns` of the checks leaves the extension out."""
    cue: Element | None = None
    for element in script.elements:
        if element.kind is Kind.CHARACTER:
            cue = element
        elif element.kind is Kind.DIALOGUE and cue is not None:
            yield cue, " ".join(row.strip() for row in element.text.split("\n"))
        elif element.kind not in DIALOGUE_PARTS:
            cue = None


def _key(name: str) -> str:
    return _NON_WORD.sub("_", name.casefold()).strip("_") or _UNNAMED
