"""Cut boards built from the shipped plants on a synthetic manifest of the base's shape: each plant
changes only the shots it names, no later shot moves on the song, a plant that cannot apply as
written is refused, and the scripted cut checks flag a key shot that a trim cuts to a flash."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from data_hygiene import PERSONAL
from dramakit.cut_checks import CutFacts, no_worse_than_plan
from dramakit.cut_manifest import BoundCut, BoundShot, Window, read_cut
from dramakit.cut_motion import MotionData
from dramakit.subject import Subject
from fixtures_package import SuiteExample
from judge_scoring import Plant, PlantKind
from live_claude.cut_boards import (
    BASE_MANIFEST,
    BASE_PACKAGE,
    BaseEdit,
    Board,
    BoardError,
    CutPlant,
    Op,
    base_from_environment,
    build_boards,
    load_base_edits,
    load_plants,
    touched,
)

Json = dict[str, object]
MakeSubject = Callable[..., Subject]

# The base's shots that the plants name, with their neighbours, in play order; an insert gives
# the shot it sits over and where it starts on it.
FILM_SHAPE: list[tuple[str, str | None, float | None]] = [
    ("s01", None, None),
    ("s02", None, None),
    ("i01", "s02", 1.0),
    ("s03", None, None),
    ("i02", "s03", 1.0),
    ("i03", "s03", 3.5),
    ("s04", None, None),
    ("s05", None, None),
    ("i04", "s05", 2.0),
    ("s06", None, None),
    ("s12", None, None),
    ("s13", None, None),
    ("s24", None, None),
    ("i10", "s24", 2.0),
    ("s25", None, None),
    ("s26", None, None),
    ("s27", None, None),
    ("s28", None, None),
    ("s29", None, None),
    ("s30", None, None),
    ("i11", "s30", 2.0),
    ("s31", None, None),
    ("s37", None, None),
    ("i14", "s37", 2.0),
    ("s38", None, None),
    ("s39", None, None),
    ("i15", "s39", 1.0),
    ("s40", None, None),
    ("s41", None, None),
    ("s42", None, None),
]
# Every take is this long, so a shot that is given seconds has room to play them.
TAKE_S = 20.0


def entry(shot_id: str, order: int, over: str | None = None, at_s: float | None = None) -> Json:
    """A bound take of 4 s, or 1 s for an insert, played from half a second into the file."""
    length = 1.0 if over else 4.0
    made: Json = {
        "shot_id": shot_id,
        "scene_id": "sc1",
        "order": order,
        "origin": "generated",
        "status": "ok",
        "planned_s": length,
        "file": f"takes/{shot_id}.mp4",
        "sha256": "0" * 64,
        "in_s": 0.5,
        "out_s": 0.5 + length,
        "source_in_frame": 12,
        "source_out_frame": 12 + round(length * 24),
    }
    if over is not None:
        made.update(insert_over=over, at_s=at_s)
    return made


@pytest.fixture
def write_base(suite_example: SuiteExample, tmp_path: Path) -> Callable[[list[Json]], Path]:
    """Writes a base folder: the example manifest holding `shots`, and a package naming them."""

    def write(shots: list[Json]) -> Path:
        document = suite_example("assembly-manifest", "generated-short")
        for optional in ("stems", "cues"):
            document.pop(optional)
        document["shots"] = shots
        folder = tmp_path / "base"
        folder.mkdir(exist_ok=True)
        (folder / BASE_MANIFEST).write_text(json.dumps(document), encoding="utf-8")
        package = {"shots": [{"id": shot["shot_id"]} for shot in shots]}
        (folder / BASE_PACKAGE).write_text(json.dumps(package), encoding="utf-8")
        return folder

    return write


@pytest.fixture
def film_base(write_base: Callable[[list[Json]], Path]) -> Path:
    shots = [entry(name, order, over, at) for order, (name, over, at) in enumerate(FILM_SHAPE, 1)]
    return write_base(shots)


def boards_of(
    base: Path,
    out: Path,
    plants: tuple[CutPlant, ...],
    edits: tuple[BaseEdit, ...] = (),
    take_s: float = TAKE_S,
) -> dict[str, Board]:
    package, manifest = base / BASE_PACKAGE, base / BASE_MANIFEST
    return build_boards(package, manifest, plants, out, edits, lambda path: take_s)


def shipped(base: Path, out: Path) -> dict[str, Board]:
    return boards_of(base, out, load_plants(), load_base_edits())


def start_of(
    base: Path, boards: dict[str, Board], plants: tuple[CutPlant, ...], name: str
) -> BoundCut:
    """The manifest a board was planted on: its variant of the base, or the base itself."""
    variant = next(plant.base for plant in plants if plant.board == name)
    return read_cut(boards[f"base-{variant}"].manifest if variant else base / BASE_MANIFEST)


def bound(cut: BoundCut, shot_id: str) -> BoundShot:
    found = cut.shot(shot_id)
    assert found is not None, shot_id
    return found


def shots_by_id(path: Path) -> dict[str, Json]:
    document = json.loads(path.read_text(encoding="utf-8"))
    return {shot["shot_id"]: shot for shot in document["shots"]}


class TestTheShippedPlants:
    def test_four_boards_each_with_one_defect_and_one_control(self) -> None:
        plants = load_plants()
        defects = sorted(plant.board for plant in plants if plant.kind is PlantKind.DEFECT)
        assert defects == ["beats-swapped", "flash", "hook-late", "turn-dropped"]
        assert [(p.board, p.op) for p in plants if p.kind is PlantKind.CONTROL] == [
            ("turn-dropped", Op.SWAP)
        ]

    def test_the_notes_name_nobody(self) -> None:
        notes = [plant.note for plant in load_plants()]
        assert all(notes)
        assert [note for note in notes if PERSONAL.search(note)] == []

    def test_each_plant_changes_only_the_shots_it_names(
        self, film_base: Path, tmp_path: Path
    ) -> None:
        plants = load_plants()
        boards = shipped(film_base, tmp_path / "boards")
        for name in {plant.board for plant in plants}:
            start = start_of(film_base, boards, plants, name)
            mine = [plant for plant in plants if plant.board == name]
            before, after = shots_by_id(start.path), shots_by_id(boards[name].manifest)
            changed = {shot for shot, fields in after.items() if fields != before[shot]}
            assert changed == touched(start, mine), name

    def test_no_shot_a_plant_leaves_alone_moves_on_the_song(
        self, film_base: Path, tmp_path: Path
    ) -> None:
        plants = load_plants()
        boards = shipped(film_base, tmp_path / "boards")
        for name in {plant.board for plant in plants}:
            start = start_of(film_base, boards, plants, name)
            mine = [plant for plant in plants if plant.board == name]
            before, after = start.starts(), read_cut(boards[name].manifest).starts()
            left = set(before) - touched(start, mine)
            assert {shot: after[shot] for shot in left} == {s: before[s] for s in left}, name

    def test_the_hook_variant_shows_the_conflict_by_one_second(
        self, film_base: Path, tmp_path: Path
    ) -> None:
        variant = shipped(film_base, tmp_path / "boards")["base-hook"]
        cut, base = read_cut(variant.manifest), read_cut(film_base / BASE_MANIFEST)
        assert variant.plants == ()
        assert bound(cut, "s01").bound_s == 1.0
        assert (cut.starts()["s02"], bound(cut, "s02").window) == (1.0, Window(0.0, 7.0))
        assert cut.starts()["i01"] == base.starts()["i01"]
        assert {shot: at for shot, at in cut.starts().items() if shot not in ("s01", "s02")} == {
            shot: at for shot, at in base.starts().items() if shot not in ("s01", "s02")
        }

    def test_the_boards_play_as_the_notes_say(self, film_base: Path, tmp_path: Path) -> None:
        boards = shipped(film_base, tmp_path / "boards")
        played = {name: read_cut(board.manifest) for name, board in boards.items()}
        base = read_cut(film_base / BASE_MANIFEST).starts()
        hook = [each.shot_id for each in played["hook-late"].timeline]
        assert hook[:3] == ["s05", "s06", "s01"]
        assert played["hook-late"].starts()["s01"] == 8.0
        assert bound(played["hook-late"], "s01").bound_s == 1.0
        dropped = played["turn-dropped"]
        assert bound(dropped, "s38").bound_s == 0.0
        assert (dropped.starts()["s39"], bound(dropped, "s39").bound_s) == (base["s38"], 8.0)
        assert dropped.starts()["i15"] == base["i15"]
        assert [each.shot_id for each in dropped.timeline][6:8] == ["s13", "s12"]
        swapped = [each.shot_id for each in played["beats-swapped"].timeline]
        assert swapped.index("s31") < swapped.index("s24")
        flash = played["flash"]
        assert [bound(flash, s).bound_s for s in ("s39", "i15", "s40")] == [0.5, 0.5, 0.5]
        assert bound(flash, "i15").at_s == 0.0
        assert (flash.starts()["s41"], bound(flash, "s41").bound_s) == (base["s39"] + 1.0, 11.0)
        assert flash.starts()["s42"] == base["s42"]

    def test_each_board_carries_its_plants_at_their_place_in_the_package(
        self, film_base: Path, tmp_path: Path
    ) -> None:
        boards = shipped(film_base, tmp_path / "boards")
        assert boards["hook-late"].plants == (Plant("SCR-040", "shots[0]", PlantKind.DEFECT),)
        assert boards["turn-dropped"].plants == (
            Plant("SCR-041", "shots[24]", PlantKind.DEFECT),
            Plant("TIM-019", "shots[10]", PlantKind.CONTROL),
        )
        manifest = json.loads(boards["flash"].manifest.read_text(encoding="utf-8"))
        assert manifest["manifest_id"] == "harbour-morning-bound-1-flash"
        assert manifest["project"]["media_root"] == str((film_base / "media").resolve())


def plant(
    op: Op,
    shots: tuple[str, ...],
    swap_with: tuple[str, ...] = (),
    to_s: float | None = None,
    gives_to: str | None = None,
) -> CutPlant:
    defect = PlantKind.DEFECT
    return CutPlant("b", "TIM-019", defect, op, shots, shots[0], swap_with, to_s, "", gives_to)


class TestAPlantThatCannotApply:
    @pytest.mark.parametrize(
        ("planted", "message"),
        [
            (plant(Op.SKIP, ("s99",)), "the base holds no shot s99"),
            (plant(Op.SWAP, ("s01",), swap_with=("s03",)), "not two blocks next to each other"),
            (plant(Op.SWAP, ("s02", "i01"), swap_with=("s03",)), "inserts i02, i03 sit over"),
            (plant(Op.SKIP, ("s02",)), "the inserts i01 sit over a skipped shot"),
            (plant(Op.TRIM, ("s01",), to_s=4.0), "plays 4 s, which is not longer than 4"),
            (plant(Op.TRIM, ("s03", "i02"), to_s=0.5), "i03 runs past the end of the trimmed s03"),
            (plant(Op.SKIP, ("s01",)), "go to the next shot, s02, which it must name in gives_to"),
            (plant(Op.SKIP, ("s01",), gives_to="s03"), "s02, which it must name in gives_to"),
            (plant(Op.SKIP, ("s42",), gives_to="s41"), "no shot plays after s42"),
            (plant(Op.TRIM, ("i02",), to_s=0.5, gives_to="s04"), "takes no time off the main"),
        ],
    )
    def test_it_is_refused(
        self, film_base: Path, tmp_path: Path, planted: CutPlant, message: str
    ) -> None:
        with pytest.raises(BoardError, match=message):
            boards_of(film_base, tmp_path / "boards", (planted,))

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"op": Op.SWAP}, "a swap and only a swap"),
            ({"op": Op.TRIM}, "a trim and only a trim"),
            ({"at": "s07"}, "at s07 is none of the shots"),
            ({"rule": "pacing"}, "is not a rule id"),
        ],
    )
    def test_a_plant_written_wrong_is_refused(self, fields: Json, message: str) -> None:
        skip = plant(Op.SKIP, ("s01",))
        with pytest.raises(BoardError, match=message):
            replace(skip, **fields)  # type: ignore[arg-type]

    def test_a_take_too_short_for_the_seconds_given_is_refused(
        self, film_base: Path, tmp_path: Path
    ) -> None:
        skip = plant(Op.SKIP, ("s01",), gives_to="s02")
        with pytest.raises(BoardError, match="the take of s02 is too short to also play"):
            boards_of(film_base, tmp_path / "boards", (skip,), take_s=6.0)

    def test_a_sung_shot_is_given_seconds_only_from_before_its_window(
        self, write_base: Callable[[list[Json]], Path], tmp_path: Path
    ) -> None:
        shots = [entry(name, order) for order, name in enumerate(("s01", "s02", "s03"), 1)]
        shots[1].update(song_sync=True)
        base = write_base(shots)
        late = plant(Op.SKIP, ("s01",), gives_to="s02")
        with pytest.raises(BoardError, match=r"s02 is sung to the song and starts 0\.5 s into"):
            boards_of(base, tmp_path / "late", (late,))
        shots[1].update(in_s=4.5, out_s=8.5, source_in_frame=108, source_out_frame=204)
        cut = read_cut(boards_of(write_base(shots), tmp_path / "early", (late,))["b"].manifest)
        assert bound(cut, "s02").window == Window(0.5, 8.5)
        assert cut.starts() == {"s02": 0.0, "s03": 8.0}

    def test_a_swap_gives_no_seconds(self) -> None:
        with pytest.raises(BoardError, match="a swap takes no time out to give to s04"):
            plant(Op.SWAP, ("s02",), swap_with=("s03",), gives_to="s04")

    def test_plants_on_a_variant_the_file_does_not_hold_are_refused(self, tmp_path: Path) -> None:
        hook = {"board": "b", "rule": "SCR-040", "kind": "defect", "op": "swap", "shots": ["s01"]}
        hook.update({"with": ["s02"], "at": "s01", "base": "hook"})
        path = tmp_path / "plants.json"
        path.write_text(json.dumps({"plants": [hook]}), encoding="utf-8")
        with pytest.raises(BoardError, match="b: no variant hook of the base is written"):
            load_plants(path)

    def test_two_plants_of_a_board_on_one_shot_are_refused(self, tmp_path: Path) -> None:
        both = [
            {"board": "b", "rule": "TIM-019", "kind": "defect", "op": "skip", "shots": [s], "at": s}
            for s in ("s01", "s01")
        ]
        path = tmp_path / "plants.json"
        path.write_text(json.dumps({"plants": both}), encoding="utf-8")
        with pytest.raises(BoardError, match="more than one edit touches s01"):
            load_plants(path)


class TestTheBase:
    def test_the_folder_comes_from_the_environment(self, film_base: Path) -> None:
        found = base_from_environment({"DRAMA_CUT_BASE": str(film_base)})
        assert found == (film_base / BASE_PACKAGE, film_base / BASE_MANIFEST)

    def test_without_the_variable_or_its_files_there_is_no_base(self, tmp_path: Path) -> None:
        with pytest.raises(BoardError, match="DRAMA_CUT_BASE is not set"):
            base_from_environment({})
        with pytest.raises(BoardError, match="the base folder lacks"):
            base_from_environment({"DRAMA_CUT_BASE": str(tmp_path)})


def test_the_scripted_cut_checks_flag_a_key_shot_cut_to_a_flash(
    make_subject: MakeSubject, write_base: Callable[[list[Json]], Path], tmp_path: Path
) -> None:
    # The harbour plan holds its turn, s02, a second longer than s01, and the base binds it so.
    shots = [entry(name, order) for order, name in enumerate(("s01", "s02", "s03", "s04"), 1)]
    shots[1].update(planned_s=5.0, out_s=5.5, source_out_frame=132)
    for each in shots[2:]:
        each["scene_id"] = "sc2"
    flash = plant(Op.TRIM, ("s01", "s02"), to_s=0.5, gives_to="s03")
    board = boards_of(write_base(shots), tmp_path / "boards", (flash,))["b"]
    facts = CutFacts(read_cut(board.manifest), (), MotionData(0.4, "grey levels", ()))
    planned = make_subject({"shots[1].key": "turn", "shots[1].planned_s": 5})
    issues = no_worse_than_plan(replace(planned, cut=facts))
    assert [issue.path for issue in issues if "(SHT-073)" in issue.message] == [
        "shots[1].planned_s"
    ]
