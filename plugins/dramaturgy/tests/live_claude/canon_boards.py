"""Canon boards: a clean episode of a series with planted canon breaks, built at run time from a
base that stays outside the repository. A plant rewrites the action of one shot, may cast a
character of the bible in it, and edits its script lines; everything else stays as the base has
it, the bible included, so the canon pass reads the same canon on every board."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from dramakit.fountain_cli import script_of
from dramakit.series_cast import CANON_ONLY
from judge_scoring import Plant, PlantKind

LOG = logging.getLogger(__name__)

PLANTS = Path(__file__).resolve().parents[1] / "calibration" / "canon_plants.json"
# The package file of the clean episode; its script and bible lie where the package names them.
BASE_VARIABLE = "DRAMA_CANON_BASE"
_RULE = re.compile(r"[A-Z]{3}-[0-9]{3}")
# Where a finding of the plant points: an item by id, or a line of the script by its text.
_ITEM = re.compile(r"(?P<list>shots|characters)\[(?P<id>[^\]]+)\]")
_LINE = "script:"

Json = dict[str, object]


class BoardError(ValueError):
    """A plant that cannot apply to the base exactly as it is written."""


@dataclass(frozen=True)
class ScriptEdit:
    old: str
    new: str


@dataclass(frozen=True)
class CanonPlant:
    board: str
    rule: str
    kind: PlantKind
    shot: str
    # Where a finding of the plant points, as `shots[s03]`, `characters[tom]` or `script:LINE`.
    at: str
    # The action of the shot in the base, and what the plant makes of it.
    clean: str
    planted: str
    # Characters of the bible the plant casts in the shot.
    cast: tuple[str, ...] = ()
    script: tuple[ScriptEdit, ...] = ()
    note: str = ""

    def __post_init__(self) -> None:
        if not _RULE.fullmatch(self.rule):
            raise BoardError(f"{self.board}: {self.rule!r} is not a rule id")
        if not (_ITEM.fullmatch(self.at) or self.at.startswith(_LINE)):
            raise BoardError(f"{self.board}: at {self.at!r} names no item and no script line")
        if self.clean == self.planted:
            raise BoardError(f"{self.board}: the plant leaves the action of {self.shot} as it is")


@dataclass(frozen=True)
class Board:
    name: str
    package: Path
    # The plants as the scorer reads them, each at its path in the package.
    plants: tuple[Plant, ...]


def load_plants(path: Path = PLANTS) -> tuple[CanonPlant, ...]:
    """The plants of the file; two plants of one board on the same shot are refused."""
    document = cast(Json, json.loads(path.read_text(encoding="utf-8")))
    plants = tuple(_plant(entry) for entry in cast(list[Json], document["plants"]))
    for board in {plant.board for plant in plants}:
        shots = [plant.shot for plant in plants if plant.board == board]
        if twice := sorted({shot for shot in shots if shots.count(shot) > 1}):
            raise BoardError(f"{board}: more than one plant touches {', '.join(twice)}")
    return plants


def _plant(entry: Json) -> CanonPlant:
    edits = cast(list[Json], entry.get("script", []))
    return CanonPlant(
        board=str(entry["board"]),
        rule=str(entry["rule"]),
        kind=PlantKind(str(entry["kind"])),
        shot=str(entry["shot"]),
        at=str(entry["at"]),
        clean=str(entry["clean"]),
        planted=str(entry["planted"]),
        cast=tuple(cast(list[str], entry.get("cast", []))),
        script=tuple(ScriptEdit(str(each["old"]), str(each["new"])) for each in edits),
        note=str(entry.get("note", "")),
    )


def base_from_environment(environ: Mapping[str, str] | None = None) -> Path:
    """The package file of the clean episode, from DRAMA_CANON_BASE."""
    named = (os.environ if environ is None else environ).get(BASE_VARIABLE)
    if not named:
        raise BoardError(f"{BASE_VARIABLE} is not set: it names the package of the clean episode")
    if not Path(named).is_file():
        raise BoardError(f"{BASE_VARIABLE} names {named}, which is not a file")
    return Path(named)


@dataclass(frozen=True)
class _Base:
    package: Path
    document: Json
    script: Path
    bible: Path
    # The folder that holds the package, its script and its bible; a board copies its layout.
    root: Path


def build_boards(package: Path, plants: Iterable[CanonPlant], out: Path) -> dict[str, Board]:
    """One folder a board under `out`, holding the base's package, script and bible at the same
    places relative to each other, with the board's plants applied to the package and script."""
    base = _read_base(package)
    by_board: dict[str, list[CanonPlant]] = {}
    for plant in plants:
        by_board.setdefault(plant.board, []).append(plant)
    return {name: _board(base, name, mine, out / name) for name, mine in sorted(by_board.items())}


def _read_base(package: Path) -> _Base:
    document = cast(Json, json.loads(package.read_text(encoding="utf-8")))
    script = package.parent / str(cast(Json, document["script"])["file"])
    series = cast(Json, cast(Json, document["brief"]).get("series"))
    if series is None:
        raise BoardError(f"the base {package} is no episode of a series: brief.series is not set")
    bible = (package.parent / str(series["bible"])).resolve()
    root = Path(os.path.commonpath([package.parent.resolve(), bible.parent]))
    return _Base(package.resolve(), document, script.resolve(), bible, root)


def _board(base: _Base, name: str, plants: list[CanonPlant], folder: Path) -> Board:
    bible = cast(Json, json.loads(base.bible.read_text(encoding="utf-8")))
    document = json.loads(json.dumps(base.document))
    text = base.script.read_text(encoding="utf-8")
    for plant in plants:
        _plant_shot(document, bible, plant)
        text = _plant_script(text, plant)
    data = text.encode("utf-8")
    script = cast(Json, document["script"])
    script["sha256"] = hashlib.sha256(data).hexdigest()
    script["words"] = script_of(data, base.script).words
    package = _place(base, base.package, folder)
    _place(base, base.script, folder).write_bytes(data)
    shutil.copyfile(base.bible, _place(base, base.bible, folder))
    package.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    scored = tuple(Plant(each.rule, _path(document, text, each), each.kind) for each in plants)
    LOG.info("board %s: %d plants in %s", name, len(scored), folder)
    return Board(name, package, scored)


def _place(base: _Base, path: Path, folder: Path) -> Path:
    placed = folder / path.relative_to(base.root)
    placed.parent.mkdir(parents=True, exist_ok=True)
    return placed


def _plant_shot(document: Json, bible: Json, plant: CanonPlant) -> None:
    shot = _item(document, "shots", plant.shot, plant.board)
    if shot.get("action") != plant.clean:
        raise BoardError(
            f"{plant.board}: shot {plant.shot} of the base shows {shot.get('action')!r}, "
            f"not {plant.clean!r}"
        )
    shot["action"] = plant.planted
    for character in plant.cast:
        entry = _item(bible, "cast", character, plant.board)
        in_shot = cast(list[str], shot.setdefault("characters", []))
        if character not in in_shot:
            in_shot.append(character)
        listed = cast(list[Json], document["characters"])
        if not any(each["id"] == character for each in listed):
            listed.append({key: value for key, value in entry.items() if key not in CANON_ONLY})


def _plant_script(text: str, plant: CanonPlant) -> str:
    for edit in plant.script:
        if (found := text.count(edit.old)) != 1:
            raise BoardError(
                f"{plant.board}: the script holds {edit.old!r} {found} times, and an edit "
                "replaces one place"
            )
        text = text.replace(edit.old, edit.new)
    return text


def _item(document: Json, key: str, wanted: str, board: str) -> Json:
    for each in cast(list[Json], document.get(key, [])):
        if each.get("id") == wanted:
            return each
    raise BoardError(f"{board}: {key} holds no {wanted}")


def _path(document: Json, text: str, plant: CanonPlant) -> str:
    """The path of the plant's place in the planted package, as the scorer compares paths."""
    if (item := _ITEM.fullmatch(plant.at)) is not None:
        entries = cast(list[Json], document[item["list"]])
        for index, each in enumerate(entries):
            if each.get("id") == item["id"]:
                return f"{item['list']}[{index}]"
        raise BoardError(f"{plant.board}: at {plant.at} names nothing the board holds")
    line = plant.at.removeprefix(_LINE)
    numbers = [n for n, each in enumerate(text.splitlines(), 1) if each.strip() == line]
    if len(numbers) != 1:
        raise BoardError(
            f"{plant.board}: the planted script holds the line {line!r} {len(numbers)} times"
        )
    return f"{cast(Json, document['script'])['file']}:{numbers[0]}"
