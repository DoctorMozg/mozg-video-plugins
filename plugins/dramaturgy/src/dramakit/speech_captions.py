"""SND-006: captions inside the subtitle limits of the language pack."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay
from dramakit.package_terms import OverlayKind
from dramakit.rates import Rate
from dramakit.speech_lines import ShotIndex
from dramakit.speech_voice_span import VoiceSpan, voice_spans
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, counted

LOG = logging.getLogger(__name__)

# How much of a caption id a message shows.
_SHOWN = 60

# UNTESTED choice: the style guide behind the children's rate names no age for it, so the
# oldest youngest viewer held to that rate is 12.
CHILD_AGE_MAX = 12


@dataclass(frozen=True)
class _Limits:
    """What a caption is held to, with the rate that sets the speed and why it was chosen."""

    per_line: float
    lines: int
    speed: Rate
    children: bool
    youngest_viewer_age: int | None

    @property
    def viewer_note(self) -> str:
        age = self.youngest_viewer_age
        if age is None:
            return (
                "brief.youngest_viewer_age is not set, so the brief names no youngest viewer "
                "and the adult limit applies"
            )
        if self.children:
            return (
                f"brief.youngest_viewer_age = {age} is at most {CHILD_AGE_MAX}, "
                "so the children's limit applies"
            )
        return (
            f"brief.youngest_viewer_age = {age} is over {CHILD_AGE_MAX}, so the adult limit applies"
        )


@dataclass(frozen=True)
class _Window:
    """How long a caption is on the screen, and where that comes from."""

    seconds: float
    source: str
    by_voice: bool = False


@dataclass(frozen=True)
class _Caption:
    """A caption overlay with its place in the package and its text as the lines a viewer sees."""

    index: int
    overlay: Overlay
    rows: list[str]

    @property
    def path(self) -> str:
        return f"overlays[{self.index}].text"

    @property
    def name(self) -> str:
        return clipped(self.overlay.id, _SHOWN)

    @property
    def characters(self) -> int:
        """The text as one line, which is how much a viewer has to read."""
        return len(" ".join(self.rows))


def subtitle_limits(subject: Subject) -> list[Issue]:
    """SND-006: one issue for each subtitle limit a caption goes over."""
    limits = _limits(subject)
    shots = ShotIndex(subject.package)
    voiced = voice_spans(subject)
    captions = [
        (index, overlay)
        for index, overlay in enumerate(subject.package.overlays)
        if overlay.kind is OverlayKind.CAPTION
    ]
    if not captions:
        raise Unavailable("the package has no caption overlay, so no subtitle limit applies")
    issues: list[Issue] = []
    for index, overlay in captions:
        rows = [row.strip() for row in overlay.text.splitlines() if row.strip()]
        caption = _Caption(index, overlay, rows)
        span = voiced.get(index)
        window = _window(caption, shots) if span is None else _voice_window(span)
        issues.extend(_over_limits(caption, limits, window))
    return issues


def _limits(subject: Subject) -> _Limits:
    rates = subject.catalog.rates
    age = subject.brief.youngest_viewer_age
    children = age is not None and age <= CHILD_AGE_MAX
    LOG.debug(
        "the youngest viewer is %s, so the %s reading speed applies",
        "not named" if age is None else f"{age} years old",
        "children's" if children else "adult",
    )
    return _Limits(
        per_line=rates.get("subtitles.characters_per_line").number,
        lines=round(rates.get("subtitles.lines").number),
        speed=rates.get("subtitles.cps_children" if children else "subtitles.cps_adult"),
        children=children,
        youngest_viewer_age=age,
    )


def _window(caption: _Caption, shots: ShotIndex) -> _Window | None:
    """The range of the caption, else the window of its shot; None when neither is usable."""
    overlay = caption.overlay
    span = overlay.range_s
    if span is not None and span.end_s > span.start_s:
        return _Window(span.end_s - span.start_s, f"overlays[{caption.index}].range_s")
    if overlay.shot_id is None:
        LOG.debug("the caption %s has no range and no shot, so no reading speed", overlay.id)
        return None
    placed = shots.named(overlay.shot_id)
    if placed is None:
        LOG.warning(
            "the caption %s names the shot %s, which the package lacks; its reading speed is "
            "not checked",
            overlay.id,
            overlay.shot_id,
        )
        return None
    if placed.shot.planned_s <= 0:
        LOG.warning(
            "the shot %s is planned at %s s, so the reading speed of the caption %s is not checked",
            placed.shot.id,
            placed.shot.planned_s,
            overlay.id,
        )
        return None
    return _Window(float(placed.shot.planned_s), placed.path("planned_s"))


def _voice_window(span: VoiceSpan) -> _Window:
    """A caption equal to a spoken line is shown for as long as its voice lasts."""
    source = f"{span.line_path}, the voice the caption writes down"
    if span.cut_by_shot:
        source += ", cut at the end of its shot"
    return _Window(span.seconds, source, by_voice=True)


def _over_limits(caption: _Caption, limits: _Limits, window: _Window | None) -> list[Issue]:
    found = [
        _too_many_lines(caption, limits),
        _too_long_lines(caption, limits),
        _too_fast(caption, limits, window),
    ]
    return [issue for issue in found if issue is not None]


def _too_many_lines(caption: _Caption, limits: _Limits) -> Issue | None:
    count = len(caption.rows)
    if count <= limits.lines:
        return None
    return Issue(
        caption.path,
        f"The caption {caption.name} has {counted(count, 'line')}, above the {limits.lines} "
        "a subtitle takes",
        f"{caption.path} holds {counted(count, 'line')}; subtitles.lines = {limits.lines}",
        FixKind.CREATIVE,
        f"Cut the caption to {counted(limits.lines, 'line')} or fewer, or split it into "
        "captions of their own.",
    )


def _too_long_lines(caption: _Caption, limits: _Limits) -> Issue | None:
    longest = max((len(row) for row in caption.rows), default=0)
    if longest <= limits.per_line:
        return None
    over = sum(1 for row in caption.rows if len(row) > limits.per_line)
    total = caption.characters
    if total <= limits.lines * limits.per_line:
        fix = (
            f"Break the text into {counted(limits.lines, 'line')} of {limits.per_line:g} "
            "characters or fewer."
        )
    else:
        fix = (
            f"Split the caption: its {counted(total, 'character')} do not fit in "
            f"{counted(limits.lines, 'line')} of {limits.per_line:g}."
        )
    return Issue(
        caption.path,
        f"The caption {caption.name} has {counted(over, 'line')} over {limits.per_line:g} "
        f"characters, the longest {longest}",
        f"{caption.path} holds a line of {counted(longest, 'character')}; "
        f"subtitles.characters_per_line = {limits.per_line:g}",
        FixKind.CREATIVE,
        fix,
    )


def _too_fast(caption: _Caption, limits: _Limits, window: _Window | None) -> Issue | None:
    if window is None:
        return None
    characters = caption.characters
    speed = characters / window.seconds
    limit = limits.speed.number
    if speed <= limit:
        return None
    fits = math.floor(limit * window.seconds)
    needed_s = math.ceil(characters / limit)
    who = "a children's audience" if limits.children else "an adult audience"
    # The voice sets the span of its caption, so only a range of its own can show it longer.
    longer = "give it a range_s of" if window.by_voice else "show it for"
    return Issue(
        caption.path,
        f"The caption {caption.name} needs {speed:.1f} characters per second, above the "
        f"{limit:g} that {who} takes",
        f"{caption.path} holds {counted(characters, 'character')} over {window.seconds:g} s "
        f"({window.source}); {limits.speed.id} = {limit:g}; {limits.viewer_note}",
        FixKind.CREATIVE,
        f"Cut the caption to {counted(fits, 'character')} or fewer, "
        f"or {longer} {needed_s} s or more.",
    )
