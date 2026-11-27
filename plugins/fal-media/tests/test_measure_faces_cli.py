"""`falkit measure faces`: the chosen take's faces against each person's references, kept beside
it; replayed from the live run on the CC0 photo."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from fakes_faces import LIVE_METHOD, LIVE_SIMILARITY, ReplayDetector, TableEmbedder, live_boxes
from fal_judge_docs import person, shows, still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_plan_docs import Json, clip_from
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP
from falkit.face_frames import ColourFrame
from falkit.face_models import FaceModels
from falkit.face_skin import lab_of
from falkit.fetch_process import ProcessRunner
from falkit.measure_cli import MeasureCommand, MeasureTools
from falkit.metrics_file import metrics_path, read_metrics
from falkit.ml_packages import MissingPackageError
from falkit.plan_input import REF_PREFIX

MakeJudge = Callable[..., JudgeRig]
FULL_HD, HALF = (1920, 1280), (960, 640)
TAKE = live_boxes(FULL_HD)
HALF_BOXES = live_boxes(HALF)
# The take holds both faces; a reference picture holds only the left one, at half size.
MODELS = FaceModels(
    ReplayDetector({FULL_HD: (TAKE["A"], TAKE["B"]), HALF: (HALF_BOXES["A"],)}),
    TableEmbedder(
        {TAKE["A"]: "A1920", TAKE["B"]: "B1920", HALF_BOXES["A"]: "A960"}, LIVE_SIMILARITY
    ),
    LIVE_METHOD,
)
SKIN_BGR = (140, 172, 224)
_, SKIN_A, SKIN_B = lab_of(*SKIN_BGR)
# One colour all over, so the skin matches the sheet's and nothing drifts.
SKIN = {"a": round(SKIN_A, 1), "b": round(SKIN_B, 1)}
MARA = {
    "person": "Mara",
    "readable": True,
    "similarity": {"median": 0.624, "min": 0.624},
    "skin": SKIN | {"sheet_drift": 0.0},
}
EXTRA = {"readable": True, "skin": SKIN}


def painted(size: tuple[int, int]) -> ColourFrame:
    width, height = size
    return ColourFrame(0.0, width, height, bytes(SKIN_BGR) * (width * height))


def frames(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    """A take is the photo at full HD, any picture the photo at half size."""
    yield painted(FULL_HD if path.suffix == ".mp4" else HALF)


def missing() -> FaceModels:
    raise MissingPackageError("falkit measure faces needs the Python package mediapipe")


def shot(*sources: str, **person_changes: object) -> Json:
    return clip_from(*sources, shows=shows(people=[person("Mara", **person_changes)]))


def sheet(step_id: str = "sheet") -> Json:
    return still(step_id, shows=shows(people=[person()]))


class Measured:
    def __init__(self, rig: JudgeRig, models: Callable[[], FaceModels] = lambda: MODELS) -> None:
        self.rig = rig
        self.command = MeasureCommand(
            rig.sources, lambda: rig.journal, MeasureTools(models, frames)
        )

    def run(self, step: str = "shot", *extra: str) -> tuple[int, str, str]:
        args = build_parser([self.command]).parse_args(
            ["measure", "faces", str(self.rig.plan_path), "--step", step, *extra]
        )
        out, err = io.StringIO(), io.StringIO()
        status = execute(self.command, args, out, err)
        return status, out.getvalue(), err.getvalue()


@pytest.fixture
def film(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(sheet(), shot("sheet", references=[f"{REF_PREFIX}sheet"]))
    rig.lay(Laid("sheet"), Laid("shot", kind="video"))
    return rig


def take_of(rig: JudgeRig, step: str = "shot") -> Path:
    return rig.files[f"{step}#1"]


def faces_of(rig: JudgeRig) -> list[object]:
    take = take_of(rig)
    kept = read_metrics(take, digest_of(take.read_bytes()))
    assert kept is not None
    faces = kept["faces"]
    assert isinstance(faces, list)
    return faces


class TestAMeasuredTake:
    def test_the_faces_are_kept_beside_the_take_under_its_bytes(self, film: JudgeRig) -> None:
        status, out, err = Measured(film).run()

        assert (status, err) == (EXIT_OK, "")
        take = take_of(film)
        kept = read_metrics(take, digest_of(take.read_bytes()))
        assert kept == {
            "faces": [MARA, EXTRA],
            "method": [method.as_document() for method in LIVE_METHOD],
        }
        assert f"kept in {metrics_path(take).name}" in out
        assert f"Mara: similarity median 0.624, min 0.624, skin a* {SKIN['a']}" in out
        assert "0.0 from the sheet" in out
        assert "an extra face" in out
        assert out.rstrip().endswith("their floors are UNTESTED (data/face_identity.json)")

    def test_a_person_with_no_reference_cannot_be_read_and_the_faces_are_extra(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(sheet(), shot("sheet", references=[f"{REF_PREFIX}sheet"]))
        document = rig.plan_now()
        document["requests"][1]["shows"]["people"].append(person("Ilya"))  # type: ignore[index]
        rig.plan_path.write_text(json.dumps(document), encoding="utf-8")
        rig.lay(Laid("sheet"), Laid("shot", kind="video"))

        status, out, _ = Measured(rig).run()

        assert status == EXIT_OK
        faces = faces_of(rig)
        assert faces == [MARA, {"person": "Ilya", "readable": False}, EXTRA]
        # The face found is scored and listed: it is not too small, it matches nobody shown.
        assert "Ilya: no face of the file was matched to them; 1 face matches nobody" in out
        assert "an extra face, like nobody the request shows: skin" in out

    def test_a_picture_is_measured_and_nothing_on_its_judge_sheet_changes(
        self, film: JudgeRig
    ) -> None:
        before = film.sheet("sheet")
        assert before.status == EXIT_OK, before.err

        status, _, err = Measured(film).run("sheet")

        assert (status, err) == (EXIT_OK, "")
        assert metrics_path(take_of(film, "sheet")).is_file()
        assert film.sheet("sheet") == before


class TestOnePictureOfSeveral:
    @pytest.fixture
    def pair(self, make_judge: MakeJudge) -> JudgeRig:
        rig = make_judge(sheet("pair"))
        rig.lay(Laid("pair", images=2))
        return rig

    def test_a_call_that_made_two_pictures_is_refused_with_the_option_that_names_one(
        self, pair: JudgeRig
    ) -> None:
        status, out, err = Measured(pair).run("pair")

        assert (status, out) == (EXIT_REFUSED, "")
        assert "made 2 files" in err
        assert "--image N" in err

    def test_the_picture_named_is_the_one_measured(self, pair: JudgeRig) -> None:
        status, _, err = Measured(pair).run("pair", "--image", "2")

        assert (status, err) == (EXIT_OK, "")
        assert metrics_path(pair.files["pair#1.2"]).is_file()
        assert not metrics_path(pair.files["pair#1"]).exists()

    def test_the_first_picture_is_image_one(self, pair: JudgeRig) -> None:
        status, _, err = Measured(pair).run("pair", "--image", "1")

        assert (status, err) == (EXIT_OK, "")
        assert metrics_path(pair.files["pair#1"]).is_file()
        assert not metrics_path(pair.files["pair#1.2"]).exists()

    def test_a_picture_past_the_last_is_refused_with_the_count(self, pair: JudgeRig) -> None:
        status, _, err = Measured(pair).run("pair", "--image", "3")

        assert status == EXIT_REFUSED
        assert "has no image 3" in err
        assert "made 2" in err

    def test_a_number_below_one_is_no_picture(self, pair: JudgeRig) -> None:
        with pytest.raises(SystemExit):
            Measured(pair).run("pair", "--image", "0")

    def test_a_call_that_made_one_picture_takes_image_one_and_refuses_two(
        self, film: JudgeRig
    ) -> None:
        assert Measured(film).run("sheet", "--image", "1")[0] == EXIT_OK
        status, _, err = Measured(film).run("sheet", "--image", "2")

        assert status == EXIT_REFUSED
        assert "has no image 2" in err


MASTER_SIZE = (480, 320)
MASTER_BOX = live_boxes(HALF)["B"]


def master_models() -> FaceModels:
    """The wrong plate scores 0.62 against the take's face; the master, 0.45."""
    detector = ReplayDetector(
        {FULL_HD: (TAKE["A"], TAKE["B"]), HALF: (HALF_BOXES["A"],), MASTER_SIZE: (MASTER_BOX,)}
    )
    names = {TAKE["A"]: "A1920", TAKE["B"]: "B1920", HALF_BOXES["A"]: "A960", MASTER_BOX: "M480"}
    table = dict(LIVE_SIMILARITY)
    table |= {frozenset({"A1920", "M480"}): 0.45, frozenset({"B1920", "M480"}): 0.2}
    return FaceModels(detector, TableEmbedder(names, table), LIVE_METHOD)


def master_frames(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    if path.name.startswith("master"):
        yield painted(MASTER_SIZE)
    elif path.name.startswith("earlier"):
        yield painted(HALF)
    else:
        yield from frames(path, runner)


class TestAnIdentityMaster:
    def film_with_master(self, make_judge: MakeJudge) -> JudgeRig:
        wrong = sheet("wrong") | {"input": {"prompt": "an old plate"}}
        master = sheet("master")
        both = shot("wrong", references=[f"{REF_PREFIX}wrong"], identity=f"{REF_PREFIX}master")
        rig = make_judge(wrong, master, both)
        rig.lay(Laid("wrong"), Laid("master"), Laid("shot", kind="video"))
        return rig

    def test_a_take_started_from_a_wrong_plate_is_compared_with_the_master(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.film_with_master(make_judge)
        measured = Measured(rig)
        measured.command = MeasureCommand(
            rig.sources, lambda: rig.journal, MeasureTools(master_models, master_frames)
        )

        status, _, err = measured.run()

        assert (status, err) == (EXIT_OK, "")
        [mara, *_] = faces_of(rig)
        assert isinstance(mara, dict)
        assert mara["similarity"] == {"median": 0.45, "min": 0.45}

    def test_a_take_of_the_person_that_passed_lends_no_face_beside_the_master(
        self, make_judge: MakeJudge
    ) -> None:
        earlier = clip_from(id="earlier", shows=shows(people=[person()]))
        both = shot("sheet", identity=f"{REF_PREFIX}master")
        rig = make_judge(sheet(), sheet("master") | {"input": {"prompt": "master"}}, earlier, both)
        rig.lay(Laid("sheet"), Laid("master"), Laid("earlier", kind="video"))
        rig.lay(Laid("shot", kind="video"))
        passed = take_of(rig, "earlier")
        record = {"sha256": digest_of(passed.read_bytes()), "decision": "pass"}
        passed.with_name(passed.name + ".judge.json").write_text(json.dumps(record))
        measured = Measured(rig)
        measured.command = MeasureCommand(
            rig.sources, lambda: rig.journal, MeasureTools(master_models, master_frames)
        )

        status, _, _ = measured.run()

        [mara, *_] = faces_of(rig)
        assert isinstance(mara, dict)
        assert (status, mara["similarity"]) == (EXIT_OK, {"median": 0.45, "min": 0.45})

    def test_without_a_master_the_same_take_is_compared_with_the_plate(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(sheet("wrong"), shot("wrong", references=[f"{REF_PREFIX}wrong"]))
        rig.lay(Laid("wrong"), Laid("shot", kind="video"))

        Measured(rig).run()

        [mara, *_] = faces_of(rig)
        assert isinstance(mara, dict)
        assert mara["similarity"] == {"median": 0.624, "min": 0.624}


class TestAcceptedTakes:
    def lay_accepted(self, rig: JudgeRig, decision: str) -> None:
        rig.lay(Laid("earlier", kind="video"), Laid("shot", kind="video"))
        earlier = take_of(rig, "earlier")
        record = {"sha256": digest_of(earlier.read_bytes()), "decision": decision}
        earlier.with_name(earlier.name + ".judge.json").write_text(json.dumps(record))

    def test_a_take_of_the_person_alone_that_passed_lends_its_first_face(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(clip_from(id="earlier", shows=shows(people=[person()])), shot())
        self.lay_accepted(rig, "pass")
        measured = Measured(rig)
        measured.command = MeasureCommand(
            rig.sources, lambda: rig.journal, MeasureTools(lambda: MODELS, by_step)
        )

        status, _, _ = measured.run()

        assert status == EXIT_OK
        faces = faces_of(rig)
        assert faces == [MARA | {"skin": SKIN}, EXTRA]

    def test_one_that_did_not_pass_lends_nothing(self, make_judge: MakeJudge) -> None:
        rig = make_judge(clip_from(id="earlier", shows=shows(people=[person()])), shot())
        self.lay_accepted(rig, "redraw")
        measured = Measured(rig)
        measured.command = MeasureCommand(
            rig.sources, lambda: rig.journal, MeasureTools(lambda: MODELS, by_step)
        )

        status, _, _ = measured.run()

        faces = faces_of(rig)
        assert (status, faces[0]) == (EXIT_OK, {"person": "Mara", "readable": False})


def by_step(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    """The earlier take opens on the half-size photo, the measured one on the full one."""
    yield painted(HALF if path.name.startswith("earlier") else FULL_HD)


class TestRefusals:
    def test_a_missing_package_is_a_setup_fault_and_nothing_is_written(
        self, film: JudgeRig
    ) -> None:
        status, out, err = Measured(film, missing).run()

        assert (status, out) == (EXIT_SETUP, "")
        assert "mediapipe" in err
        assert not metrics_path(take_of(film)).exists()

    def test_a_request_with_no_fetched_file_is_refused_before_any_model_opens(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(sheet(), shot("sheet"))
        rig.lay(Laid("sheet"))

        status, _, err = Measured(rig, missing).run()

        assert status == EXIT_REFUSED
        assert "nothing to judge yet" in err
