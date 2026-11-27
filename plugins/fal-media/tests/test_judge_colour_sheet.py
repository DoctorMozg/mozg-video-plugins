"""The colour an edit keeps, on the judge's sheet: a loss is a told major fault, and is fixed;
an edit of several pictures is read face by face; a still's skin colour is then held only
against the references that did not lose theirs."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from fakes_faces import ReplayDetector, TableEmbedder
from fal_colour_docs import GroundPlates, Plates, ground_plates, plates
from fal_fetch_docs import requires_ffmpeg
from fal_judge_docs import everything_passes, person, place, refs, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import Json
from falkit.command import EXIT_OK
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_process import SubprocessRunner
from falkit.judge_colour import measure_edit, shipped_colour_check
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.judge_fix_prompt import GENERIC_ROLE
from falkit.judge_sheet import COLOUR_FIX, COLOUR_KEY, COLOUR_TAG
from falkit.judge_skin import SKIN_KEY
from falkit.metrics_file import Method
from falkit.ml_packages import MissingPackageError

MakeJudge = Callable[..., JudgeRig]
PEOPLE = [person()]
MARA_SKIN = f"{SKIN_KEY}:Mara"
CHECK = shipped_colour_check()
NOT_MEASURED = (
    "skin colour of Mara: the colour of R1 was not measured, so a grey reference is not ruled out"
)


def plate_edit(*sources: str, **parts: object) -> Json:
    """A plate drawn by editing the pictures named, showing Mara and the parts given."""
    return still(
        "plate",
        endpoint=EDIT_ENDPOINT,
        input={"prompt": "Mara, front view", "resolution": "2K", **refs(*sources)},
        depends_on=list(sources),
        shows=shows(people=PEOPLE, **parts),
    )


def edited(make_judge: MakeJudge, *requests: Json) -> JudgeRig:
    """The requests laid with real pictures and read by the real ffmpeg."""
    rig = make_judge(*requests)
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    return rig


def laid(rig: JudgeRig, **pictures: Path) -> JudgeRig:
    rig.lay(*(Laid(step, content=path.read_bytes()) for step, path in pictures.items()))
    return rig


def colour_notes(shown: Json) -> list[str]:
    notes = shown["notes"]
    assert isinstance(notes, list)
    return [str(note) for note in notes if "colour" in str(note)]


def scan_findings(rig: JudgeRig) -> list[Json]:
    told = rig.sheet_json("plate")["found_by_scan"]
    assert isinstance(told, list)
    return told


def passing_answer(rig: JudgeRig, step: str = "plate") -> Path:
    """Every asked question passes, for the sheet the command shows today."""
    document = everything_passes(sheet_in(rig.plan_now(), step))
    document["sheet"] = rig.sheet_json(step)["sheet"]
    return rig.write_answer(document)


@pytest.fixture(scope="module")
def real() -> Plates:
    return plates()


@pytest.fixture
def bleached(make_judge: MakeJudge, real: Plates) -> JudgeRig:
    rig = edited(make_judge, still("sheet"), plate_edit("sheet"))
    return laid(rig, sheet=real.source, plate=real.bleached)


@requires_ffmpeg
class TestALostColour:
    def test_it_is_told_as_a_major_fault_that_takes_no_answer(self, bleached: JudgeRig) -> None:
        told = bleached.sheet_json("plate")["found_by_scan"]
        assert isinstance(told, list)
        [found] = told

        assert (found["id"], found["key"], found["severity"]) == ("S1", COLOUR_KEY, "major")
        assert found["tag"] == COLOUR_TAG
        assert "keeps 8% of the colour of R1" in found["ask"]
        assert "scan_event" not in found

    def test_the_text_sheet_says_it_too(self, bleached: JudgeRig) -> None:
        done = bleached.sheet("plate")

        assert done.status == EXIT_OK, done.err
        assert "S1  [major]  colour_kept: the picture keeps 8% of the colour of R1" in done.out

    def test_an_answer_that_passes_every_question_still_leads_to_a_fix(
        self, bleached: JudgeRig
    ) -> None:
        done = bleached.record("plate", passing_answer(bleached))

        assert done.status == EXIT_OK, done.err
        assert "judged plate-t1.png (request plate, picture): fix" in done.out

    def test_the_fix_tells_the_edit_to_bring_the_colour_back_from_the_references(
        self, bleached: JudgeRig
    ) -> None:
        answer = passing_answer(bleached)
        bleached.record("plate", answer)

        done = bleached.fix("plate", answer)

        assert done.status == EXIT_OK, done.err
        fix = bleached.request_now("plate-fix1")
        assert fix["input"]["image_urls"] == ["@ref:plate", "@ref:sheet"]  # type: ignore[index]
        prompt = str(fix["input"]["prompt"])  # type: ignore[index]
        assert f"{COLOUR_FIX}. Image 2 is {GENERIC_ROLE}." in prompt

    def test_the_fix_is_measured_against_the_source_and_not_the_picture_it_repairs(
        self, bleached: JudgeRig, real: Plates
    ) -> None:
        answer = passing_answer(bleached)
        bleached.record("plate", answer)
        bleached.fix("plate", answer)
        laid(bleached, **{"plate-fix1": real.kept})

        shown = bleached.sheet_json("plate-fix1")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == []


@requires_ffmpeg
@requires_ffmpeg
class TestASubjectOnAPlainGround:
    @pytest.fixture(scope="class")
    def grounded(self) -> GroundPlates:
        return ground_plates()

    def test_a_plate_of_a_person_is_read_over_the_subject_and_says_so(
        self, make_judge: MakeJudge, real: Plates, grounded: GroundPlates
    ) -> None:
        rig = laid(
            edited(make_judge, still("sheet"), plate_edit("sheet")),
            sheet=real.source,
            plate=grounded.bleached,
        )

        [found] = scan_findings(rig)

        assert found["key"] == COLOUR_KEY
        assert "the subject only, the plain ground left out" in str(found["ask"])

    def test_a_plate_whose_subject_kept_its_colour_is_no_loss(
        self, make_judge: MakeJudge, real: Plates, grounded: GroundPlates
    ) -> None:
        rig = laid(
            edited(make_judge, still("sheet"), plate_edit("sheet")),
            sheet=real.source,
            plate=grounded.kept,
        )

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == []

    def test_a_picture_of_a_place_is_still_read_whole(
        self, make_judge: MakeJudge, real: Plates, grounded: GroundPlates
    ) -> None:
        request = plate_edit("sheet", place=place())
        rig = laid(
            edited(make_judge, still("sheet"), request), sheet=real.source, plate=grounded.kept
        )

        [found] = scan_findings(rig)

        assert "subject only" not in str(found["ask"])


class TestNoLoss:
    def test_an_edit_that_kept_its_colour_has_no_finding_and_no_note(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = laid(
            edited(make_judge, still("sheet"), plate_edit("sheet")),
            sheet=real.source,
            plate=real.kept,
        )

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == []

    def test_a_monochrome_palette_skips_the_check_even_for_a_grey_edit(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = edited(make_judge, still("sheet"), plate_edit("sheet", palette="monochrome"))
        laid(rig, sheet=real.source, plate=real.grey)

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == []

    def test_a_picture_made_from_several_is_named_as_not_measured(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = edited(
            make_judge,
            still("sheet"),
            still("place", input={"prompt": "the pier"}),
            plate_edit("sheet", "place"),
        )
        laid(rig, sheet=real.source, place=real.kept, plate=real.bleached)

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == [
            "colour not measured: the picture is made from 2 pictures (R1, R2), "
            "and none of them is a face picture of a person it shows"
        ]

    def test_a_source_with_too_little_colour_is_named_as_not_measured(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = edited(make_judge, still("sheet"), plate_edit("sheet"))
        laid(rig, sheet=real.grey, plate=real.grey)

        shown = rig.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == [
            "colour not measured: R1 has too little colour to compare with"
        ]

    def test_a_picture_drawn_from_words_alone_is_not_measured_and_not_named(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        rig = laid(edited(make_judge, still("sheet")), sheet=real.grey)

        shown = rig.sheet_json("sheet")

        assert shown["found_by_scan"] == []
        assert colour_notes(shown) == []


# Every 64-pixel plate shows Mara's face here, its inner face at x 20 to 44 and y 24 to 46.
POINTS = ((20.0, 24.0), (44.0, 24.0), (32.0, 34.0), (22.0, 46.0), (42.0, 46.0))
FACE = FaceBox(8.0, 8.0, 48.0, 48.0, POINTS, 0.9)
INNER_CROP = "24:22:20:24"
FACES = FaceModels(
    ReplayDetector({(64, 64): (FACE,)}),
    TableEmbedder({FACE: "mara"}, {}),
    (Method("yunet", "replayed"),),
)


@dataclass(frozen=True)
class Composed:
    # The face grey on the colourful plate: the whole picture keeps most of its colour.
    grey_face: Path
    # A colourful face on a grey plate, as a film with a grey palette has it.
    grey_place: Path


def _composed(real: Plates, folder: Path, name: str, graph: str) -> Path:
    path = folder / f"{name}.png"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(real.source)]
    command += ["-filter_complex", graph, str(path)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
    return path


@pytest.fixture(scope="module")
def composed(real: Plates, tmp_path_factory: pytest.TempPathFactory) -> Composed:
    folder = tmp_path_factory.mktemp("composed")
    face = f"crop={INNER_CROP}"
    grey_face = f"[0]split[a][b];[b]{face},hue=s=0[g];[a][g]overlay=20:24"
    grey_place = f"[0]split[a][b];[a]hue=s=0[g];[b]{face}[f];[g][f]overlay=20:24"
    return Composed(
        _composed(real, folder, "grey-face", grey_face),
        _composed(real, folder, "grey-place", grey_place),
    )


def unmeasured(shown: Json) -> list[str]:
    """The notes on why the edit's own colour went unmeasured; its skin question has its own."""
    return [note for note in colour_notes(shown) if note.startswith("colour not measured")]


def with_faces(rig: JudgeRig, faces: Callable[[], FaceModels] = lambda: FACES) -> JudgeRig:
    rig.sources = replace(rig.sources, faces=faces)
    return rig


@pytest.fixture
def several(make_judge: MakeJudge) -> JudgeRig:
    """A plate of Mara edited from her face sheet and a picture of the pier."""
    sheet = still("sheet", shows=shows(people=PEOPLE))
    place = still("place", input={"prompt": "the pier"})
    return with_faces(edited(make_judge, sheet, place, plate_edit("sheet", "place")))


@requires_ffmpeg
class TestAnEditOfSeveralPictures:
    def test_a_grey_face_on_a_colourful_plate_is_a_told_loss(
        self, several: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        laid(several, sheet=real.source, place=real.kept, plate=composed.grey_face)
        whole = measure_edit(composed.grey_face, real.source, SubprocessRunner(), CHECK)

        shown = several.sheet_json("plate")

        assert whole is not None
        assert not whole.lost
        told = shown["found_by_scan"]
        assert isinstance(told, list)
        [found] = told
        assert (found["key"], found["severity"]) == (COLOUR_KEY, "major")
        assert str(found["ask"]).startswith(
            "the face of Mara keeps 0% of the colour of their face in R1, the face picture it "
            "was made from (read inside the face only)"
        )
        assert unmeasured(shown) == []

    def test_a_colourful_face_on_a_grey_plate_is_no_loss(
        self, several: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        laid(several, sheet=real.source, place=real.kept, plate=composed.grey_place)
        whole = measure_edit(composed.grey_place, real.source, SubprocessRunner(), CHECK)

        shown = several.sheet_json("plate")

        assert whole is not None
        assert whole.lost
        assert (shown["found_by_scan"], unmeasured(shown)) == ([], [])

    def test_the_text_sheet_tells_it_found_by_a_measure(
        self, several: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        laid(several, sheet=real.source, place=real.kept, plate=composed.grey_face)

        done = several.sheet("plate")

        assert done.status == EXIT_OK, done.err
        assert "found by a measure, told here and not asked" in done.out
        assert "S1  [major]  colour_kept: the face of Mara keeps 0%" in done.out

    def test_without_the_face_models_it_is_named_as_not_measured(
        self, several: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        def missing() -> FaceModels:
            raise MissingPackageError("falkit judge needs the Python package cv2")

        laid(
            with_faces(several, missing),
            sheet=real.source,
            place=real.kept,
            plate=composed.grey_face,
        )

        shown = several.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert unmeasured(shown) == [
            "colour not measured: the picture is made from 2 pictures (R1, R2), and its faces "
            "could not be read: falkit judge needs the Python package cv2"
        ]

    def test_a_person_shown_without_a_face_picture_among_them_is_named(
        self, make_judge: MakeJudge, real: Plates, composed: Composed
    ) -> None:
        sheet = still("sheet", shows=shows(people=PEOPLE))
        place = still("place", input={"prompt": "the pier"})
        two = plate_edit("sheet", "place") | {"shows": shows(people=[person(), person("Ilya")])}
        rig = with_faces(edited(make_judge, sheet, place, two))
        laid(rig, sheet=real.source, place=real.kept, plate=composed.grey_place)

        shown = rig.sheet_json("plate")

        assert unmeasured(shown) == [
            "colour not measured for every face: the picture is made from 2 pictures (R1, R2); "
            "none of them is a face picture of Ilya"
        ]

    def test_a_plate_whose_face_lost_its_colour_is_no_skin_reference(
        self, make_judge: MakeJudge, real: Plates, composed: Composed
    ) -> None:
        sheet = still("sheet", shows=shows(people=PEOPLE))
        place = still("place", input={"prompt": "the pier"})
        rig = edited(make_judge, sheet, place, plate_edit("sheet", "place"), scene_from("plate"))
        with_faces(rig)
        laid(rig, sheet=real.source, place=real.kept, plate=composed.grey_face, scene=real.kept)
        judged_plate(rig)

        assert skin_of(rig.sheet_json("scene")) == (
            [],
            [
                "no skin colour question for Mara: every reference (R1) was found to have lost "
                "colour when judged"
            ],
        )


@pytest.fixture
def one_face_picture(make_judge: MakeJudge) -> JudgeRig:
    """A plate of Mara edited from her face sheet alone, as a state edit to a new ground is."""
    sheet = still("sheet", shows=shows(people=PEOPLE))
    return with_faces(edited(make_judge, sheet, plate_edit("sheet")))


@requires_ffmpeg
class TestAnEditOfOneFacePicture:
    def test_a_new_grey_ground_round_a_colourful_face_is_no_loss(
        self, one_face_picture: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        laid(one_face_picture, sheet=real.source, plate=composed.grey_place)
        whole = measure_edit(composed.grey_place, real.source, SubprocessRunner(), CHECK)

        shown = one_face_picture.sheet_json("plate")

        assert whole is not None
        assert whole.lost
        assert (shown["found_by_scan"], unmeasured(shown)) == ([], [])

    def test_a_face_that_lost_its_colour_is_a_told_loss_though_the_ground_kept_its_own(
        self, one_face_picture: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        laid(one_face_picture, sheet=real.source, plate=composed.grey_face)

        told = one_face_picture.sheet_json("plate")["found_by_scan"]
        assert isinstance(told, list)
        [found] = told

        assert str(found["ask"]).startswith(
            "the face of Mara keeps 0% of the colour of their face in R1, the face picture it "
            "was made from (read inside the face only)"
        )

    def test_without_the_face_models_the_whole_picture_is_not_held_against_it(
        self, one_face_picture: JudgeRig, real: Plates, composed: Composed
    ) -> None:
        def missing() -> FaceModels:
            raise MissingPackageError("falkit judge needs the Python package cv2")

        laid(with_faces(one_face_picture, missing), sheet=real.source, plate=composed.grey_place)

        shown = one_face_picture.sheet_json("plate")

        assert shown["found_by_scan"] == []
        assert unmeasured(shown) == [
            "colour not measured: the picture is made from R1, and its faces could not be "
            "read: falkit judge needs the Python package cv2"
        ]


def scene_from(source: str) -> Json:
    """A still of Mara drawn from one plate of her, which is then her face reference R1."""
    return still(
        "scene",
        endpoint=EDIT_ENDPOINT,
        input={"prompt": "Mara on the pier", "resolution": "2K", **refs(source)},
        depends_on=[source],
        shows=shows(people=PEOPLE),
    )


def judged_plate(rig: JudgeRig) -> JudgeRig:
    done = rig.record("plate", passing_answer(rig))
    assert done.status == EXIT_OK, done.err
    return rig


def skin_of(shown: Json) -> tuple[list[str], list[str]]:
    """The keys of the scene's skin questions, and its notes about skin colour."""
    questions = shown["questions"]
    assert isinstance(questions, list)
    keys = [str(each["key"]) for each in questions if str(each["key"]).startswith(SKIN_KEY)]
    return keys, [note for note in colour_notes(shown) if "skin colour" in note]


def mangled_record(rig: JudgeRig, change: Callable[[str, str], str]) -> None:
    """The plate's record rewritten by `change`, given its text and the sha256 it holds."""
    path = rig.files["plate#1"]
    record = path.with_name(path.name + ".judge.json")
    text = record.read_text(encoding="utf-8")
    record.write_text(change(text, json.loads(text)["sha256"]), encoding="utf-8")


@pytest.fixture
def plated(make_judge: MakeJudge) -> JudgeRig:
    # The scene is made from a face picture of Mara, so its colour is read inside her face.
    return with_faces(edited(make_judge, still("sheet"), plate_edit("sheet"), scene_from("plate")))


@requires_ffmpeg
class TestSkinColourAgainstThePlate:
    def test_a_plate_that_lost_its_colour_is_no_skin_reference(
        self, plated: JudgeRig, real: Plates
    ) -> None:
        rig = judged_plate(laid(plated, sheet=real.source, plate=real.bleached, scene=real.kept))

        assert skin_of(rig.sheet_json("scene")) == (
            [],
            [
                "no skin colour question for Mara: every reference (R1) was found to have lost "
                "colour when judged"
            ],
        )

    def test_a_plate_that_kept_its_colour_is_compared_without_a_note(
        self, plated: JudgeRig, real: Plates
    ) -> None:
        rig = judged_plate(laid(plated, sheet=real.source, plate=real.kept, scene=real.kept))

        assert skin_of(rig.sheet_json("scene")) == ([MARA_SKIN], [])

    def test_a_plate_not_judged_yet_is_compared_and_named(
        self, plated: JudgeRig, real: Plates
    ) -> None:
        rig = laid(plated, sheet=real.source, plate=real.kept, scene=real.kept)

        assert skin_of(rig.sheet_json("scene")) == ([MARA_SKIN], [NOT_MEASURED])

    def test_a_judged_plate_whose_measure_could_not_run_is_named(
        self, plated: JudgeRig, real: Plates
    ) -> None:
        rig = judged_plate(laid(plated, sheet=real.grey, plate=real.grey, scene=real.kept))

        assert skin_of(rig.sheet_json("scene")) == ([MARA_SKIN], [NOT_MEASURED])

    def test_a_judged_plate_drawn_from_words_alone_is_named(
        self, make_judge: MakeJudge, real: Plates
    ) -> None:
        plate = still("plate", shows=shows(people=PEOPLE))
        rig = edited(make_judge, plate, scene_from("plate"))
        judged_plate(laid(rig, plate=real.grey, scene=real.kept))

        assert skin_of(rig.sheet_json("scene")) == ([MARA_SKIN], [NOT_MEASURED])

    @pytest.mark.parametrize(
        "change",
        [
            lambda text, sha: "{",
            lambda text, sha: text.replace(sha, "0" * 64),
        ],
        ids=["unreadable", "for other bytes"],
    )
    def test_a_lost_plate_whose_record_cannot_be_trusted_is_compared_and_named(
        self, plated: JudgeRig, real: Plates, change: Callable[[str, str], str]
    ) -> None:
        rig = judged_plate(laid(plated, sheet=real.source, plate=real.bleached, scene=real.kept))
        mangled_record(rig, change)

        assert skin_of(rig.sheet_json("scene")) == ([MARA_SKIN], [NOT_MEASURED])
