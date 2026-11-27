"""How the shots of a footage or mixed package use its clips, and where the footage runs out."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from dramakit.errors import PackageError
from dramakit.export_text import seconds_of
from dramakit.footage_ranges import RANGE_SLACK_S
from dramakit.package import Beat, Clip, Package, Shot
from dramakit.package_terms import Origin
from dramakit.rules import Mode
from dramakit.text import counted, one_line, shown
from dramakit.validate import require_text


class FaultKind(StrEnum):
    NO_CLIP = "no_clip"
    UNKNOWN_CLIP = "unknown_clip"
    NO_POINTS = "no_points"
    BAD_RANGE = "bad_range"
    OUTSIDE_CLIP = "outside_clip"
    OVERLAP = "overlap"


@dataclass(frozen=True)
class Stretch:
    """The part of a clip that one footage shot shows."""

    clip_id: str
    shot_id: str
    in_s: float
    out_s: float

    @property
    def length_s(self) -> float:
        return self.out_s - self.in_s


@dataclass(frozen=True)
class ClipUse:
    clip: Clip
    stretches: tuple[Stretch, ...]

    @property
    def used_s(self) -> float:
        return sum(stretch.length_s for stretch in self.stretches)


@dataclass(frozen=True)
class Fault:
    """A footage shot that cannot be cut, or a clip that is cut where it has nothing to show."""

    kind: FaultKind
    shots: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class BareBeat:
    """A beat none of whose shots shows footage; `shots` are the ids of those that name it."""

    beat: Beat
    shots: tuple[str, ...]


@dataclass(frozen=True)
class Coverage:
    package_id: str
    mode: Mode
    runtime_s: float
    clips: tuple[ClipUse, ...]
    faults: tuple[Fault, ...]
    bare_beats: tuple[BareBeat, ...]
    # Shots that show no footage and no generated picture: stills, titles and, in a piece made of
    # footage, generated shots, which the export refuses.
    bare_shots: tuple[Shot, ...]

    @property
    def cut_s(self) -> float:
        return sum(use.used_s for use in self.clips)

    @property
    def supplied_s(self) -> float:
        return sum(use.clip.duration_s for use in self.clips)

    @property
    def unused(self) -> tuple[Clip, ...]:
        return tuple(use.clip for use in self.clips if not use.stretches)

    @property
    def gaps(self) -> int:
        return len(self.faults) + len(self.bare_beats) + len(self.bare_shots)

    def text(self) -> str:
        lines = [
            f"{one_line(self.package_id)} ({self.mode}): {counted(len(self.clips), 'clip')} "
            f"supplied ({seconds_of(self.supplied_s)} s), {seconds_of(self.cut_s)} s of the "
            f"{seconds_of(self.runtime_s)} s runtime cut from them"
        ]
        lines += [_clip_line(use) for use in self.clips]
        lines += [f"gap: {fault.message}" for fault in self.faults]
        lines += [_bare_beat_line(bare) for bare in self.bare_beats]
        lines += [_bare_shot_line(shot) for shot in self.bare_shots]
        lines.append(counted(self.gaps, "gap") if self.gaps else "no gaps")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "mode": self.mode.value,
            "runtime_s": seconds_of(self.runtime_s),
            "supplied_s": seconds_of(self.supplied_s),
            "cut_s": seconds_of(self.cut_s),
            "clips": [_use_dict(use) for use in self.clips],
            "unused": [clip.id for clip in self.unused],
            "faults": [
                {"kind": fault.kind.value, "shots": list(fault.shots), "message": fault.message}
                for fault in self.faults
            ],
            "beats_without_footage": [
                {
                    "id": bare.beat.id,
                    "start_s": seconds_of(bare.beat.start_s),
                    "end_s": seconds_of(bare.beat.end_s),
                    "shots": list(bare.shots),
                }
                for bare in self.bare_beats
            ],
            "shots_without_footage": [
                {
                    "id": shot.id,
                    "origin": shot.origin.value,
                    "planned_s": seconds_of(shot.planned_s),
                    "beat_id": shot.beat_id,
                }
                for shot in self.bare_shots
            ],
            "gaps": self.gaps,
        }


def cover(package: Package, source: str) -> Coverage:
    """Where the clips of a footage or mixed package go and where they run out. `source`, the
    file the package came from, is named when a generated piece or a repeated clip id is refused.
    """
    require_text(source, "source")
    mode = package.brief.mode
    if mode is Mode.GENERATED:
        raise PackageError(f"{source}: the brief is generated, so there is no footage to cover")
    _require_unique_clips(package.footage, source)
    shots = package.in_play_order()
    cut: list[Stretch] = []
    faults: list[Fault] = []
    for shot in shots:
        if shot.origin is not Origin.FOOTAGE:
            continue
        found = _stretch_of(shot, package)
        if isinstance(found, Fault):
            faults.append(found)
        else:
            cut.append(found)
    uses = tuple(
        ClipUse(clip, tuple(each for each in cut if each.clip_id == clip.id))
        for clip in package.footage
    )
    faults += [fault for use in uses for fault in _faults_of(use)]
    pictured = {each.shot_id for each in cut}
    if mode is Mode.MIXED:
        pictured |= {shot.id for shot in shots if shot.origin is Origin.GENERATED}
    return Coverage(
        package_id=package.package_id,
        mode=mode,
        runtime_s=package.brief.runtime_s,
        clips=uses,
        faults=tuple(faults),
        bare_beats=_bare_beats(package.script.beats, shots, pictured),
        bare_shots=tuple(
            shot for shot in shots if shot.origin is not Origin.FOOTAGE and shot.id not in pictured
        ),
    )


def _require_unique_clips(clips: Collection[Clip], source: str) -> None:
    seen: set[str] = set()
    for clip in clips:
        if clip.id in seen:
            raise PackageError(
                f"{source}: the clip id {shown(clip.id)} is on two clips, "
                "and a shot names its clip by id"
            )
        seen.add(clip.id)


def _stretch_of(shot: Shot, package: Package) -> Stretch | Fault:
    """The stretch a footage shot cuts, or the first thing that keeps it from cutting one."""
    name = one_line(shot.id)
    if shot.clip_id is None:
        return Fault(
            FaultKind.NO_CLIP, (shot.id,), f"shot {name} is cut from footage and names no clip"
        )
    if package.clip(shot.clip_id) is None:
        return Fault(
            FaultKind.UNKNOWN_CLIP,
            (shot.id,),
            f"shot {name} names {shown(shot.clip_id)}, which is no clip of the footage",
        )
    if shot.in_s is None or shot.out_s is None:
        points = (("in point", shot.in_s), ("out point", shot.out_s))
        missing = " and no ".join(label for label, point in points if point is None)
        return Fault(FaultKind.NO_POINTS, (shot.id,), f"shot {name} names no {missing}")
    if shot.out_s <= shot.in_s:
        return Fault(
            FaultKind.BAD_RANGE,
            (shot.id,),
            f"shot {name} ends at {seconds_of(shot.out_s)} s, which is not after its start at "
            f"{seconds_of(shot.in_s)} s",
        )
    return Stretch(shot.clip_id, shot.id, shot.in_s, shot.out_s)


def _faults_of(use: ClipUse) -> list[Fault]:
    outside = [fault for stretch in use.stretches if (fault := _outside(use.clip, stretch))]
    return outside + _overlaps(use)


def _outside(clip: Clip, stretch: Stretch) -> Fault | None:
    if stretch.in_s >= 0 and stretch.out_s <= clip.duration_s + RANGE_SLACK_S:
        return None
    return Fault(
        FaultKind.OUTSIDE_CLIP,
        (stretch.shot_id,),
        f"shot {one_line(stretch.shot_id)} cuts {_span(stretch.in_s, stretch.out_s)} of "
        f"{one_line(clip.id)}, which lasts {seconds_of(clip.duration_s)} s",
    )


def _overlaps(use: ClipUse) -> list[Fault]:
    """Each stretch that starts before the furthest end reached so far by the stretches before it,
    taken in the order they lie in the clip; stretches that only touch do not overlap.
    """
    found: list[Fault] = []
    reaching: Stretch | None = None
    for stretch in sorted(use.stretches, key=lambda each: (each.in_s, each.out_s)):
        if reaching is not None and stretch.in_s < reaching.out_s:
            found.append(
                Fault(
                    FaultKind.OVERLAP,
                    (reaching.shot_id, stretch.shot_id),
                    f"clip {one_line(use.clip.id)} shows one moment twice, in shot "
                    f"{one_line(reaching.shot_id)} ({_span(reaching.in_s, reaching.out_s)}) and in "
                    f"shot {one_line(stretch.shot_id)} ({_span(stretch.in_s, stretch.out_s)})",
                )
            )
        if reaching is None or stretch.out_s > reaching.out_s:
            reaching = stretch
    return found


def _bare_beats(
    beats: Iterable[Beat], shots: Sequence[Shot], pictured: Collection[str]
) -> tuple[BareBeat, ...]:
    bare: list[BareBeat] = []
    for beat in beats:
        named = [shot.id for shot in shots if shot.beat_id == beat.id]
        if not any(shot_id in pictured for shot_id in named):
            bare.append(BareBeat(beat, tuple(named)))
    return tuple(bare)


def _span(first: float, last: float) -> str:
    return f"{seconds_of(first)}-{seconds_of(last)} s"


def _clip_line(use: ClipUse) -> str:
    head = f"{one_line(use.clip.id)}  {seconds_of(use.clip.duration_s)} s"
    if not use.stretches:
        return f"{head}  not used"
    cuts = ", ".join(
        f"{one_line(each.shot_id)} {_span(each.in_s, each.out_s)}" for each in use.stretches
    )
    return f"{head}  {seconds_of(use.used_s)} s used: {cuts}"


def _bare_beat_line(bare: BareBeat) -> str:
    beat = bare.beat
    named = ", ".join(one_line(shot_id) for shot_id in bare.shots)
    where = f"shots {named}" if bare.shots else "no shot names it"
    return (
        f"gap: beat {one_line(beat.id)} ({_span(beat.start_s, beat.end_s)}) has no footage; {where}"
    )


def _bare_shot_line(shot: Shot) -> str:
    return (
        f"gap: shot {one_line(shot.id)} ({shot.origin}, {seconds_of(shot.planned_s)} s) "
        "shows no footage"
    )


def _use_dict(use: ClipUse) -> dict[str, object]:
    return {
        "id": use.clip.id,
        "file": use.clip.file,
        "duration_s": seconds_of(use.clip.duration_s),
        "used_s": seconds_of(use.used_s),
        "stretches": [
            {
                "shot_id": each.shot_id,
                "in_s": seconds_of(each.in_s),
                "out_s": seconds_of(each.out_s),
                "length_s": seconds_of(each.length_s),
            }
            for each in use.stretches
        ],
    }
