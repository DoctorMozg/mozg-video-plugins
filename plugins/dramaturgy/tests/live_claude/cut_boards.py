"""Cut boards: a base bound manifest with planted edits (beats swapped, a shot skipped, a beat cut
to a flash), built at run time from a base that stays outside the repository. A board may stand on
a variant of the base, the base with edits of its own, which is a board without plants as well.
A skip or a trim hands the seconds it takes out to the shot after it, so every later shot keeps
its place on the song."""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import cast

from dramakit.cut_manifest import BoundCut, BoundShot, read_cut
from dramakit.media_probe import ffprobe_duration
from judge_scoring import Plant, PlantKind

LOG = logging.getLogger(__name__)

PLANTS = Path(__file__).resolve().parents[1] / "calibration" / "cut_plants.json"
# The folder of the base: its package and the manifest bound from it. Never in the repository.
BASE_VARIABLE = "DRAMA_CUT_BASE"
BASE_PACKAGE = "package.json"
BASE_MANIFEST = "bound.json"
_RULE = re.compile(r"[A-Z]{3}-[0-9]{3}")
# Less than a millisecond counts as none: the windows are written in seconds with three decimals.
_SAME_S = 1e-3
VARIANT_PREFIX = "base-"

Json = dict[str, object]


class BoardError(ValueError):
    """A plant that cannot apply to the base exactly as it is written."""


class Op(StrEnum):
    # Two blocks next to each other in play order trade places.
    SWAP = "swap"
    # The shots play no time, as a take that is missing with the skip fallback.
    SKIP = "skip"
    # The shots keep the first `to_s` seconds of their windows.
    TRIM = "trim"


def _check_op(change: CutPlant | BaseEdit) -> None:
    board, named = change.board, change.named
    if not change.shots or len(set(named)) != len(named):
        raise BoardError(f"{board}: an edit names each of its shots once, got {named}")
    if (change.op is Op.SWAP) != bool(change.swap_with):
        raise BoardError(f"{board}: a swap and only a swap names the block it trades with")
    if (change.op is Op.TRIM) != (change.to_s is not None):
        raise BoardError(f"{board}: a trim and only a trim gives to_s")
    if change.to_s is not None and not change.to_s > 0:
        raise BoardError(f"{board}: to_s must be above 0, got {change.to_s}")
    if change.op is Op.SWAP and change.gives_to is not None:
        raise BoardError(f"{board}: a swap takes no time out to give to {change.gives_to}")


@dataclass(frozen=True)
class CutPlant:
    board: str
    rule: str
    kind: PlantKind
    op: Op
    shots: tuple[str, ...]
    # The shot whose place in the package a finding of the plant names.
    at: str
    swap_with: tuple[str, ...] = ()
    to_s: float | None = None
    note: str = ""
    # The next shot on the main line, which plays the seconds a skip or a trim takes out.
    gives_to: str | None = None
    # The variant of the base the board stands on; None for the base as it is.
    base: str | None = None

    def __post_init__(self) -> None:
        if not _RULE.fullmatch(self.rule):
            raise BoardError(f"{self.board}: {self.rule!r} is not a rule id")
        _check_op(self)
        if self.at not in (*self.shots, *self.swap_with):
            raise BoardError(f"{self.board}: at {self.at} is none of the shots it plants")

    @property
    def named(self) -> tuple[str, ...]:
        given = () if self.gives_to is None else (self.gives_to,)
        return (*self.shots, *self.swap_with, *given)


@dataclass(frozen=True)
class BaseEdit:
    """An edit of a variant of the base, made before any plant; the variant is then the clean
    base of the boards that name it."""

    variant: str
    op: Op
    shots: tuple[str, ...]
    to_s: float | None = None
    gives_to: str | None = None
    note: str = ""
    swap_with: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_op(self)

    @property
    def board(self) -> str:
        return f"{VARIANT_PREFIX}{self.variant}"

    @property
    def named(self) -> tuple[str, ...]:
        given = () if self.gives_to is None else (self.gives_to,)
        return (*self.shots, *self.swap_with, *given)


Change = CutPlant | BaseEdit
TakeLength = Callable[[Path], float]


@dataclass(frozen=True)
class Board:
    name: str
    manifest: Path
    # The plants as the scorer reads them, each at its path in the package.
    plants: tuple[Plant, ...]


def load_plants(path: Path = PLANTS) -> tuple[CutPlant, ...]:
    """The plants of the file; two plants of one board that touch the same shot are refused, and
    so are plants of one board on different bases or on a variant the file does not hold."""
    document = cast(Json, json.loads(path.read_text(encoding="utf-8")))
    plants = tuple(_plant(entry) for entry in cast(list[Json], document["plants"]))
    variants = {edit.variant for edit in _edits(document)}
    for board in {plant.board for plant in plants}:
        mine = [plant for plant in plants if plant.board == board]
        _refuse_twice(board, [shot for plant in mine for shot in plant.named])
        bases = {plant.base for plant in mine}
        if len(bases) > 1:
            raise BoardError(f"{board}: its plants stand on different bases")
        if (base := bases.pop()) is not None and base not in variants:
            raise BoardError(f"{board}: no variant {base} of the base is written")
    return plants


def load_base_edits(path: Path = PLANTS) -> tuple[BaseEdit, ...]:
    """The edits of the variants of the base, in the order they apply."""
    edits = _edits(cast(Json, json.loads(path.read_text(encoding="utf-8"))))
    for variant in {edit.variant for edit in edits}:
        named = [shot for edit in edits if edit.variant == variant for shot in edit.named]
        _refuse_twice(f"{VARIANT_PREFIX}{variant}", named)
    return edits


def _refuse_twice(board: str, named: list[str]) -> None:
    if twice := sorted({shot for shot in named if named.count(shot) > 1}):
        raise BoardError(f"{board}: more than one edit touches {', '.join(twice)}")


def _edits(document: Json) -> tuple[BaseEdit, ...]:
    return tuple(
        BaseEdit(
            variant=str(variant["name"]),
            op=Op(str(entry["op"])),
            shots=tuple(cast(list[str], entry["shots"])),
            to_s=_seconds(entry.get("to_s")),
            gives_to=_text(entry.get("gives_to")),
            note=str(variant.get("note", "")),
            swap_with=tuple(cast(list[str], entry.get("with", []))),
        )
        for variant in cast(list[Json], document.get("bases", []))
        for entry in cast(list[Json], variant["edits"])
    )


def _seconds(value: object) -> float | None:
    return None if value is None else float(cast(float, value))


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _plant(entry: Json) -> CutPlant:
    return CutPlant(
        board=str(entry["board"]),
        rule=str(entry["rule"]),
        kind=PlantKind(str(entry["kind"])),
        op=Op(str(entry["op"])),
        shots=tuple(cast(list[str], entry["shots"])),
        at=str(entry["at"]),
        swap_with=tuple(cast(list[str], entry.get("with", []))),
        to_s=_seconds(entry.get("to_s")),
        note=str(entry.get("note", "")),
        gives_to=_text(entry.get("gives_to")),
        base=_text(entry.get("base")),
    )


def base_from_environment(environ: Mapping[str, str] | None = None) -> tuple[Path, Path]:
    """The package and the bound manifest of the base, from the folder DRAMA_CUT_BASE names."""
    folder = (os.environ if environ is None else environ).get(BASE_VARIABLE)
    if not folder:
        raise BoardError(f"{BASE_VARIABLE} is not set: it names the folder of the base cut")
    package, manifest = Path(folder) / BASE_PACKAGE, Path(folder) / BASE_MANIFEST
    if missing := [str(path) for path in (package, manifest) if not path.is_file()]:
        raise BoardError(f"the base folder lacks {', '.join(missing)}")
    return package, manifest


@dataclass(frozen=True)
class _Start:
    """What a board is made from: the manifest it starts from as written and as read, and how
    long a take is."""

    document: Json
    base: BoundCut
    take_length: TakeLength


def build_boards(
    package: Path,
    manifest: Path,
    plants: Iterable[CutPlant],
    out: Path,
    edits: Iterable[BaseEdit] = (),
    take_length: TakeLength = ffprobe_duration,
) -> dict[str, Board]:
    """One folder a board under `out`, each holding its base manifest with its plants applied;
    each variant of the base is a board of its own, `base-<variant>`, without plants."""
    by_board: dict[str, list[CutPlant]] = {}
    for plant in plants:
        by_board.setdefault(plant.board, []).append(plant)
    by_variant: dict[str, list[BaseEdit]] = {}
    for edit in edits:
        by_variant.setdefault(edit.variant, []).append(edit)
    positions = _positions(package)
    starts: dict[str | None, _Start] = {None: _start(manifest, take_length)}
    boards: dict[str, Board] = {}
    for variant, changes in sorted(by_variant.items()):
        name = f"{VARIANT_PREFIX}{variant}"
        boards[name] = _board(name, starts[None], changes, out / name, positions)
        starts[variant] = _start(boards[name].manifest, take_length)
    for name, planted in sorted(by_board.items()):
        if (on := planted[0].base) not in starts:
            raise BoardError(f"{name}: no variant {on} of the base is built")
        boards[name] = _board(name, starts[on], planted, out / name, positions)
    return boards


def _start(manifest: Path, take_length: TakeLength) -> _Start:
    document = json.loads(manifest.read_text(encoding="utf-8"))
    return _Start(cast(Json, document), read_cut(manifest), take_length)


def _positions(package: Path) -> dict[str, int]:
    shots = cast(list[Json], json.loads(package.read_text(encoding="utf-8"))["shots"])
    return {str(shot["id"]): position for position, shot in reversed(list(enumerate(shots)))}


def _board(
    name: str,
    start: _Start,
    changes: Sequence[Change],
    folder: Path,
    positions: Mapping[str, int],
) -> Board:
    base = start.base
    patched = planted_document(start.document, base, changes, start.take_length)
    project = cast(Json, patched["project"])
    # The board lies in another folder, so its takes are named from where the base keeps them.
    root = project.get("media_root")
    project["media_root"] = str(
        (base.path.parent / str(root) if root else base.path.parent).resolve()
    )
    patched["manifest_id"] = f"{patched['manifest_id']}-{name}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / BASE_MANIFEST
    path.write_text(json.dumps(patched, indent=2) + "\n", encoding="utf-8")
    read_cut(path)
    scored = []
    for plant in changes:
        if not isinstance(plant, CutPlant):
            continue
        if plant.at not in positions:
            raise BoardError(f"{name}: the package holds no shot {plant.at}")
        scored.append(Plant(plant.rule, f"shots[{positions[plant.at]}]", plant.kind))
    LOG.info("board %s: %d edits, %d plants in %s", name, len(changes), len(scored), path)
    return Board(name, path, tuple(scored))


def touched(base: BoundCut, changes: Iterable[Change]) -> set[str]:
    """The shots the edits name, and the inserts that ride on them."""
    named = {shot for change in changes for shot in change.named}
    return named | {each.shot_id for each in _inserts_over(base, named)}


def planted_document(
    document: Json,
    base: BoundCut,
    changes: Sequence[Change],
    take_length: TakeLength = ffprobe_duration,
) -> Json:
    """A copy of the manifest with every edit applied; the base is read to know the windows."""
    patched = copy.deepcopy(document)
    entries = {str(entry["shot_id"]): entry for entry in cast(list[Json], patched["shots"])}
    for change in changes:
        if unknown := [shot for shot in change.named if base.shot(shot) is None]:
            raise BoardError(f"{change.board}: the base holds no shot {', '.join(unknown)}")
        {Op.SWAP: _swap, Op.SKIP: _skip, Op.TRIM: _trim}[change.op](change, base, entries)
        if change.op is not Op.SWAP:
            _hand_on(change, base, entries, take_length)
    return patched


def _hand_on(
    change: Change, base: BoundCut, entries: Mapping[str, Json], take_length: TakeLength
) -> None:
    """The seconds a skip or a trim takes off the main line go to the next shot on it, which
    starts that much earlier in its take, so its picture stays on the same second of the song;
    what its take holds no room for before the window is played on past its end."""
    line = [each for each in base.timeline if each.shot_id in change.shots]
    kept = change.to_s if change.op is Op.TRIM else 0.0
    freed = sum(each.bound_s - cast(float, kept) for each in line)
    if not line or freed <= _SAME_S:
        if change.gives_to is not None:
            raise BoardError(f"{change.board}: it takes no time off the main line to give")
        return
    order = [each.shot_id for each in base.timeline]
    following = order.index(line[-1].shot_id) + 1
    if following == len(order):
        raise BoardError(f"{change.board}: no shot plays after {line[-1].shot_id}")
    if change.gives_to != order[following]:
        raise BoardError(
            f"{change.board}: the {freed:.3f} s it takes out go to the next shot, "
            f"{order[following]}, which it must name in gives_to"
        )
    receiver = cast(BoundShot, base.shot(order[following]))
    if not receiver.placed or receiver.file is None:
        raise BoardError(f"{change.board}: {receiver.shot_id} plays no take to stretch")
    earlier = min(freed, receiver.window.in_s)
    later = freed - earlier
    if later > _SAME_S and receiver.song_sync:
        raise BoardError(
            f"{change.board}: {receiver.shot_id} is sung to the song and starts "
            f"{receiver.window.in_s:g} s into its take, too late to begin {freed:.3f} s sooner"
        )
    if later > _SAME_S and receiver.window.out_s + later > take_length(receiver.file) + _SAME_S:
        raise BoardError(
            f"{change.board}: the take of {receiver.shot_id} is too short to also play the "
            f"{freed:.3f} s it is given"
        )
    entry = entries[receiver.shot_id]
    entry["in_s"] = round(receiver.window.in_s - earlier, 3)
    entry["out_s"] = round(receiver.window.out_s + later, 3)
    if "source_in_frame" in entry:
        entry["source_in_frame"] = cast(int, entry["source_in_frame"]) - round(earlier * base.fps)
        entry["source_out_frame"] = cast(int, entry["source_out_frame"]) + round(later * base.fps)
    # The inserts over it keep their seconds on the song while their anchor starts sooner.
    for insert in _inserts_over(base, (receiver.shot_id,)):
        entries[insert.shot_id]["at_s"] = round((insert.at_s or 0.0) + freed, 3)
    LOG.info("%s: %s plays %.3f s more", change.board, receiver.shot_id, freed)


def _inserts_over(base: BoundCut, shots: Iterable[str]) -> list[BoundShot]:
    anchors = set(shots)
    return [each for each in base.shots if each.insert_over in anchors]


def _swap(plant: Change, base: BoundCut, entries: Mapping[str, Json]) -> None:
    order = [each.shot_id for each in base.shots]
    first, second = sorted((plant.shots, plant.swap_with), key=lambda block: order.index(block[0]))
    start = order.index(first[0])
    if order[start : start + len(first) + len(second)] != [*first, *second]:
        raise BoardError(
            f"{plant.board}: {', '.join(first)} and {', '.join(second)} are not two blocks next "
            "to each other in play order"
        )
    loose = [each.shot_id for each in _inserts_over(base, plant.named)]
    if loose := [shot for shot in loose if shot not in plant.named]:
        raise BoardError(f"{plant.board}: the inserts {', '.join(loose)} sit over a swapped shot")
    numbers = sorted(cast(int, entries[shot]["order"]) for shot in plant.named)
    for shot, number in zip((*second, *first), numbers, strict=True):
        entries[shot]["order"] = number


def _skip(plant: Change, base: BoundCut, entries: Mapping[str, Json]) -> None:
    if unplaced := [shot for shot in plant.shots if not cast(BoundShot, base.shot(shot)).placed]:
        raise BoardError(f"{plant.board}: {', '.join(unplaced)} plays no take to skip")
    left = [each.shot_id for each in _inserts_over(base, plant.shots)]
    if left := [shot for shot in left if shot not in plant.shots]:
        raise BoardError(f"{plant.board}: the inserts {', '.join(left)} sit over a skipped shot")
    for shot in plant.shots:
        entry = entries[shot]
        entry.update(status="missing", fallback="skip")
        for field in ("file", "sha256"):
            entry.pop(field, None)


def _trim(plant: Change, base: BoundCut, entries: Mapping[str, Json]) -> None:
    length = cast(float, plant.to_s)
    for shot in plant.shots:
        bound = cast(BoundShot, base.shot(shot))
        if not bound.window.length_s > length:
            raise BoardError(
                f"{plant.board}: {shot} plays {bound.window.length_s:g} s, which is not longer "
                f"than {length:g}"
            )
    for insert in _inserts_over(base, plant.shots):
        reaches = (insert.at_s or 0.0) + insert.window.length_s
        if insert.shot_id not in plant.shots and reaches > length:
            raise BoardError(
                f"{plant.board}: the insert {insert.shot_id} runs past the end of the trimmed "
                f"{insert.insert_over}"
            )
    for shot in plant.shots:
        bound = cast(BoundShot, base.shot(shot))
        entry = entries[shot]
        entry["in_s"], entry["out_s"] = bound.window.in_s, bound.window.in_s + length
        if "source_in_frame" in entry:
            entry["source_out_frame"] = cast(int, entry["source_in_frame"]) + round(
                length * base.fps
            )
        if bound.insert_over is not None:
            room = length if bound.insert_over in plant.shots else _length(base, bound.insert_over)
            entry["at_s"] = max(0.0, min(bound.at_s or 0.0, room - length))


def _length(base: BoundCut, shot: str) -> float:
    return cast(BoundShot, base.shot(shot)).window.length_s
