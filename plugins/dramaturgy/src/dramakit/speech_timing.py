"""DLG-008, TIM-007 and TIM-008: what a lip-sync clip, a shot window and the runtime can hold."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit import pacing
from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.profiles import GeneratorProfile, VoiceProfile
from dramakit.rules import Mode
from dramakit.speech_density import band_cut
from dramakit.speech_lines import PlacedShot, ShotIndex, VoicedLine, voiced_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, counted
from dramakit.tolerance import EPSILON, whole_above, whole_below

LOG = logging.getLogger(__name__)

_Sitting = tuple[VoicedLine, PlacedShot]

# What a line plays at when the route that voices it has no speed to set.
_NATURAL_SPEED = 1.0


@dataclass(frozen=True)
class _SpeedLimit:
    """The fastest a line may be played, as a multiple of the natural tempo, and why."""

    fastest: float
    source: str


@dataclass(frozen=True)
class _Overrun:
    """A shot whose lip-sync lines say more words than the generator syncs reliably in its time."""

    placed: PlacedShot
    lines: list[VoicedLine]
    allowed: int

    @property
    def said(self) -> int:
        return sum(voiced.words for voiced in self.lines)


def lipsync_words(subject: Subject) -> list[Issue]:
    """DLG-008: one issue for each shot whose lip-sync lines say more than the generator syncs."""
    generator = subject.generator
    sitting = _lip_sync_sitting(subject.package)
    if not sitting:
        raise Unavailable(
            "no lip-sync line sits in a shot of the package, so no word budget can be judged"
        )
    return [_budget_issue(generator, each) for each in _overruns(generator, sitting)]


def _lip_sync_sitting(package: Package) -> list[_Sitting]:
    """The lip-sync lines that sit in a shot with a window to speak in."""
    lip_sync = (voiced for voiced in voiced_lines(package) if voiced.is_lip_sync)
    return _with_window(ShotIndex(package).sitting(lip_sync))


def _overruns(generator: GeneratorProfile, sitting: list[_Sitting]) -> list[_Overrun]:
    per_window = _per_window(generator)
    found = (
        _Overrun(
            placed, lines, whole_below(pacing.lipsync_words(per_window, placed.shot.planned_s))
        )
        for placed, lines in _by_shot(sitting)
    )
    return [each for each in found if each.said > each.allowed]


def _per_window(generator: GeneratorProfile) -> float:
    # The top of the band: up to it a count is called reliable, so only a higher one is flagged.
    return generator.lipsync_words.band[1]


def _budget_issue(generator: GeneratorProfile, overrun: _Overrun) -> Issue:
    placed, lines, allowed = overrun.placed, overrun.lines, overrun.allowed
    per_window = _per_window(generator)
    seconds, said = placed.shot.planned_s, overrun.said
    shot = clipped(placed.shot.id, SHOWN_LIMIT)
    needed_s = whole_above(said * pacing.LIPSYNC_WINDOW_S / per_window)
    where = ", ".join(voiced.path for voiced in lines)
    verb = "holds" if len(lines) == 1 else "hold"
    return Issue(
        lines[0].path,
        f"Shot {shot} asks the generator to lip-sync {counted(said, 'word')} in {seconds} s, "
        f"over the {allowed} that {generator.name} syncs reliably in that time",
        f"{where} {verb} {counted(said, 'spoken word')}; {placed.path('planned_s')} = {seconds} "
        f"allows {allowed} at {per_window:g} words per 15 s "
        f"({generator.lipsync_words.id} of {generator.ref})",
        FixKind.CREATIVE,
        f"Cut the lip-sync speech of shot {shot} to {counted(allowed, 'word')} or fewer, "
        f"or plan the shot at {needed_s} s or more.",
    )


def slot_ratio(subject: Subject) -> list[Issue]:
    """TIM-007: one issue for each voiced line that needs a faster voice than its shot allows."""
    voice = subject.voice
    limit = _speed_limit(subject, voice)
    sitting = _with_window(ShotIndex(subject.package).sitting(voiced_lines(subject.package)))
    if not sitting:
        raise Unavailable(
            "no narration line sits in a shot of the package, so no line can be held to the "
            "window of its shot"
        )
    left = _left_to_lipsync_budget(subject)
    checked = (
        _too_fast(voiced, placed, voice, limit)
        for voiced, placed in sitting
        if voiced.index not in left
    )
    return [issue for issue in checked if issue is not None]


def _left_to_lipsync_budget(subject: Subject) -> set[int]:
    """The lip-sync lines of the shots DLG-008 flags, whose fix also brings them under the speed."""
    if subject.brief.mode is Mode.FOOTAGE:
        return set()
    try:
        overruns = _overruns(subject.generator, _lip_sync_sitting(subject.package))
    except Unavailable as reason:
        LOG.debug("DLG-008 cannot judge the lip-sync lines, so TIM-007 checks them: %s", reason)
        return set()
    left = {voiced.index for each in overruns for voiced in each.lines}
    if left:
        LOG.debug("TIM-007 leaves %d lip-sync lines to the lip-sync budget of DLG-008", len(left))
    return left


def _speed_limit(subject: Subject, voice: VoiceProfile) -> _SpeedLimit:
    # A speed the model allows is of no use when the route sends none, so the line stays natural.
    if not voice.takes_speed:
        LOG.debug("%s takes no speed, so a line may not run past its natural tempo", voice.ref)
        return _SpeedLimit(
            _NATURAL_SPEED, f"the natural tempo, as takes_speed of {voice.ref} is false"
        )
    fastest = voice.max_speed
    if fastest is not None:
        return _SpeedLimit(fastest, f"the fastest speed {voice.ref} documents")
    wall = subject.catalog.rates.get("speed.design_wall")
    LOG.debug("%s documents no speed, so the wall of the design %s applies", voice.ref, wall.number)
    return _SpeedLimit(wall.number, f"the wall of the design ({wall.id})")


def _too_fast(
    voiced: VoicedLine, placed: PlacedShot, voice: VoiceProfile, limit: _SpeedLimit
) -> Issue | None:
    seconds = placed.shot.planned_s
    words = voiced.words
    need, tempo, basis = _speaking(voiced, voice)
    ratio = need / seconds
    if ratio <= limit.fastest + EPSILON:
        return None
    fits = whole_below(pacing.capacity_words(seconds, tempo) * limit.fastest)
    needed_s = whole_above(need / limit.fastest)
    line_id = clipped(voiced.line.id, SHOWN_LIMIT)
    return Issue(
        voiced.path,
        f"The line {line_id} takes {need:.2f} s to say in a shot planned at {seconds} s, "
        f"a ratio of {ratio:.2f} against a limit of {limit.fastest:g}",
        f"{voiced.path} holds {counted(words, 'spoken word')}; {basis} against "
        f"{placed.path('planned_s')} = {seconds}; the limit is {limit.source}",
        FixKind.CREATIVE,
        f"Cut the line to {counted(fits, 'word')} or fewer, or plan the shot at {needed_s} s "
        "or more.",
    )


def _speaking(voiced: VoicedLine, voice: VoiceProfile) -> tuple[float, float, str]:
    """The seconds the line takes, the words per second they imply and where the seconds come
    from: the measured file where the package records one, else the words at the tempo of the voice.
    """
    measured = voiced.measured_s
    if measured is None or voiced.words == 0:
        tempo = voice.tempo.number
        need = pacing.speaking_seconds(voiced.words, tempo)
        return need, tempo, f"at {tempo:g} words per second ({voice.ref}) that is {need:.2f} s"
    basis = f"measured_duration_s is {measured:.2f} s, read from the voiced file"
    return measured, voiced.words / measured, basis


def runtime_estimate(subject: Subject) -> list[Issue]:
    """TIM-008: one issue when all the voiced text needs more seconds than the piece runs."""
    words = sum(voiced.words for voiced in voiced_lines(subject.package))
    if words == 0:
        raise Unavailable(
            "the package has no voiced text, so there is no speaking time to estimate"
        )
    tempo, source = _tempo(subject)
    need = pacing.speaking_seconds(words, tempo)
    runtime = subject.brief.runtime_s
    if need <= runtime + EPSILON:
        return []
    fits = whole_below(pacing.capacity_words(max(runtime, 0.0), tempo))
    if _band_settles(subject, fits):
        return []
    return [
        Issue(
            "brief.runtime_s",
            f"The voiced text takes {need:.2f} s to say but the piece runs {runtime:g} s",
            f"narration holds {counted(words, 'spoken word')}; at {tempo:g} words per second "
            f"({source}) that is {need:.2f} s against brief.runtime_s = {runtime:g}",
            FixKind.CREATIVE,
            f"Cut the voiced text to {counted(fits, 'word')} or fewer, "
            f"or lengthen the piece to {whole_above(need)} s or more.",
        )
    ]


def _band_settles(subject: Subject, fits: int) -> bool:
    """Whether DLG-001 already asks for no more words than the voice can say in the runtime."""
    try:
        cut = band_cut(subject)
    except Unavailable as reason:
        LOG.debug("DLG-001 cannot judge the pace, so TIM-008 reports on its own: %s", reason)
        return False
    if cut is None or cut > fits:
        return False
    LOG.debug("TIM-008 leaves the excess to DLG-001, which asks for %d words against %d", cut, fits)
    return True


def _tempo(subject: Subject) -> tuple[float, str]:
    """Words per second to estimate with: the voice the brief names, else a human narrator."""
    if subject.brief.voice_profile is not None:
        try:
            voice = subject.voice
        except Unavailable as reason:
            LOG.warning("%s; the tempo of a human audiobook narrator is used instead", reason)
        else:
            return voice.tempo.number, f"{voice.ref}, {voice.tempo.id}"
    human = subject.catalog.rates.get("tempo.human_audiobook")
    return human.number, f"a human audiobook narrator, {human.id}"


def _with_window(pairs: list[_Sitting]) -> list[_Sitting]:
    """The lines whose shot has a window to speak in; a shot planned at 0 s is a schema fault."""
    kept: list[_Sitting] = []
    for voiced, placed in pairs:
        if placed.shot.planned_s <= 0:
            LOG.warning(
                "the shot %s is planned at %s s, so the line %s is left out of the timing checks",
                placed.shot.id,
                placed.shot.planned_s,
                voiced.line.id,
            )
            continue
        kept.append((voiced, placed))
    return kept


def _by_shot(pairs: list[_Sitting]) -> list[tuple[PlacedShot, list[VoicedLine]]]:
    """The lines grouped by the shot they sit in, in the order the shots are first met."""
    grouped: dict[int, tuple[PlacedShot, list[VoicedLine]]] = {}
    for voiced, placed in pairs:
        grouped.setdefault(placed.index, (placed, []))[1].append(voiced)
    return list(grouped.values())
