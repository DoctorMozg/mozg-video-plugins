"""The identity master: a face is compared with it alone, and a picture that no face of matches
it is held. Scores are those measured on one film (a wrong look plate 0.38 against the master,
plates judged good 0.59 to 0.72); the floor of 0.5 is a starting value."""

from __future__ import annotations

import json
from collections.abc import Callable, Generator
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pytest
from fakes_faces import ReplayDetector, TableEmbedder
from fal_colour_docs import Plates, plates
from fal_fetch_docs import requires_ffmpeg
from fal_judge_docs import everything_passes, person, refs, sheet_in, shows, still, toy_plan
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import Json
from falkit.command import EXIT_OK
from falkit.face_frames import ColourFrame, face_frames
from falkit.face_identity import IdentityRules, shipped_identity_rules
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_process import SubprocessRunner
from falkit.judge_identity import IDENTITY_KEY, IdentityGate, MasterPicture
from falkit.judge_sheet import Sheet
from falkit.metrics_file import Method
from falkit.ml_packages import MissingPackageError

MakeJudge = Callable[..., JudgeRig]
POINTS = ((20.0, 24.0), (44.0, 24.0), (32.0, 34.0), (22.0, 46.0), (42.0, 46.0))
FACE = FaceBox(8.0, 8.0, 48.0, 48.0, POINTS, 0.9)
OTHER = FaceBox(9.0, 9.0, 45.0, 45.0, POINTS, 0.9)
TINY = FaceBox(8.0, 8.0, 10.0, 10.0, POINTS, 0.9)
MASTER = "@ref:master"
FLOOR = shipped_identity_rules().identity_floor


def with_master(**changes: object) -> Json:
    return person("Mara", identity=MASTER, **changes)


def plate_of_mara(**changes: object) -> Json:
    body = still(
        "plate",
        input={"prompt": "Mara, front view", **refs("master", "old")},
        depends_on=["master", "old"],
        shows=shows(people=[with_master(references=["@ref:old"])]),
    )
    return body | changes


def a_sheet(*extra: Json) -> Sheet:
    master, old = still("master"), still("old", input={"prompt": "an older plate"})
    return sheet_in(toy_plan(master, old, plate_of_mara(), *extra), "plate")


class TestTheSheetComparesWithTheMaster:
    def test_the_face_question_names_the_master_and_nothing_else(self) -> None:
        sheet = a_sheet()

        [asked] = [q for q in sheet.questions if q.key == "face_unlike:Mara"]
        assert asked.ask == "Is the face of Mara the same person as the identity master R1?"
        assert asked.labels == ("R1",)
        assert "with it, and with nothing else" in asked.look_for
        assert (asked.severity, asked.tag) == ("critical", "face_unlike")

    def test_a_person_without_a_master_keeps_the_question_on_their_references(self) -> None:
        document = toy_plan(
            still("old"), still("plate", input=refs("old"), shows=shows(people=[person()]))
        )
        document["requests"][1]["shows"]["people"][0]["references"] = ["@ref:old"]  # type: ignore[index]

        sheet = sheet_in(document, "plate")

        [asked] = [q for q in sheet.questions if q.key == "face_unlike:Mara"]
        assert (
            asked.ask
            == "Does the face of Mara look like the same person as in reference picture R1?"
        )

    def test_a_master_the_input_does_not_hold_still_gets_a_label(self) -> None:
        document = toy_plan(
            still("master"),
            still("plate", input={"prompt": "Mara"}, shows=shows(people=[with_master()])),
        )

        sheet = sheet_in(document, "plate")

        [asked] = [q for q in sheet.questions if q.key == "face_unlike:Mara"]
        assert asked.labels == ("R1",)


def frame_of(width: int) -> ColourFrame:
    return ColourFrame(0.0, width, width, bytes(width * width * 3))


@dataclass
class Frames:
    """A frame of the width each path is mapped to, so the detector can tell the pictures apart."""

    widths: dict[str, int]

    def __call__(self, path: Path, runner: object) -> Generator[ColourFrame]:
        yield frame_of(self.widths[path.name])


RULES = IdentityRules("test", date(2026, 11, 9), 0.4, 0.7, 0.9, 40, FLOOR)


def gate(table: dict[frozenset[str], float], boxes: dict[int, tuple[FaceBox, ...]]) -> IdentityGate:
    names = {FACE: "face", OTHER: "other", TINY: "tiny"}
    models = FaceModels(
        ReplayDetector({(width, width): found for width, found in boxes.items()}),
        TableEmbedder(names, table),
        (Method("fake", "replayed"),),
    )
    frames = Frames({"master.png": 100, "plate.png": 101, "other.png": 102})
    return IdentityGate(models, RULES, SubprocessRunner(), frames)


def master_of(name: str = "Mara") -> MasterPicture:
    return MasterPicture(name, "R1", Path("master.png"))


class TestTheGate:
    # One box per picture size; the embedder gives the master "face" and the plate "other".
    @pytest.mark.parametrize(
        ("similarity", "held"),
        [(0.38, True), (0.4999, True), (0.5, False), (0.59, False), (0.72, False)],
    )
    def test_a_plate_under_the_floor_is_held_and_one_at_or_above_it_is_not(
        self, similarity: float, held: bool
    ) -> None:
        found = gate({frozenset({"face", "other"}): similarity}, {100: (FACE,), 101: (OTHER,)})

        misses, notes = found.misses(Path("plate.png"), [master_of()])

        assert notes == []
        assert [round(each.similarity, 4) for each in misses] == ([similarity] if held else [])

    def test_a_miss_says_the_person_the_master_and_the_score(self) -> None:
        found = gate({frozenset({"face", "other"}): 0.38}, {100: (FACE,), 101: (OTHER,)})

        [miss], _ = found.misses(Path("plate.png"), [master_of()])

        assert miss.person == "Mara"
        assert "identity master R1" in miss.text
        assert "0.38" in miss.text
        assert "0.50" in miss.text
        assert "Draw the face of Mara as the face in R1" in miss.fix

    def test_a_picture_that_holds_the_master_face_among_others_is_not_held(self) -> None:
        # The master's own face is one of two in the plate: the best match counts.
        found = gate({frozenset({"face", "other"}): 0.2}, {100: (FACE,), 102: (FACE, OTHER)})

        misses, notes = found.misses(Path("other.png"), [master_of()])

        assert (misses, notes) == ([], [])

    def test_a_picture_with_no_readable_face_is_not_measured_and_not_held(self) -> None:
        found = gate({}, {100: (FACE,), 101: ()})

        assert found.misses(Path("plate.png"), [master_of()]) == (
            [],
            ["identity not measured: plate.png shows no face large enough"],
        )

    def test_a_face_under_the_least_side_does_not_count(self) -> None:
        found = gate({frozenset({"face", "other"}): 0.9}, {100: (FACE,), 101: (TINY,)})

        _, notes = found.misses(Path("plate.png"), [master_of()])

        assert notes == ["identity not measured: plate.png shows no face large enough"]

    def test_a_master_with_no_readable_face_is_named(self) -> None:
        found = gate({}, {100: (), 101: (FACE,)})

        assert found.misses(Path("plate.png"), [master_of()]) == (
            [],
            ["identity not measured: R1 shows no face large enough"],
        )


def laid(rig: JudgeRig, **pictures: Path) -> JudgeRig:
    rig.lay(*(Laid(step, content=path.read_bytes()) for step, path in pictures.items()))
    return rig


def with_faces(rig: JudgeRig, faces: Callable[[], FaceModels]) -> JudgeRig:
    rig.sources = replace(rig.sources, faces=faces, runner=SubprocessRunner)
    return rig


def pixels_of(path: Path) -> bytes:
    [frame] = list(face_frames(path, SubprocessRunner()))
    return frame.pixels


class ByPicture:
    """Finds a face by what the picture holds, so a master and a plate score as they are told."""

    def __init__(self, faces: dict[bytes, FaceBox]) -> None:
        self._faces = faces

    def detect(self, frame: ColourFrame) -> tuple[FaceBox, ...]:
        return (self._faces[frame.pixels],)


def models_for(real: Plates, similarity: float) -> Callable[[], FaceModels]:
    master_face = FaceBox(8.0, 8.0, 48.0, 48.0, POINTS, 0.9)
    plate_face = FaceBox(9.0, 9.0, 47.0, 47.0, POINTS, 0.9)
    detector = ByPicture({pixels_of(real.source): master_face, pixels_of(real.kept): plate_face})
    embedder = TableEmbedder(
        {master_face: "master", plate_face: "plate"}, {frozenset({"master", "plate"}): similarity}
    )
    return lambda: FaceModels(detector, embedder, (Method("fake", "replayed"),))


@pytest.fixture(scope="module")
def real() -> Plates:
    return plates()


def rig_with(make_judge: MakeJudge) -> JudgeRig:
    return make_judge(
        still("master"), still("old", input={"prompt": "an older plate"}), plate_of_mara()
    )


@requires_ffmpeg
class TestAHeldPlateOnTheSheet:
    def test_a_wrong_plate_is_told_as_a_critical_finding_that_takes_no_answer(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = with_faces(rig_with(make_judge), models_for(real, 0.38))
        laid(rig, master=real.source, old=real.grey, plate=real.kept)

        told = rig.sheet_json("plate")["found_by_scan"]
        assert isinstance(told, list)
        [found] = told

        assert (found["id"], found["key"]) == ("S1", f"{IDENTITY_KEY}:Mara")
        assert (found["severity"], found["tag"]) == ("critical", "face_unlike")
        assert "closest scores 0.38" in found["ask"]

    def test_a_good_plate_is_not_held(self, make_judge: MakeJudge, real: Plates) -> None:
        rig = with_faces(rig_with(make_judge), models_for(real, 0.59))
        laid(rig, master=real.source, old=real.grey, plate=real.kept)

        assert rig.sheet_json("plate")["found_by_scan"] == []

    def test_an_answer_that_passes_every_question_still_leads_to_a_fix(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = with_faces(rig_with(make_judge), models_for(real, 0.38))
        laid(rig, master=real.source, old=real.grey, plate=real.kept)
        document = everything_passes(sheet_in(rig.plan_now(), "plate"))
        document["sheet"] = rig.sheet_json("plate")["sheet"]

        done = rig.record("plate", rig.write_answer(document))

        assert done.status == EXIT_OK, done.err
        assert "judged plate-t1.png (request plate, picture): fix" in done.out

    def test_without_the_face_models_it_is_named_as_not_measured_and_not_held(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        def missing() -> FaceModels:
            raise MissingPackageError("falkit judge needs the Python package cv2")

        rig = with_faces(rig_with(make_judge), missing)
        laid(rig, master=real.source, old=real.grey, plate=real.kept)

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        notes = shown["notes"]
        assert isinstance(notes, list)
        assert (
            "identity not measured: its faces could not be read: falkit judge needs the Python "
            "package cv2"
        ) in notes

    def test_a_plate_with_no_master_among_its_people_is_not_measured_at_all(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        plain = still("plate", shows=shows(people=[person()]))

        def never() -> FaceModels:
            raise AssertionError("no face model is needed")

        rig = with_faces(make_judge(plain), never)
        laid(rig, plate=real.kept)

        assert rig.sheet_json("plate")["found_by_scan"] == []


@requires_ffmpeg
def test_a_person_whose_face_is_kept_from_view_is_not_held_to_their_master(
    make_judge: MakeJudge, real: Plates
) -> None:
    hidden = still(
        "plate",
        input={"prompt": "Mara from behind"},
        shows=shows(people=[with_master(face="hidden")]),
    )

    def never() -> FaceModels:
        raise AssertionError("no face model is needed")

    rig = with_faces(make_judge(still("master"), hidden), never)
    laid(rig, master=real.source, plate=real.kept)

    assert rig.sheet_json("plate")["found_by_scan"] == []


def test_the_floor_ships_as_one_of_the_starting_values() -> None:
    document = json.loads((Path(__file__).parents[1] / "data" / "face_identity.json").read_text())

    assert document["thresholds"]["identity_floor"]["value"] == 0.5
    assert "UNTESTED" in document["thresholds"]["identity_floor"]["means"]
