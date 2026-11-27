"""Where the eyes of the faces turned to the camera go: past the lens, unless the shot addresses
the viewer. A face to the camera with nothing said of the eyes is drawn looking into the lens
(GitHub issue 5: 5 of 9 face shots of one 12-shot ad, Nano Banana Pro frames, 2026-11-14);
that these sentences keep the eyes off it is UNTESTED.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from dramakit.export_text import capitalised, mid_sentence, prop_called, tokens_phrase
from dramakit.package import Package, Shot, StagedSubject
from dramakit.package_terms import Eyes


@dataclass(frozen=True)
class Gaze:
    """A seen face turned to the camera, by name, and where its eyes go."""

    name: str
    eyes: Eyes
    # The name of what the eyes go to just past the lens, when the staging names it.
    target: str | None = None


def gazes_of(shot: Shot, name_of: Callable[[str], str]) -> tuple[Gaze, ...]:
    """The gaze of each character of the shot whose face is seen and can meet the lens."""
    if shot.staging is None:
        return ()
    return tuple(
        _gaze(each, shot, name_of)
        for each in shot.staging.subjects
        if each.id in shot.characters and each.eyes_to_lens
    )


def package_names(package: Package) -> Callable[[str], str]:
    """The name of a character or prop of the package by its id; the id when it has none."""
    names = {each.id: each.name for each in package.characters}
    names.update((each.id, each.name) for each in package.props)
    return lambda subject_id: names.get(subject_id, subject_id)


def _gaze(subject: StagedSubject, shot: Shot, name_of: Callable[[str], str]) -> Gaze:
    target = None if subject.looks_at is None else name_of(subject.looks_at)
    if target is not None and subject.looks_at in shot.props:
        target = prop_called(target)
    return Gaze(name_of(subject.id), subject.eyes or Eyes.OFF_LENS, target)


def eyeline_sentences(gazes: Sequence[Gaze]) -> list[str]:
    """One sentence for the faces that look just past the lens, one for each that looks at
    something named, and one for each that looks into the lens."""
    past = [
        mid_sentence(each.name) for each in gazes if each.eyes is Eyes.OFF_LENS and not each.target
    ]
    lines = []
    if past:
        verb = "looks" if len(past) == 1 else "look"
        lines.append(
            f"{capitalised(tokens_phrase(past))} {verb} just past the lens, never into it."
        )
    for each in gazes:
        if each.eyes is Eyes.LENS:
            lines.append(f"{capitalised(mid_sentence(each.name))} looks straight into the lens.")
        elif each.target is not None:
            lines.append(
                f"{capitalised(mid_sentence(each.name))} looks just past the lens at "
                f"{mid_sentence(each.target)}, never into it."
            )
    return lines
