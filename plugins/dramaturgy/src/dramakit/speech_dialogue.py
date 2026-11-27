"""What the characters say in a Fountain script: one turn for each dialogue block."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.fountain import DIALOGUE_PARTS, Kind, Script
from dramakit.pacing import spoken_words


@dataclass(frozen=True)
class Turn:
    """The words of one dialogue block, the name on its cue and the file line it begins on."""

    speaker: str | None
    text: str
    line: int

    @property
    def words(self) -> int:
        return spoken_words(self.text)


def turns(script: Script) -> list[Turn]:
    """Every dialogue block in script order; lyrics and parentheticals are not speech."""
    heard: list[Turn] = []
    speaker: str | None = None
    for element in script.elements:
        if element.kind is Kind.CHARACTER:
            speaker = element.text
        elif element.kind is Kind.DIALOGUE:
            text = " ".join(row.strip() for row in element.text.split("\n"))
            heard.append(Turn(speaker, text, element.line))
        elif element.kind not in DIALOGUE_PARTS:
            speaker = None
    return heard
