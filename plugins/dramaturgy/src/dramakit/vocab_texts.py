"""SHT-018 and SHT-019: the cuts and the legible text that a generated shot describes."""

from __future__ import annotations

import re
from collections.abc import Sequence

from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay
from dramakit.package_terms import OverlayKind
from dramakit.profiles import GeneratorProfile
from dramakit.shot_cuts import first_cut
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import is_blank, shown
from dramakit.vocab_shared import ShotText, shot_texts

# A text between double quotes after a word that puts it on a sign, a screen or a page.
_SHOWN_TEXT = re.compile(
    r"\b(?P<verb>reads?|reading|written|printed|spelled|spelling|labell?ed|captioned|titled"
    r"|inscribed|stamped|lettered)\b"
    r"[^\"\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]{0,40}"
    r"[\"\N{LEFT DOUBLE QUOTATION MARK}]"
    r"(?P<text>[^\"\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}]+)"
    r"[\"\N{RIGHT DOUBLE QUOTATION MARK}]",
    re.IGNORECASE,
)
_WORD = re.compile(r"\w+(?:['\N{RIGHT SINGLE QUOTATION MARK}-]\w+)*")
_TEXT_KINDS = (OverlayKind.ON_SCREEN_TEXT, OverlayKind.TITLE)


def _words(text: str) -> int:
    return len(_WORD.findall(text))


def _documented(generator: GeneratorProfile) -> str:
    cut = generator.internal_cut_min_s
    if cut is None:
        return f"{generator.ref} documents no internal cut"
    return f"{generator.ref} documents internal cuts from {cut:g} s"


def _beats(listed: ListedShot) -> int:
    return sum(not is_blank(beat) for beat in listed.shot.causal_beats)


def _cut_issue(
    listed: ListedShot, part: ShotText, phrase: str, generator: GeneratorProfile
) -> Issue:
    packed = f"{_beats(listed)} causal beats in {listed.shot.asked_s} s"
    cut = generator.internal_cut_min_s
    split = "Split the shot at each cut into shots of their own"
    return Issue(
        part.path,
        f"Shot {shown(listed.shot.id)} cuts inside one generation ({shown(phrase)}) with "
        f"{packed}, but the generator profile {_documented(generator)}.",
        f"{part.path} says {shown(phrase)}, the shot packs {packed}, and {_documented(generator)}",
        FixKind.CREATIVE,
        f"{split}." if cut is None else f"{split}, or plan it at {cut:g} s or more.",
    )


def _described(listed: ListedShot) -> list[ShotText]:
    camera = listed.shot.camera
    note = camera.note if camera is not None else None
    noted = [ShotText(f"{listed.path}.camera.note", note)] if note else []
    return [*shot_texts(listed), *noted]


def _cut_issues(listed: ListedShot, generator: GeneratorProfile) -> list[Issue]:
    cut = generator.internal_cut_min_s
    if _beats(listed) < 2 or (cut is not None and listed.shot.asked_s >= cut):
        return []
    for part in _described(listed):
        if (phrase := first_cut(part.text)) is not None:
            return [_cut_issue(listed, part, phrase, generator)]
    return []


def internal_cuts(subject: Subject) -> list[Issue]:
    generator = subject.generator
    shots = generated_shots(subject.package)
    return [issue for listed in shots for issue in _cut_issues(listed, generator)]


def _overlay_issue(
    position: int, overlay: Overlay, shot_id: str, generator: GeneratorProfile
) -> Issue:
    place = f"overlays[{position}]"
    count = _words(overlay.text)
    limit = generator.in_frame_text_max_words
    return Issue(
        f"{place}.rendered_in",
        f"Overlay {shown(overlay.id)} puts {count} words of text inside the generated frame "
        f"of shot {shown(shot_id)}, and the generator profile {generator.ref} "
        f"keeps text legible up to {limit} words.",
        f"{place}.text has {count} words and {place}.rendered_in is not post; "
        f"{generator.ref} has in_frame_text_max_words {limit}",
        FixKind.MECHANICAL,
        f"Set {place}.rendered_in to post, so the text is added after generation.",
    )


def _overlay_issues(
    overlays: Sequence[Overlay], generated: set[str], generator: GeneratorProfile
) -> list[Issue]:
    limit = generator.in_frame_text_max_words
    return [
        _overlay_issue(position, overlay, overlay.shot_id, generator)
        for position, overlay in enumerate(overlays)
        if overlay.shot_id is not None
        and overlay.shot_id in generated
        and overlay.kind in _TEXT_KINDS
        and overlay.rendered_in != "post"
        and _words(overlay.text) > limit
    ]


def _text_issue(
    listed: ListedShot, part: ShotText, found: re.Match[str], generator: GeneratorProfile
) -> Issue:
    text, limit = shown(found["text"]), generator.in_frame_text_max_words
    count = _words(found["text"])
    return Issue(
        part.path,
        f"Shot {shown(listed.shot.id)} puts {count} words of text in frame ({text}), "
        f"and the generator profile {generator.ref} keeps text legible up to {limit} words.",
        f"{part.path} has the text {text} ({count} words) after {shown(found['verb'])}, "
        f"and {generator.ref} has in_frame_text_max_words {limit}",
        FixKind.CREATIVE,
        f"Cut the text to {limit} words or fewer, or leave it out of the picture "
        "and add it as an overlay in post.",
    )


def _first_long_text(part: ShotText, limit: int) -> re.Match[str] | None:
    shown_texts = _SHOWN_TEXT.finditer(part.text)
    return next((found for found in shown_texts if _words(found["text"]) > limit), None)


def _text_issues(listed: ListedShot, generator: GeneratorProfile) -> list[Issue]:
    limit = generator.in_frame_text_max_words
    first_long = ((part, _first_long_text(part, limit)) for part in _described(listed))
    return [_text_issue(listed, part, found, generator) for part, found in first_long if found]


def in_frame_text(subject: Subject) -> list[Issue]:
    generator = subject.generator
    shots = generated_shots(subject.package)
    generated = {listed.shot.id for listed in shots}
    in_overlays = _overlay_issues(subject.package.overlays, generated, generator)
    in_descriptions = [issue for listed in shots for issue in _text_issues(listed, generator)]
    return [*in_overlays, *in_descriptions]
