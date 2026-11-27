"""The boxes a judge draws around the people of a first frame, and the colour measured inside
them against each person's reference pictures."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_judge_docs import (
    a_clip_request,
    answered,
    everything_passes,
    person,
    refs,
    sheet_in,
    shows,
    still,
    toy_plan,
)
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import IMAGE_TO_VIDEO, Json
from falkit.command import EXIT_OK
from falkit.face_frames import ColourFrame
from falkit.face_identity import shipped_identity_rules
from falkit.fetch_process import SubprocessRunner
from falkit.judge_answer import check_answer
from falkit.judge_colour import shipped_colour_check
from falkit.judge_cover import SubjectBox
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.judge_figure_colour import FigureColours
from falkit.judge_figures import Figure, read_figures
from falkit.judge_sheet import Sheet
from falkit.judge_take_colour import TakeColour
from falkit.ledger_cli_write import Refusal

MakeJudge = Callable[..., JudgeRig]
MARA = person("Mara", references=["@ref:mara-plate"])
BOX: Json = {"x": 0.1, "y": 0.1, "w": 0.4, "h": 0.8}


def plate_request() -> Json:
    return still("mara-plate", shows=shows(people=[person("Mara")]))


def frame_request(**parts: object) -> Json:
    body: dict[str, object] = {"people": [MARA]} | parts
    return still(
        "scene",
        endpoint=EDIT_ENDPOINT,
        input={"prompt": "Mara on the pier", **refs("mara-plate")},
        depends_on=["mara-plate"],
        shows=shows(**body),
    )


def take_request() -> Json:
    return a_clip_request(
        "shot",
        endpoint=IMAGE_TO_VIDEO,
        input={"duration": "4", "prompt": "waves", "image_url": "@ref:scene"},
        depends_on=["scene"],
    )


def first_frame_sheet(**parts: object) -> Sheet:
    return sheet_in(toy_plan(plate_request(), frame_request(**parts), take_request()), "scene")


def boxed(sheet: Sheet, boxes: object) -> Json:
    return answered(sheet) | {"figure_boxes": boxes}


class TestTheSheetAsksForBoxes:
    def test_a_first_frame_with_a_person_who_has_a_plate_is_asked(self) -> None:
        sheet = first_frame_sheet()

        assert sheet.figures == ("Mara",)

    def test_a_still_no_take_starts_from_is_not(self) -> None:
        plan = toy_plan(plate_request(), frame_request())

        assert sheet_in(plan, "scene").figures == ()

    @pytest.mark.parametrize(
        "parts",
        [
            {"palette": "monochrome"},
            {"people": [person("Tom")]},
            {"people": [person("Mara", references=["@ref:mara-plate"], seen_in="the mirror")]},
        ],
        ids=["monochrome palette", "a person no plate shows", "seen in a mirror"],
    )
    def test_nobody_to_measure_asks_for_nothing(self, parts: dict[str, object]) -> None:
        assert first_frame_sheet(**parts).figures == ()

    def test_a_person_whose_face_is_hidden_is_still_asked(self) -> None:
        hidden = person("Mara", references=["@ref:mara-plate"], face="hidden")

        assert first_frame_sheet(people=[hidden]).figures == ("Mara",)

    def test_the_text_sheet_names_the_key_and_the_people(self, make_judge: MakeJudge) -> None:
        rig = make_judge(plate_request(), frame_request(), take_request())
        rig.lay(Laid("mara-plate"), Laid("scene"))

        out = rig.sheet("scene").out

        assert "figure boxes:" in out
        assert '"figure_boxes": {"Mara": {"x"' in out
        assert rig.sheet_json("scene")["figure_boxes"] == {
            "key": "figure_boxes",
            "people": ["Mara"],
        }

    def test_a_sheet_with_nobody_to_box_has_no_block(self, make_judge: MakeJudge) -> None:
        rig = make_judge(plate_request(), frame_request(), take_request())
        rig.lay(Laid("mara-plate"))

        assert "figure boxes:" not in rig.sheet("mara-plate").out


class TestReadingTheBoxes:
    def test_a_box_for_a_listed_person_is_read(self) -> None:
        sheet = first_frame_sheet()

        answer = check_answer(sheet, boxed(sheet, {"mara": BOX}), fixable=True)

        assert answer.figures == (Figure("Mara", SubjectBox(0.1, 0.1, 0.4, 0.8)),)

    def test_leaving_the_boxes_out_is_allowed(self) -> None:
        sheet = first_frame_sheet()

        assert check_answer(sheet, answered(sheet), fixable=True).figures == ()

    @pytest.mark.parametrize(
        ("boxes", "said"),
        [
            ({"Tom": BOX}, "no person of this sheet"),
            ({"Mara": BOX | {"w": 0.01}}, "too small to measure"),
            ({"Mara": BOX | {"x": 0.8}}, "runs past the edge"),
            ({"Mara": {"x": 0.1}}, "needs y"),
            ([BOX], "must be an object of boxes by person"),
        ],
        ids=["unknown person", "too small", "past the edge", "missing field", "not an object"],
    )
    def test_a_box_that_cannot_be_measured_is_refused_by_name(
        self, boxes: object, said: str
    ) -> None:
        sheet = first_frame_sheet()

        with pytest.raises(Refusal, match=said):
            check_answer(sheet, boxed(sheet, boxes), fixable=True)

    def test_boxes_on_a_sheet_with_nobody_to_box_are_refused(self) -> None:
        sheet = sheet_in(toy_plan(plate_request(), frame_request()), "scene")

        with pytest.raises(Refusal, match="leave it out"):
            check_answer(sheet, boxed(sheet, {"Mara": BOX}), fixable=True)

    def test_the_same_person_twice_is_refused(self) -> None:
        figures, problems = read_figures(("Mara",), {"Mara": BOX, "mara": BOX})

        assert figures == ()
        assert any("a second time" in each for each in problems)

    def test_the_document_given_is_not_changed(self) -> None:
        sheet = first_frame_sheet()
        document = boxed(sheet, {"Mara": BOX})
        before = deepcopy(document)

        check_answer(sheet, document, fixable=True)

        assert document == before


RED, GREY, VIVID_GREEN = (30, 30, 200), (110, 110, 110), (40, 170, 40)
SIDE = 20


def picture(
    figure: tuple[int, int, int], ground: tuple[int, int, int] = VIVID_GREEN
) -> ColourFrame:
    """A picture of the ground colour whose left-hand 40 percent, a figure, is of another."""
    pixels = bytearray()
    for _ in range(SIDE):
        pixels += bytes(figure) * 8 + bytes(ground) * 12
    return ColourFrame(0.0, SIDE, SIDE, bytes(pixels))


def solid(colour: tuple[int, int, int]) -> ColourFrame:
    return ColourFrame(0.0, SIDE, SIDE, bytes(colour) * (SIDE * SIDE))


def measure() -> FigureColours:
    check = shipped_colour_check()
    return FigureColours(TakeColour(None, shipped_identity_rules(), check), check)


LEFT = (Figure("Mara", SubjectBox(0.0, 0.0, 0.4, 1.0)),)


class TestTheColourInsideTheBox:
    def test_a_grey_figure_on_a_colourful_place_is_lost(self) -> None:
        # The whole picture is more colourful than the plate, and no face is in view.
        found = measure().report(picture(GREY), LEFT, {"Mara": [("R1", solid(RED))]})

        [lost] = found.lost
        assert (lost.person, lost.label) == ("Mara", "R1")
        assert lost.share < 0.2
        assert "measured inside the box drawn around Mara" in lost.evidence

    def test_a_figure_that_keeps_its_colour_is_quiet(self) -> None:
        found = measure().report(picture(RED), LEFT, {"Mara": [("R1", solid(RED))]})

        assert found.lost == ()
        assert found.notes == ()

    def test_the_most_colourful_picture_of_the_person_is_the_measure(self) -> None:
        plates = {"Mara": [("R1", solid(GREY)), ("R2", solid(RED))]}

        [lost] = measure().report(picture(GREY), LEFT, plates).lost

        assert lost.label == "R2"

    def test_a_plate_with_almost_no_colour_is_not_compared_and_says_so(self) -> None:
        found = measure().report(picture(GREY), LEFT, {"Mara": [("R1", solid(GREY))]})

        assert found.lost == ()
        [note] = found.notes
        assert "R1 has too little colour to compare with" in note
        assert "judge's own questions" in note

    def test_a_person_with_no_plate_that_opens_is_noted(self) -> None:
        found = measure().report(picture(GREY), LEFT, {})

        assert found.lost == ()
        assert "no reference picture of them opens" in found.notes[0]


def make_png(path: Path, graph: str) -> bytes:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", graph]
    command += ["-frames:v", "1", "-y", str(path)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
    return path.read_bytes()


@pytest.fixture(scope="module")
def pictures(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    folder = tmp_path_factory.mktemp("figures")
    place = "color=c=0x28aa28:s=160x160"
    stand = "drawbox=x=16:y=16:w=64:h=128:color={}:t=fill"
    return {
        "plate": make_png(folder / "plate.png", "color=c=0xc83030:s=160x160"),
        "dull plate": make_png(folder / "dull.png", "color=c=0x808080:s=160x160"),
        "grey legs": make_png(folder / "grey.png", f"{place},{stand.format('0x6e6e6e')}"),
        "coloured": make_png(folder / "coloured.png", f"{place},{stand.format('0xc83030')}"),
    }


def first_frame_rig(
    make_judge: MakeJudge, pictures: dict[str, bytes], plate: str, scene: str
) -> JudgeRig:
    rig = make_judge(plate_request(), frame_request(), take_request())
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    rig.lay(Laid("mara-plate", content=pictures[plate]), Laid("scene", content=pictures[scene]))
    return rig


def answer_file(rig: JudgeRig) -> Path:
    document = everything_passes(sheet_in(rig.plan_now(), "scene"))
    document["sheet"] = rig.sheet_json("scene")["sheet"]
    return rig.write_answer(
        document | {"figure_boxes": {"Mara": {"x": 0.1, "y": 0.1, "w": 0.4, "h": 0.8}}}
    )


@requires_ffmpeg
class TestAFirstFrameThatLostAFigure:
    def test_it_is_held_for_a_fix_though_every_question_passed(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "plate", "grey legs")

        done = rig.record("scene", answer_file(rig))

        assert done.status == EXIT_OK, done.err
        assert "judged scene-t1.png (request scene, picture): fix" in done.out
        assert "figure_colour:Mara" in done.out

    def test_the_record_keeps_the_box_and_the_finding_by_its_own_id(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "plate", "grey legs")
        rig.record("scene", answer_file(rig))

        record = rig.record_of(rig.files["scene#1"])

        assert record["figure_boxes"] == {"Mara": BOX}
        assert record["answers"]["M1"]["result"] == "fail"
        assert record["answers"]["M1"]["severity"] == "major"
        assert any(each["key"] == "figure_colour:Mara" for each in record["questions"])

    def test_the_fix_is_told_to_bring_back_the_colour_of_the_plate(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "plate", "grey legs")
        answer = answer_file(rig)
        rig.record("scene", answer)

        done = rig.fix("scene", answer)

        assert done.status == EXIT_OK, done.err
        assert "Bring back the colours of Mara's figure as in R1" in rig.plan_text()

    def test_a_figure_that_keeps_its_colour_passes(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "plate", "coloured")

        done = rig.record("scene", answer_file(rig))

        assert "judged scene-t1.png (request scene, picture): pass" in done.out

    def test_a_dull_plate_leaves_the_judges_questions_and_says_so(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "dull plate", "grey legs")

        done = rig.record("scene", answer_file(rig))

        assert "judged scene-t1.png (request scene, picture): pass" in done.out
        record = rig.record_of(rig.files["scene#1"])
        assert any("too little colour to compare with" in each for each in record["answer_notes"])

    def test_boxes_left_out_are_noted_not_passed_in_silence(
        self, make_judge: MakeJudge, pictures: dict[str, bytes]
    ) -> None:
        rig = first_frame_rig(make_judge, pictures, "plate", "grey legs")
        document = everything_passes(sheet_in(rig.plan_now(), "scene"))
        document["sheet"] = rig.sheet_json("scene")["sheet"]

        rig.record("scene", rig.write_answer(document))

        record = rig.record_of(rig.files["scene#1"])
        assert any("figure boxes were left out" in each for each in record["answer_notes"])
