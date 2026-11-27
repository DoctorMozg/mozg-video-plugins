"""Plans and data for the plan checks: shots as the package stores them, to swap into an example."""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import accumulate
from typing import Any, TypeVar

from dramakit.catalog import Catalog

Json = dict[str, Any]
Edits = dict[str, object]
Value = TypeVar("Value")

# No two sentences share a content word, so none reads as a copy of another.
ACTIONS = (
    "A gull lands on the mooring post.",
    "The kettle rattles on the stove.",
    "A ferry drifts past the quay.",
    "Lantern light flickers in the shed.",
    "The spaniel waits at the meadow gate.",
    "A bicycle tips against the porch.",
    "Curtains sway beside the open cellar door.",
    "The clock ticks above the jetty ladder.",
    "A violin hums behind the orchard wall.",
    "The tractor stalls under the attic window.",
    "An umbrella opens on the pier.",
    "A candle gutters in the garage.",
    "The train slows beyond the terrace.",
    "A balloon bobs over the barn roof.",
    "A sparrow shivers on the lane fence.",
    "The typewriter creaks in the loft.",
)


def action_at(position: int) -> str:
    """The sentence for the shot at `position`; from the 17th shot on the sentences start over."""
    return ACTIONS[position % len(ACTIONS)]


@dataclass(frozen=True)
class ShotSpec:
    """One shot of a test plan; what is left out is the plain default of a generated shot."""

    size: str | None = "wide"
    movement: str | None = "static"
    length: int = 4
    origin: str = "generated"
    beat: str | None = "b1"
    action: str | None = None
    props: tuple[str, ...] = ()


def shot_doc(position: int, spec: ShotSpec) -> Json:
    """The shot at `position` in the form of the package, with an id and an order from it."""
    camera = {
        name: value
        for name, value in (("size", spec.size), ("movement", spec.movement))
        if value is not None
    }
    shot: Json = {
        "id": f"s{position + 1:02d}",
        "scene_id": "sc1",
        "order": position + 1,
        "planned_s": spec.length,
        "origin": spec.origin,
        "action": spec.action if spec.action is not None else action_at(position),
        "audio_content": "none",
        "criticality": "should",
        "fallback": "black",
    }
    optional: Json = {
        "beat_id": spec.beat,
        "camera": camera or None,
        "props": list(spec.props) or None,
    }
    return shot | {name: value for name, value in optional.items() if value is not None}


def plan(*specs: ShotSpec) -> Edits:
    """The edit that swaps the shots of an example for these, in this order."""
    return {"shots": [shot_doc(position, spec) for position, spec in enumerate(specs)]}


def sized(*sizes: str | None) -> Edits:
    """A plan of shots that differ only in their size; None leaves the camera size out."""
    return plan(*(ShotSpec(size=size) for size in sizes))


def timed(*lengths: int) -> Edits:
    """A plan of shots that differ only in their planned length."""
    return plan(*(ShotSpec(length=length) for length in lengths))


def of_count(count: int) -> Edits:
    """A plan of this many shots, alike in everything."""
    return plan(*(ShotSpec() for _ in range(count)))


@dataclass(frozen=True)
class BeatSpec:
    """One beat of a test script map; the beats follow each other without a gap."""

    function: str | None = None
    carried_by: str | None = "visual"
    length: float = 4
    act: int | None = None
    place: str | None = None
    plants: tuple[str, ...] = ()
    pays_off: tuple[str, ...] = ()


def beat_doc(position: int, start: float, spec: BeatSpec) -> Json:
    """The beat at `position` in the form of the package, starting at `start` seconds."""
    beat: Json = {
        "id": f"b{position + 1}",
        "start_s": start,
        "end_s": start + spec.length,
        "state_change": f"something turns in beat {position + 1}",
    }
    optional: Json = {
        "function": spec.function,
        "carried_by": spec.carried_by,
        "act": spec.act,
        "location_id": spec.place,
        "plants": list(spec.plants) or None,
        "pays_off": list(spec.pays_off) or None,
    }
    return beat | {name: value for name, value in optional.items() if value is not None}


def script_beats(*specs: BeatSpec) -> Edits:
    """The edit that swaps the beats of the script map of an example for these, in this order."""
    starts = [0.0, *accumulate(spec.length for spec in specs)]
    return {
        "script.beats": [
            beat_doc(n, start, spec)
            for n, (start, spec) in enumerate(zip(starts, specs, strict=False))
        ]
    }


def carried(*carriers: str | None) -> Edits:
    """A script map of beats that differ only in what carries them; None names no carrier."""
    return script_beats(*(BeatSpec(carried_by=carrier) for carrier in carriers))


def functioned(*names: str | None) -> Edits:
    """A script map of beats that differ only in their function; None names no function."""
    return script_beats(*(BeatSpec(function=name) for name in names))


def acted(*acts: int | None) -> Edits:
    """A script map of beats that differ only in their act; None names no act."""
    return script_beats(*(BeatSpec(act=act) for act in acts))


def story(*props: tuple[str, ...]) -> Edits:
    """A script map with a beat for each entry, and a shot in each beat that lists its props."""
    shots = plan(*(ShotSpec(beat=f"b{n + 1}", props=listed) for n, listed in enumerate(props)))
    return script_beats(*(BeatSpec() for _ in props)) | shots


SIZES = ("wide", "medium", "close-up", "medium close-up", "extreme wide", "extreme close-up")
MOVEMENTS = (
    "static",
    "push in",
    "pull out",
    "track",
    "pan",
    "tilt up",
    "tilt down",
    "orbit",
    "handheld",
)
LENGTHS = (4, 5, 6, 7)
# The kinds of sameness the slideshow score counts, in the order it names them.
KINDS = ("sizes", "movements", "lengths", "descriptions", "stills")
SAME_ACTION = "The harbour waits in the grey morning."


def alike(total: int, **covering: int) -> Edits:
    """A plan of `total` shots that repeats in the kinds named and varies in the others.
    A keyword is how many shots its kind covers; for descriptions, how many repeat an earlier one.
    """
    unknown = sorted(set(covering) - set(KINDS))
    if unknown:
        raise ValueError(f"no such kind of sameness: {unknown}")
    covered = {kind: covering.get(kind, 0) for kind in KINDS}
    # The first shot with a text does not repeat anything, so n repeats need n + 1 shots.
    covered["descriptions"] += 1 if covered["descriptions"] else 0
    if max(covered.values()) > total:
        raise ValueError(f"{covering} cannot be covered by {total} shots")

    def pick(kind: str, position: int, shared: Value, others: tuple[Value, ...]) -> Value:
        if position < covered[kind]:
            return shared
        return others[(position - covered[kind]) % len(others)]

    return plan(
        *(
            ShotSpec(
                size=pick("sizes", position, SIZES[0], SIZES[1:]),
                movement=pick("movements", position, MOVEMENTS[0], MOVEMENTS[1:]),
                length=pick("lengths", position, LENGTHS[0], LENGTHS[1:]),
                origin=pick("stills", position, "still", ("generated",)),
                action=pick("descriptions", position, SAME_ACTION, (action_at(position),)),
            )
            for position in range(total)
        )
    )


def repeating(total: int, *kinds: str) -> Edits:
    """A plan of `total` shots that repeats itself throughout in each of these kinds."""
    return alike(total, **{kind: total - (kind == "descriptions") for kind in kinds})


def with_close_sizes(catalog: Catalog, *sizes: str) -> Catalog:
    """The catalog whose camera vocabulary counts exactly these sizes as the close ones."""
    families = catalog.families
    camera = families.camera
    known = tuple(dict.fromkeys([*camera.sizes, *sizes]))
    changed = replace(camera, sizes=known, close_sizes=frozenset(sizes))
    return replace(catalog, families=replace(families, camera=changed))


def finding_of(report: Json, rule: str) -> Json:
    """The one finding of a command report that the rule made."""
    [found] = [each for each in report["findings"] if each["rule"] == rule]
    return dict(found)


def rules_found(report: Json) -> set[str]:
    return {each["rule"] for each in report["findings"]}


def checks_run(report: Json) -> set[str]:
    return {each["check"] for each in report["ran"]}


def skipped_because(report: Json) -> dict[str, str]:
    """The reason given for each check a command report lists as skipped."""
    return {each["check"]: each["reason"] for each in report["skipped"]}
