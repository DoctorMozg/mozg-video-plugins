"""The colour an edit keeps: ffmpeg's mean saturation, the share of the source's, the data file."""

from __future__ import annotations

import copy
import json
import subprocess
from collections.abc import Callable, Generator, Mapping, Sequence
from datetime import date
from pathlib import Path

import pytest
from fakes_faces import ReplayDetector, TableEmbedder
from fal_colour_docs import (
    BLEACHED_SHARE,
    SOURCE_SATURATION,
    GroundPlates,
    Plates,
    ground_plates,
    plates,
)
from fal_fetch_docs import requires_ffmpeg
from falkit.config import COLOUR_CHECK_PATH
from falkit.face_frames import ColourFrame
from falkit.face_identity import IdentityRules
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_process import ProcessResult, ProcessRunner, SubprocessRunner
from falkit.judge_colour import (
    ColourCheck,
    ColourCheckError,
    ColourKept,
    ColourMeasureError,
    FaceColours,
    FacePicture,
    Region,
    colour_kept,
    face_region,
    mean_saturation,
    measure_edit,
    shipped_colour_check,
    subject_saturation,
)
from falkit.metrics_file import Method

Document = dict[str, object]
# The line ffmpeg 6.1.1 logged for a picture on 2026-11-02, address included.
MEASURED_LINE = "[Parsed_metadata_1 @ 0x5790b0b12ec0] lavfi.signalstats.SATAVG=62.3333\n"
CHECK = ColourCheck("test", "chosen for the test", date(2026, 11, 2), 0.5, 1.0)


class Told:
    """A runner that answers every command with one result and keeps what it was asked."""

    def __init__(self, result: ProcessResult) -> None:
        self._result = result
        self.asked: list[list[str]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.asked.append(list(args))
        return self._result


@pytest.fixture(scope="module")
def real() -> Plates:
    return plates()


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    found = tmp_path / "plate.png"
    found.write_bytes(b"stands in for a picture; the runner never opens it")
    return found


@pytest.fixture
def document() -> Document:
    loaded = json.loads(COLOUR_CHECK_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def refusal(document: object) -> str:
    with pytest.raises(ColourCheckError) as caught:
        ColourCheck.parse(document, "data")
    return str(caught.value)


def changed(document: Document, change: Callable[[Document], None]) -> Document:
    found = copy.deepcopy(document)
    change(found)
    return found


def _thresholds(document: Document) -> dict[str, dict[str, object]]:
    found = document["thresholds"]
    assert isinstance(found, dict)
    return found


def _threshold(name: str, value: object) -> Callable[[Document], None]:
    def change(document: Document) -> None:
        _thresholds(document)[name]["value"] = value

    return change


def _without(name: str, key: str | None = None) -> Callable[[Document], None]:
    """Drops a threshold, or one key of it."""

    def change(document: Document) -> None:
        found = _thresholds(document)
        if key is None:
            del found[name]
        else:
            del found[name][key]

    return change


@requires_ffmpeg
class TestMeasuredByFfmpeg:
    def test_a_grey_picture_has_no_saturation(self, real: Plates) -> None:
        assert mean_saturation(real.grey, SubprocessRunner()) == 0

    def test_the_source_measures_what_it_measured_when_the_test_was_written(
        self, real: Plates
    ) -> None:
        assert mean_saturation(real.source, SubprocessRunner()) == pytest.approx(
            SOURCE_SATURATION, rel=0.01
        )

    def test_a_bleached_edit_keeps_a_small_share_and_has_lost_its_colour(
        self, real: Plates
    ) -> None:
        found = measure_edit(real.bleached, real.source, SubprocessRunner(), CHECK)

        assert found is not None
        assert found.share == pytest.approx(BLEACHED_SHARE, abs=0.01)
        assert found.lost

    def test_an_edit_that_kept_its_colour_is_no_loss(self, real: Plates) -> None:
        found = measure_edit(real.kept, real.source, SubprocessRunner(), CHECK)

        assert found is not None
        assert found.share == pytest.approx(0.9, abs=0.02)
        assert not found.lost

    def test_an_edit_of_a_grey_source_is_not_compared(self, real: Plates) -> None:
        assert measure_edit(real.source, real.grey, SubprocessRunner(), CHECK) is None

    def test_a_file_that_is_no_picture_is_refused_with_its_name(self, picture: Path) -> None:
        with pytest.raises(ColourMeasureError, match=r"ffmpeg could not measure 'plate\.png'"):
            mean_saturation(picture, SubprocessRunner())


@pytest.fixture(scope="module")
def grounded() -> GroundPlates:
    return ground_plates()


@requires_ffmpeg
class TestASubjectOnAPlainGround:
    def test_the_whole_picture_reads_the_ground_as_lost_colour(
        self, real: Plates, grounded: GroundPlates
    ) -> None:
        found = measure_edit(grounded.kept, real.source, SubprocessRunner(), CHECK)

        assert found is not None
        assert found.lost
        assert not found.subject_only

    def test_the_subject_alone_kept_its_colour(self, real: Plates, grounded: GroundPlates) -> None:
        found = measure_edit(
            grounded.kept, real.source, SubprocessRunner(), CHECK, plain_ground=True
        )

        assert found is not None
        assert found.subject_only
        assert found.share > 0.9
        assert not found.lost

    def test_a_subject_that_lost_its_colour_is_still_a_loss(
        self, real: Plates, grounded: GroundPlates
    ) -> None:
        found = measure_edit(
            grounded.bleached, real.source, SubprocessRunner(), CHECK, plain_ground=True
        )

        assert found is not None
        assert found.subject_only
        assert found.share < 0.2
        assert found.lost

    def test_a_ground_more_colourful_than_the_subject_is_not_cut_away(
        self, real: Plates, grounded: GroundPlates
    ) -> None:
        whole = measure_edit(grounded.on_colour, real.source, SubprocessRunner(), CHECK)
        asked = measure_edit(
            grounded.on_colour, real.source, SubprocessRunner(), CHECK, plain_ground=True
        )

        assert whole is not None
        assert asked == whole
        assert not asked.subject_only

    def test_a_picture_without_a_ground_is_measured_whole(self, real: Plates) -> None:
        whole = measure_edit(real.kept, real.source, SubprocessRunner(), CHECK)
        asked = measure_edit(real.kept, real.source, SubprocessRunner(), CHECK, plain_ground=True)

        assert whole is not None
        assert asked is not None
        assert not asked.subject_only
        assert asked.share == pytest.approx(whole.share)

    def test_the_source_is_read_over_its_central_half(
        self, real: Plates, grounded: GroundPlates
    ) -> None:
        centre = mean_saturation(real.source, SubprocessRunner(), Region(0.25, 0.25, 0.5, 0.5))
        subject = subject_saturation(grounded.kept, SubprocessRunner())

        found = measure_edit(
            grounded.kept, real.source, SubprocessRunner(), CHECK, plain_ground=True
        )

        assert subject is not None
        assert found is not None
        assert found.source == pytest.approx(centre)
        assert found.edit == pytest.approx(subject)


class TestReadingFfmpeg:
    def test_the_logged_value_is_read(self, picture: Path) -> None:
        runner = Told(ProcessResult(0, "", f"frame:0 pts:0\n{MEASURED_LINE}"))

        assert mean_saturation(picture, runner) == pytest.approx(62.3333)

    def test_only_the_first_frame_of_the_picture_is_measured(self, picture: Path) -> None:
        runner = Told(ProcessResult(0, "", MEASURED_LINE))

        mean_saturation(picture, runner)

        assert runner.asked[0][runner.asked[0].index("-frames:v") + 1] == "1"

    @pytest.mark.parametrize(
        ("stderr", "message"),
        [
            ("frame:0 pts:0\n", r"ffmpeg gave no mean saturation for 'plate\.png'"),
            ("lavfi.signalstats.SATAVG=nan\n", r"a mean saturation of 'nan'"),
            ("lavfi.signalstats.SATAVG=-1\n", r"a mean saturation of '-1'"),
        ],
        ids=["no value", "not a number", "below zero"],
    )
    def test_a_value_that_cannot_be_a_saturation_is_refused(
        self, picture: Path, stderr: str, message: str
    ) -> None:
        with pytest.raises(ColourMeasureError, match=message):
            mean_saturation(picture, Told(ProcessResult(0, "", stderr)))

    def test_a_missing_picture_is_refused_before_ffmpeg_runs(self, tmp_path: Path) -> None:
        runner = Told(ProcessResult(0, "", MEASURED_LINE))

        with pytest.raises(ValueError, match="picture must be a file"):
            mean_saturation(tmp_path / "gone.png", runner)
        assert runner.asked == []


class TestTheShare:
    @pytest.mark.parametrize(
        ("edit", "lost"),
        [(0.31, True), (1.9, True), (2.0, False), (3.85, False), (8.0, False)],
        ids=["the measured loss", "just below half", "exactly half", "all", "more colour"],
    )
    def test_an_edit_is_lost_only_below_the_share(self, edit: float, lost: bool) -> None:
        found = colour_kept(edit, 4.0, CHECK)

        assert found is not None
        assert found.lost is lost

    def test_the_share_is_the_edit_over_the_source(self) -> None:
        assert ColourKept(0.31, 3.85, 0.5).share == pytest.approx(0.0805, abs=0.0001)

    @pytest.mark.parametrize("source", [0.0, 0.5, 1.0], ids=["grey", "faint", "at the floor"])
    def test_a_source_at_or_below_the_floor_is_not_compared(self, source: float) -> None:
        assert colour_kept(0.0, source, CHECK) is None

    def test_a_source_just_above_the_floor_is_compared(self) -> None:
        assert colour_kept(0.0, 1.01, CHECK) is not None

    @pytest.mark.parametrize(
        ("edit", "source", "share", "message"),
        [
            (-0.1, 3.0, 0.5, "edit must be a saturation"),
            (1.0, 0.0, 0.5, "source must be a positive saturation"),
            (1.0, 3.0, 0.0, "min_share must be above 0"),
            (1.0, 3.0, 1.5, "min_share must be above 0"),
            (float("nan"), 3.0, 0.5, "edit must be a saturation"),
        ],
        ids=["negative edit", "grey source", "no share", "share above all", "edit not a number"],
    )
    def test_values_that_are_no_saturation_are_refused(
        self, edit: float, source: float, share: float, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            ColourKept(edit, source, share)

    def test_a_negative_source_is_refused_before_the_floor_is_compared(self) -> None:
        with pytest.raises(ValueError, match="source must be a saturation, 0 or more"):
            colour_kept(1.0, -2.0, CHECK)


class TestTheDataFile:
    def test_the_shipped_file_reads_with_its_source_and_date(self) -> None:
        found = shipped_colour_check()

        assert found.version == "start-2"
        assert found.decided_on == date(2026, 11, 5)
        assert "UNTESTED" in found.source
        assert (found.min_share, found.min_source) == (0.5, 1.0)

    def test_each_threshold_says_its_unit_and_what_it_decides(self, document: Document) -> None:
        thresholds = document["thresholds"]
        assert isinstance(thresholds, dict)

        assert sorted(thresholds) == ["min_share", "min_source"]
        assert all(
            entry["unit"].strip() and entry["means"].strip() for entry in thresholds.values()
        )

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda d: d.update(schema_version=2), "schema_version: must be 1"),
            (lambda d: d.pop("source"), "the file: lacks source"),
            (lambda d: d.update(extra=1), "the file: has unexpected extra"),
            (lambda d: d.update(decided_on="2 November"), "decided_on: must be a date"),
            (lambda d: d.update(what=" "), "what: must be a non-empty text"),
            (_threshold("min_share", 0), r"min_share/value: must be a number from 0\.01 to 1"),
            (_threshold("min_share", 1.2), r"min_share/value: must be a number from 0\.01 to 1"),
            (_threshold("min_source", -1), r"min_source/value: must be a number from 0 to 50"),
            (_threshold("min_source", True), r"min_source/value: must be a number"),
            (_without("min_source"), "thresholds: lacks min_source"),
            (_without("min_share", "unit"), "min_share: lacks unit"),
        ],
        ids=[
            "other schema",
            "no source",
            "unknown key",
            "no date",
            "empty what",
            "no share",
            "share above all",
            "negative floor",
            "a bool",
            "no floor",
            "no unit",
        ],
    )
    def test_a_broken_file_is_refused_at_its_place(
        self, document: Document, change: Callable[[Document], None], message: str
    ) -> None:
        with pytest.raises(ColourCheckError, match=message):
            ColourCheck.parse(changed(document, change), "data")

    def test_a_file_that_is_no_object_is_refused(self) -> None:
        assert "the file: must be an object" in refusal([])

    def test_a_missing_file_is_refused_as_unreadable(self, tmp_path: Path) -> None:
        with pytest.raises(ColourCheckError):
            ColourCheck.load(tmp_path / "missing.json")


POINTS = ((20.0, 24.0), (44.0, 24.0), (32.0, 34.0), (22.0, 46.0), (42.0, 46.0))
BOX = FaceBox(8.0, 8.0, 48.0, 48.0, POINTS, 0.9)
SQUARE = (64, 64)
# The inner face of BOX in a 64-pixel square: x 20 to 44, y 24 to 46.
INNER = Region(20 / 64, 24 / 64, 24 / 64, 22 / 64)


def blank(size: tuple[int, int]) -> ColourFrame:
    return ColourFrame(0.0, *size, b"")


class TestTheFaceRegion:
    def test_it_is_the_bounds_of_the_eyes_nose_and_mouth_corners(self) -> None:
        assert face_region(blank(SQUARE), BOX) == INNER

    def test_points_past_the_edge_are_held_at_it(self) -> None:
        moved = tuple((x + 30.0, y) for x, y in POINTS)
        box = FaceBox(38.0, 8.0, 48.0, 48.0, moved, 0.9)

        found = face_region(blank(SQUARE), box)

        assert found == Region(50 / 64, 24 / 64, 14 / 64, 22 / 64)

    def test_points_in_one_line_have_no_region(self) -> None:
        flat = tuple((x, 30.0) for x, _ in POINTS)

        assert face_region(blank(SQUARE), FaceBox(8.0, 8.0, 48.0, 48.0, flat, 0.9)) is None

    @pytest.mark.parametrize(
        "shares",
        [(-0.1, 0.0, 0.5, 0.5), (0.6, 0.0, 0.5, 0.5), (0.0, 0.0, 0.0, 0.5), (0.0, 0.0, 0.5, 1.2)],
        ids=["left of the picture", "past its right", "no width", "past its foot"],
    )
    def test_a_region_outside_its_picture_is_refused(
        self, shares: tuple[float, float, float, float]
    ) -> None:
        with pytest.raises(ValueError, match="a region"):
            Region(*shares)

    def test_the_crop_comes_before_the_measure(self, picture: Path) -> None:
        runner = Told(ProcessResult(0, "", MEASURED_LINE))

        mean_saturation(picture, runner, INNER)

        measured = runner.asked[0][runner.asked[0].index("-vf") + 1]
        assert measured.startswith("crop=w=iw*0.375000:h=ih*0.343750:x=iw*0.312500:y=ih*0.375000,")
        assert measured.endswith(",signalstats,metadata=mode=print:key=lavfi.signalstats.SATAVG")


@requires_ffmpeg
class TestARegionMeasuredByFfmpeg:
    @pytest.fixture(scope="class")
    def half_grey(self, tmp_path_factory: pytest.TempPathFactory, real: Plates) -> Path:
        """The source with its left half turned grey."""
        path = tmp_path_factory.mktemp("half") / "half.png"
        graph = "[0]split[a][b];[a]hue=s=0[g];[b]crop=32:64:32:0[c];[g][c]overlay=32:0"
        command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(real.source)]
        command += ["-filter_complex", graph, str(path)]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
        return path

    def test_only_the_region_is_read(self, half_grey: Path) -> None:
        left, right = Region(0.0, 0.0, 0.5, 1.0), Region(0.5, 0.0, 0.5, 1.0)

        assert mean_saturation(half_grey, SubprocessRunner(), left) == 0
        assert mean_saturation(half_grey, SubprocessRunner(), right) > 10


RULES = IdentityRules("test", date(2026, 11, 5), 0.4, 0.7, 0.9, 40, 0.5)
METHOD = (Method("yunet", "test"),)


class ByPicture:
    """Answers ffmpeg with a mean saturation chosen for each picture and region it is asked."""

    def __init__(self, values: Mapping[tuple[str, Region], float]) -> None:
        self._values = {(name, region.crop): value for (name, region), value in values.items()}

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        name = Path(args[args.index("-i") + 1]).name
        crop = args[args.index("-vf") + 1].split(",")[0]
        value = self._values[name, crop]
        return ProcessResult(0, "", f"lavfi.signalstats.SATAVG={value}\n")


def sized(sizes: Mapping[str, tuple[int, int]]) -> Callable[..., Generator[ColourFrame]]:
    def frames(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
        yield blank(sizes[path.name])

    return frames


@pytest.fixture
def pictures(tmp_path: Path) -> dict[str, Path]:
    found = {}
    for name in ("edit.png", "sheet.png", "plate.png", "ilya.png"):
        found[name] = tmp_path / name
        found[name].write_bytes(b"the runner is a fake")
    return found


def colours(
    boxes: Mapping[tuple[int, int], tuple[FaceBox, ...]],
    names: Mapping[FaceBox, str],
    sizes: Mapping[str, tuple[int, int]],
    values: Mapping[tuple[str, Region], float],
) -> FaceColours:
    table = {frozenset({"mara", "ilya"}): 0.1}
    models = FaceModels(ReplayDetector(boxes), TableEmbedder(names, table), METHOD)
    return FaceColours(models, RULES, ByPicture(values), CHECK, sized(sizes))


class TestFaceColours:
    def test_the_face_is_held_against_the_most_colourful_face_picture_of_the_person(
        self, pictures: dict[str, Path]
    ) -> None:
        sizes = dict.fromkeys(pictures, SQUARE)
        values = {("sheet.png", INNER): 10.0, ("plate.png", INNER): 40.0, ("edit.png", INNER): 12}
        check = colours({SQUARE: (BOX,)}, {BOX: "mara"}, sizes, values)
        faces = [FacePicture("R1", pictures["sheet.png"]), FacePicture("R2", pictures["plate.png"])]

        found, notes = check.kept(pictures["edit.png"], {"Mara": faces})

        assert notes == []
        [mara] = found
        assert (mara.person, mara.label, mara.kept.edit, mara.kept.source) == ("Mara", "R2", 12, 40)
        assert mara.kept.lost

    def test_each_person_is_found_by_their_face_whatever_else_the_picture_holds(
        self, pictures: dict[str, Path]
    ) -> None:
        # Mara stands left in the edit and Ilya right; each face picture shows one of them.
        ilya_alone = FaceBox(8.0, 8.0, 48.0, 48.0, tuple((x, y + 1.0) for x, y in POINTS), 0.9)
        right = FaceBox(72.0, 8.0, 48.0, 48.0, tuple((x + 64.0, y) for x, y in POINTS), 0.9)
        wide, short = (128, 64), (64, 63)
        sizes = {"edit.png": wide, "sheet.png": SQUARE, "ilya.png": short}
        boxes = {SQUARE: (BOX,), short: (ilya_alone,), wide: (BOX, right)}
        names = {BOX: "mara", ilya_alone: "ilya", right: "ilya"}
        values = {
            ("sheet.png", INNER): 30.0,
            ("ilya.png", Region(20 / 64, 25 / 63, 24 / 64, 22 / 63)): 30.0,
            ("edit.png", Region(20 / 128, 24 / 64, 24 / 128, 22 / 64)): 30.0,
            ("edit.png", Region(84 / 128, 24 / 64, 24 / 128, 22 / 64)): 3.0,
        }
        check = colours(boxes, names, sizes, values)
        people = {
            "Mara": [FacePicture("R1", pictures["sheet.png"])],
            "Ilya": [FacePicture("R2", pictures["ilya.png"])],
        }

        found, notes = check.kept(pictures["edit.png"], people)

        shares = {each.person: each.kept.share for each in found}
        assert (shares, notes) == ({"Mara": 1.0, "Ilya": 0.1}, [])

    def test_a_person_missing_from_the_picture_is_named(self, pictures: dict[str, Path]) -> None:
        sizes = {"edit.png": (32, 32), "sheet.png": SQUARE}
        check = colours(
            {SQUARE: (BOX,), (32, 32): ()}, {BOX: "mara"}, sizes, {("sheet.png", INNER): 30.0}
        )

        found, notes = check.kept(
            pictures["edit.png"], {"Mara": [FacePicture("R1", pictures["sheet.png"])]}
        )

        assert (found, notes) == ([], ["the face of Mara is not found in the picture"])

    def test_a_face_picture_without_a_face_to_read_is_named(
        self, pictures: dict[str, Path]
    ) -> None:
        sizes = {"edit.png": SQUARE, "sheet.png": (32, 32)}
        check = colours({SQUARE: (BOX,), (32, 32): ()}, {BOX: "mara"}, sizes, {})

        found, notes = check.kept(
            pictures["edit.png"], {"Mara": [FacePicture("R1", pictures["sheet.png"])]}
        )

        assert (found, notes) == ([], ["R1 shows no face of Mara large enough to read"])

    def test_a_face_picture_with_too_little_colour_is_named(
        self, pictures: dict[str, Path]
    ) -> None:
        sizes = dict.fromkeys(pictures, SQUARE)
        values = {("sheet.png", INNER): 0.5, ("edit.png", INNER): 0.4}
        check = colours({SQUARE: (BOX,)}, {BOX: "mara"}, sizes, values)

        found, notes = check.kept(
            pictures["edit.png"], {"Mara": [FacePicture("R1", pictures["sheet.png"])]}
        )

        assert (found, notes) == ([], ["the face of Mara in R1 has too little colour"])
