"""The sound check of a render run: the windows where a manifest's stems play, or the whole master
when no manifest is given, and, given the conform plan, the residual against the mix the timeline
held before the render. It needs numpy, so dvr-render loads it only for a run."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from dvrkit.audio_measure import CHANNELS
from dvrkit.conform_apply import load_plan
from dvrkit.conform_inputs import load_json
from dvrkit.conform_manifest import LoudnessTarget, ManifestView, Shot, Stem, read_manifest
from dvrkit.conform_model import ConformPlan
from dvrkit.cut_sound import CutSound
from dvrkit.deliver import VERTICAL_1080X1920_30, MediaFacts
from dvrkit.deliver_run import Deliverer
from dvrkit.manifest_checks import media_path
from dvrkit.manifest_timeline import ShotTiming, place
from dvrkit.master_sound import BlockSink, FfmpegSound, MasterSound, SoundReadError, SoundWindow
from dvrkit.mix_live import LiveMix, read_live_mix
from dvrkit.mix_residual import ResidualSink, residual_findings
from dvrkit.mix_sum import Decoder, FfmpegDecoder, summed
from dvrkit.probe import MediaFacts as FileFacts
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import QcFinding
from dvrkit.readings import Read, Reading, Unread, attempt
from dvrkit.stem_span import Sounding, bed_pieces, scene_runs, sounding

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

LOG = logging.getLogger(__name__)

WHOLE_MASTER = "the whole master"


class StemProber(Protocol):
    def probe(self, path: Path) -> FileFacts: ...


@dataclass(frozen=True)
class StemWindows:
    """The windows of the stems a conform lays, a note for each stem that cannot be judged, the
    cuts on V1 in seconds of the master, and the loudness the manifest asks of the master."""

    windows: tuple[SoundWindow, ...]
    notes: tuple[QcFinding, ...]
    cuts: tuple[float, ...] = ()
    target: LoudnessTarget | None = None


def _not_judged(stem: Stem, why: str) -> QcFinding:
    message = f"stem {stem.stem_id}: {why}, so its window is not judged"
    LOG.warning("render sound: stem_not_judged: %s", message)
    return QcFinding("warn", "stem_not_judged", message)


def _skipped(shot: Shot) -> bool:
    """A shot without a usable file that the conform drops; the shots after it move up."""
    return (
        not shot.is_insert
        and shot.status != "ok"
        and shot.fallback == "skip"
        and shot.criticality != "must"
    )


@dataclass(frozen=True)
class _Placed:
    """Where each placed shot starts, by the plan's lengths, and the main line as (scene, start,
    end) in play order; a skipped shot takes no time. An episode's main line starts after its
    intro, `lead` seconds in, and `outro` says whether one follows it."""

    starts: dict[str, float]
    main_line: tuple[tuple[str, float, float], ...]
    lead: float = 0.0
    outro: bool = False

    @property
    def end_s(self) -> float:
        return self.main_line[-1][2] if self.main_line else self.lead

    @property
    def cuts(self) -> tuple[float, ...]:
        """Where one shot of the main line gives way to the next, and the series clips to it."""
        inside = tuple(start for _, start, _ in self.main_line[1:])
        into = (self.lead,) if self.lead and self.main_line else ()
        out = (self.end_s,) if self.outro and self.main_line else ()
        return (*into, *inside, *out)


def _placed(view: ManifestView) -> _Placed:
    series = view.project.series
    intro = None if series is None else series.intro
    lead = 0.0 if intro is None else intro.length_s
    kept = [shot for shot in view.shots if not _skipped(shot)]
    timings = [ShotTiming(s.shot_id, s.order, s.planned_s, s.insert_over, s.at_s) for s in kept]
    starts: dict[str, float] = {}
    main_line: list[tuple[str, float, float]] = []
    for shot, span in zip(kept, place(timings).spans, strict=True):
        if span is None:
            continue
        starts.setdefault(shot.shot_id, lead + span.start_s)
        if not shot.is_insert:
            main_line.append((shot.scene_id, lead + span.start_s, lead + span.end_s))
    outro = series is not None and series.outro is not None
    return _Placed(starts, tuple(main_line), lead, outro)


def _sound_seconds(facts: FileFacts) -> float | None:
    """The sound's own length, else the container's, as the conform reads it."""
    if facts.audio is not None and facts.audio.duration_s is not None:
        return facts.audio.duration_s
    return facts.duration_s


class _WindowReader:
    """Turns the stems of one manifest into windows on the master's clock."""

    def __init__(self, document: Mapping[str, object], base: Path, prober: StemProber) -> None:
        self._document = document
        self._base = base
        self._prober = prober
        self._view = read_manifest(document)
        self._placed = _placed(self._view)

    def read(self) -> StemWindows:
        windows: list[SoundWindow] = []
        notes: list[QcFinding] = []
        for stem in self._view.stems:
            made = self._windows(stem)
            if isinstance(made, QcFinding):
                notes.append(made)
            else:
                windows += made
        LOG.info(
            "manifest %s: %d stem window(s), %d stereo, %d stem(s) not judged, %d cut(s)",
            self._view.manifest_id,
            len(windows),
            sum(window.stereo for window in windows),
            len(notes),
            len(self._placed.cuts),
        )
        target = self._view.project.loudness_target
        return StemWindows(tuple(windows), tuple(notes), self._placed.cuts, target)

    def _start(self, stem: Stem) -> float | None:
        if stem.shot_id is None:
            # The conform moves the whole main line, timeline-anchored stems too, past the intro.
            return self._placed.lead + stem.offset_s
        start = self._placed.starts.get(stem.shot_id)
        return None if start is None else start + stem.offset_s

    def _runs(self, stem: Stem) -> list[tuple[float, float]]:
        return scene_runs(self._placed.main_line, stem.bed_for) if stem.is_bed else []

    def _windows(self, stem: Stem) -> tuple[SoundWindow, ...] | QcFinding:
        """The stem's windows, one for each run of a bed of scenes; a note when they cannot be
        judged, and none when the stem is not laid."""
        start = self._start(stem)
        runs = self._runs(stem)
        # What a conform leaves off the timeline has no window: a stem that is not ok, a lip-sync
        # line whose clip carries the speech, a stem of a skipped or unknown shot, a bed of scenes
        # none of which plays.
        laid = bool(runs) if stem.is_bed else start is not None
        if stem.status != "ok" or stem.lip_sync or stem.file is None or not laid:
            LOG.info("stem %s is not laid by a conform, so it has no window", stem.stem_id)
            return ()
        path = media_path(self._document, self._base, stem.file)
        probed = attempt(f"ffprobe of stem {stem.stem_id}", lambda: self._prober.probe(path))
        if isinstance(probed, Unread):
            return _not_judged(stem, f"its file cannot be probed ({probed.problem})")
        facts = probed.value
        if facts.kind != "audio":
            LOG.info("stem %s is a %s file, which a conform leaves out", stem.stem_id, facts.kind)
            return ()
        # The conform cuts a stem that asks for more than its file holds.
        held = _sound_seconds(facts)
        held = stem.duration_s if held is None else held
        if held is None:
            return _not_judged(stem, "its file does not say how long the sound is")
        pieces: Sequence[Sounding[float]]
        if stem.is_bed:
            end = self._placed.end_s
            found = bed_pieces(runs, stem.duration_s, held, end, lead=stem.lead_s, tail=stem.tail_s)
            pieces = [piece for piece in found if piece.length]
        else:
            pieces = (
                []
                if start is None
                else [sounding(start, stem.duration_s, held, None, lead=stem.lead_s)]
            )
        stereo = facts.audio is not None and facts.audio.channels == CHANNELS
        try:
            return tuple(
                SoundWindow(f"stem {stem.stem_id}", piece.start, piece.end, stereo)
                for piece in pieces
            )
        except ValueError as error:
            return _not_judged(stem, f"its timing makes no window ({error})")


def stem_windows(manifest: Path, prober: StemProber) -> StemWindows:
    """The stem windows of a manifest; one that cannot be read is a ResolveError or ValueError."""
    if not isinstance(manifest, Path):
        raise ValueError(f"the manifest must be a Path, got {manifest!r}")
    loaded = load_json(manifest, "the manifest")
    if not isinstance(loaded.document, Mapping):
        raise ValueError(f"the manifest {manifest} must hold a JSON object")
    return _WindowReader(loaded.document, loaded.path.parent, prober).read()


def _no_manifest() -> QcFinding:
    message = (
        "the stereo check was not run because no manifest was given (--manifest MANIFEST); "
        "clipping and silence were checked over the whole master"
    )
    LOG.info("render sound: stereo_not_checked: %s", message)
    return QcFinding("warn", "stereo_not_checked", message)


def _mix_warning(code: str, message: str) -> QcFinding:
    LOG.warning("render sound: %s: %s", code, message)
    return QcFinding("warn", code, message)


class ExpectedMix:
    """The mix a master should hold: read live at a conform plan's places before the render, and
    summed from the files after it while the master is read."""

    def __init__(self, plan: ConformPlan, decoder: Decoder) -> None:
        if not isinstance(plan, ConformPlan):
            raise ValueError(f"the plan must be a ConformPlan, got {plan!r}")
        self._plan = plan
        self._decoder = decoder
        self._live: Reading[LiveMix] | None = None

    def read(self, timeline: Timeline) -> None:
        """Reads the live mix; a reading that fails is kept, so the run renders all the same."""
        self._live = attempt("the live mix", lambda: read_live_mix(timeline, self._plan))

    def check(
        self,
        meter: MasterSound,
        path: Path,
        facts: MediaFacts,
        windows: Sequence[SoundWindow],
        sinks: Sequence[BlockSink] = (),
        target: LoudnessTarget | None = None,
    ) -> list[QcFinding]:
        """The meter's findings and the residual's, from one read of the master that `sinks`
        are handed too."""
        live, rate = self._live, self._plan.project.audio_rate
        if not isinstance(live, Read):
            why = "was not read" if live is None else f"could not be read ({live.problem})"
            note = f"the live mix {why} before the render, so the residual is not judged"
            judged = meter.check(path, facts, windows, sinks, target)
            return [*judged, _mix_warning("mix_unread", note)]
        if facts.sample_rate != rate:
            note = (
                f"the master is {facts.sample_rate} Hz and the plan's mix {rate} Hz, so the "
                "residual is not judged"
            )
            judged = meter.check(path, facts, windows, sinks, target)
            return [*judged, _mix_warning("mix_not_modelled", note)]
        mix = live.value
        with summed(mix.items, rate, self._decoder) as expected:
            sink = ResidualSink(expected)
            judged = meter.check(path, facts, windows, [sink, *sinks], target)
            left_out = [*mix.not_modelled, *expected.not_modelled]
            return [*judged, *residual_findings(sink.reading(), left_out, mix.unmatched)]


def plan_cuts(plan: ConformPlan) -> tuple[float, ...]:
    """Where one V1 segment of the plan gives way to the next, in seconds of the master. The
    plan's frames are what the timeline holds; a manifest's planned seconds drift from them."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"the plan must be a ConformPlan, got {plan!r}")
    rate = plan.project.timeline_fps
    return tuple(segment.start_frame / rate for segment in plan.segments[1:])


class SoundCheck:
    """Judges a master's sound in the stem windows of a manifest, or over the whole master, and
    against the expected mix when there is one. The floor either side of a cut is read at `cuts`
    when given, else at the cuts of the windows."""

    def __init__(
        self,
        meter: MasterSound,
        windows: StemWindows | None,
        mix: ExpectedMix | None = None,
        cuts: tuple[float, ...] | None = None,
    ) -> None:
        if not isinstance(meter, MasterSound):
            raise ValueError(f"the meter must be a MasterSound, got {meter!r}")
        if windows is not None and not isinstance(windows, StemWindows):
            raise ValueError(f"the windows must be StemWindows or None, got {windows!r}")
        if mix is not None and not isinstance(mix, ExpectedMix):
            raise ValueError(f"the mix must be an ExpectedMix or None, got {mix!r}")
        if cuts is not None and not isinstance(cuts, tuple):
            raise ValueError(f"the cuts must be a tuple of seconds or None, got {cuts!r}")
        self._meter = meter
        self._windows = windows
        self._mix = mix
        self._cut_times = cuts if cuts is not None else (() if windows is None else windows.cuts)

    def before(self, timeline: Timeline) -> None:
        if self._mix is not None:
            self._mix.read(timeline)

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]:
        """The findings of the sound; SoundReadError when it cannot be read to the end."""
        if self._windows is not None:
            notes, windows = list(self._windows.notes), list(self._windows.windows)
        elif facts.duration > 0:
            notes, windows = [_no_manifest()], [SoundWindow(WHOLE_MASTER, 0.0, facts.duration)]
        else:
            raise SoundReadError(f"{path.name} has no length, so its sound cannot be judged")
        cuts = self._cuts(facts)
        sinks = [] if cuts is None else [cuts]
        target = None if self._windows is None else self._windows.target
        if self._mix is None:
            judged = self._meter.check(path, facts, windows, sinks, target)
        else:
            judged = self._mix.check(self._meter, path, facts, windows, sinks, target)
        return [*notes, *judged, *([] if cuts is None else cuts.findings())]

    def _cuts(self, facts: MediaFacts) -> CutSound | None:
        """The floor either side of each cut; the meter refuses a master without a sample rate
        before any block is read."""
        if not self._cut_times or not facts.sample_rate:
            return None
        return CutSound(self._cut_times, facts.sample_rate)


def load_sound_check(
    manifest: Path | None, plan: Path | None, prober: StemProber | None = None
) -> SoundCheck:
    """The sound check a run makes; the stems are probed and the plan read now, before anything
    renders. With a plan the cuts are its frames, else the manifest's planned seconds."""
    meter = MasterSound(FfmpegSound(), Deliverer(VERTICAL_1080X1920_30).measure_loudness)
    windows = None if manifest is None else stem_windows(manifest, prober or MediaProber())
    if plan is None:
        return SoundCheck(meter, windows)
    conform = load_plan(plan).plan
    cuts = plan_cuts(conform)
    LOG.info("render sound: %d cut(s) at the plan's frames", len(cuts))
    return SoundCheck(meter, windows, ExpectedMix(conform, FfmpegDecoder()), cuts)
