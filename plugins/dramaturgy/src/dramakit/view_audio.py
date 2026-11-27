"""The audio view: the sound plan by shot, the voiced lines with their timing, cues and overlays."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.audio_timing import Placed, Timeline, shown_seconds
from dramakit.export_text import comma_list, seconds_of
from dramakit.package import (
    AudioCue,
    LogoFade,
    NarrationLine,
    Overlay,
    OverlayLogo,
    OverlayTemplate,
    Package,
    TimeRange,
)
from dramakit.package_terms import OverlayKind
from dramakit.speech_room import spoken_lines
from dramakit.subject import Subject
from dramakit.text import counted
from dramakit.view_fill_needs import fill_needs
from dramakit.view_markdown import Column, document, records, section
from dramakit.view_part import ViewPart
from dramakit.view_voice import voiced_section


def audio_view(subject: Subject) -> str:
    """The audio of the package. `subject` must hold the script: the voiced lines are read
    against it.
    """
    package = subject.package
    timeline = Timeline(package)
    plan = _Plan(package, timeline)
    return document(
        ViewPart.AUDIO,
        f"{package.package_id}: audio",
        [
            [_summary(package)],
            section("Sound plan", records(plan.columns(), timeline.placed)),
            section(
                "Voiced lines", voiced_section(subject, timeline, spoken_lines(subject.script))
            ),
            section("Fill needs", fill_needs(subject, timeline)),
            section("Cues", records(_CUES, package.audio_cues)),
            section("Overlays", _overlays(package, timeline)),
        ],
    )


def _summary(package: Package) -> str:
    wordless = "yes" if package.brief.wordless else "no"
    counts = [
        counted(len(package.narration), "voiced line"),
        counted(len(package.audio_cues), "cue"),
        counted(len(package.overlays), "overlay"),
    ]
    return f"Wordless: {wordless}. {', '.join(counts)}."


def _span(range_s: TimeRange | None) -> str:
    if range_s is None:
        return ""
    return f"{seconds_of(range_s.start_s)} to {seconds_of(range_s.end_s)} s"


@dataclass(frozen=True)
class _Plan:
    """The sound plan: for each shot, the line voiced on it and the cues and overlays on it."""

    package: Package
    timeline: Timeline

    def columns(self) -> tuple[Column[Placed], ...]:
        return (
            Column("Shot", lambda placed: placed.shot.id),
            Column("Starts", lambda placed: f"{seconds_of(placed.start_s)} s"),
            Column("Runs", lambda placed: f"{placed.shot.planned_s} s"),
            Column("Sound", lambda placed: placed.shot.audio_content.value),
            Column("Voiced line", self.voiced, optional=True),
            Column("Cues", self.cues, optional=True),
            Column("Overlays", self.overlays, optional=True),
        )

    def voiced(self, placed: Placed) -> str:
        lines = [line for line in self.package.narration if line.shot_id == placed.shot.id]
        return "; ".join(_voiced(line) for line in lines)

    def cues(self, placed: Placed) -> str:
        return "; ".join(_cue(cue) for cue in self.timeline.on(placed, self.package.audio_cues))

    def overlays(self, placed: Placed) -> str:
        return "; ".join(_overlay(each) for each in self.timeline.on(placed, self.package.overlays))


def _voiced(line: NarrationLine) -> str:
    spoken = line.spoken_s
    seconds = None if spoken is None else f"{seconds_of(spoken)} s"
    return f"{line.id} ({comma_list([line.speaker_ref, line.delivery_mode.value, seconds])})"


def _cue(cue: AudioCue) -> str:
    source = None if cue.source is None else cue.source.value
    return f"{cue.id} ({comma_list([cue.kind.value, source, _span(cue.range_s)])})"


def _overlay(overlay: Overlay) -> str:
    return f"{overlay.id} ({comma_list([overlay.kind.value, _span(overlay.range_s)])})"


_CUES: tuple[Column[AudioCue], ...] = (
    Column("id", lambda cue: cue.id),
    Column("kind", lambda cue: cue.kind.value),
    Column("shot_id", lambda cue: cue.shot_id, optional=True),
    Column("range_s", lambda cue: _span(cue.range_s), optional=True),
    Column("intent", lambda cue: cue.intent, optional=True),
    Column("intensity", lambda cue: cue.intensity, optional=True),
    Column("duck_priority", lambda cue: cue.duck_priority, optional=True),
    Column("source", lambda cue: cue.source.value if cue.source else None, optional=True),
    Column("file", lambda cue: cue.file, optional=True),
    Column("bed", lambda cue: cue.bed, optional=True),
    Column("library_id", lambda cue: cue.library_id, optional=True),
)


def _overlays(package: Package, timeline: Timeline) -> list[str]:
    """The overlays with how long and how fast each shows, and the fastest caption under them."""

    def shown(overlay: Overlay) -> float | None:
        placed = timeline.place(overlay.shot_id, overlay.range_s)
        return shown_seconds(overlay, placed, package.narration)

    def speed(overlay: Overlay) -> float | None:
        seconds = shown(overlay)
        return None if seconds is None or seconds <= 0 else len(overlay.text) / seconds

    columns: tuple[Column[Overlay], ...] = (
        Column("id", lambda overlay: overlay.id),
        Column("kind", lambda overlay: overlay.kind.value),
        Column("text", lambda overlay: overlay.text),
        Column("shot_id", lambda overlay: overlay.shot_id, optional=True),
        Column("range_s", lambda overlay: _span(overlay.range_s), optional=True),
        Column("rendered_in", lambda overlay: overlay.rendered_in, optional=True),
        Column("template", lambda overlay: _template(overlay.template), optional=True),
        Column("logo", lambda overlay: _logo(overlay.logo), optional=True),
        Column("legal_id", lambda overlay: overlay.legal_id, optional=True),
        Column("version", lambda overlay: overlay.version, optional=True),
        Column("Characters", lambda overlay: len(overlay.text)),
        Column("Seconds shown", shown, optional=True),
        Column("Characters a second", lambda overlay: _tenths(speed(overlay)), optional=True),
    )
    body = records(columns, package.overlays)
    captions = [
        (speed(each), each.id) for each in package.overlays if each.kind is OverlayKind.CAPTION
    ]
    rated = [(rate, name) for rate, name in captions if rate is not None]
    if not rated:
        return body
    rate, name = max(rated)
    return [*body, "", f"- Fastest caption: {rate:.1f} characters a second on {name}."]


def _template(template: OverlayTemplate | None) -> str | None:
    if template is None:
        return None
    slots = [f"{name}: {text}" for name, text in template.fields.items()]
    return comma_list([template.library_id, *slots])


def _logo(logo: OverlayLogo | None) -> str | None:
    if logo is None:
        return None
    fade = None if logo.fade is None else _fade(logo.fade)
    source = logo.library_id or "the brand's logo"
    return comma_list([source, logo.position.value, f"{logo.size:g} of the width", fade])


def _fade(fade: LogoFade) -> str:
    sides = [(label, each) for label, each in (("in", fade.in_s), ("out", fade.out_s)) if each]
    return "fades " + " and ".join(f"{label} {seconds_of(each)} s" for label, each in sides)


def _tenths(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}"
