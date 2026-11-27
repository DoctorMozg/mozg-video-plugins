"""`falkit judge sheet`: what it prints, which file it finds, how it refuses, and the takes the
prefilter keeps from the judge."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_judge_docs import a_clip_request, person, refs, shows, still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_media_check_docs import A_PICTURE, ProbeByName
from fal_plan_docs import Json, voice
from fal_prefilter_docs import found_at, says_pass
from fal_recast_docs import a_clip_of
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP, EXIT_USAGE
from falkit.config import SCAN_MAX_SECONDS
from falkit.fetch_process import ProcessResult, SubprocessRunner, ToolMissingError
from falkit.judge_motion_file import motion_path
from falkit.judge_prefilter import BLACK, DUPLICATE, check_path
from falkit.metrics_file import read_metrics
from falkit.qc_record import file_qc

MakeJudge = Callable[..., JudgeRig]


def scene(**changes: object) -> dict[str, object]:
    return still("scene", shows=shows(people=[person()]), **changes)


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    laid = make_judge(scene())
    laid.lay(Laid("scene"))
    return laid


class TestWhatItPrints:
    def test_the_text_names_the_file_the_prompt_and_every_question(self, rig: JudgeRig) -> None:
        done = rig.sheet("scene")

        assert done.status == EXIT_OK
        assert done.err == ""
        assert "judge sheet: scene (picture), plan demo" in done.out
        assert f"file: {rig.files['scene#1']} (try 1 of the ledger)" in done.out
        assert "prompt: Mara on the pier at dawn" in done.out
        assert "open the picture with Read" in done.out
        assert "Q1  [critical]  anatomy" in done.out
        assert "extra_person" in done.out

    def test_it_shows_the_answer_format_and_its_rules(self, rig: JudgeRig) -> None:
        out = rig.sheet("scene").out

        assert '"observed_ratio"' in out
        assert "one entry for every question id, and no other id" in out

    def test_the_json_form_names_the_file_its_hash_and_the_questions(self, rig: JudgeRig) -> None:
        document = rig.sheet_json("scene")

        assert document["request"] == "scene"
        assert document["kind"] == "picture"
        assert document["attempt"] == 1
        assert document["file"] == str(rig.files["scene#1"])
        assert document["pictures"] is None
        assert document["scan"] is None
        assert [q["id"] for q in document["questions"]][:2] == ["Q1", "Q2"]  # type: ignore[attr-defined]
        assert len(document["sha256"]) == 64  # type: ignore[arg-type]

    def test_the_code_of_the_sheet_is_the_same_in_both_forms(self, rig: JudgeRig) -> None:
        document = rig.sheet_json("scene")

        assert f"sheet code: {document['sheet']}" in rig.sheet("scene").out

    def test_a_face_that_cannot_be_compared_is_remarked_on_in_the_notes(
        self, rig: JudgeRig
    ) -> None:
        assert "no face question for Mara: no reference among the inputs" in rig.sheet("scene").out


class TestWhichFile:
    def test_the_best_fetched_take_of_the_request_is_judged(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"), Laid("scene", state="completed"))

        done = rig.sheet("scene")

        assert f"file: {rig.files['scene#1']} (try 1 of the ledger)" in done.out

    def test_a_named_try_is_judged_instead(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"), Laid("scene"))

        done = rig.sheet("scene", "--attempt", "1")

        assert f"file: {rig.files['scene#1']} (try 1 of the ledger)" in done.out

    def test_a_try_that_does_not_exist_is_refused_with_the_ones_that_do(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"))

        done = rig.sheet("scene", "--attempt", "7")

        assert done.status == EXIT_REFUSED
        assert "scene has no try 7; the fetched tries are 1" in done.err

    def test_a_file_outside_the_ledger_can_be_judged_against_the_questions(
        self, rig: JudgeRig
    ) -> None:
        other = rig.add_file("retouched.png", b"retouched")

        done = rig.sheet("scene", "--file", str(other))

        assert done.status == EXIT_OK
        assert f"file: {other} (not from the ledger)" in done.out

    def test_a_file_outside_the_ledger_needs_no_call_at_the_request(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene())
        other = rig.add_file("manual.png", b"by hand")

        done = rig.sheet("scene", "--file", str(other))

        assert done.status == EXIT_OK

    def test_a_file_that_is_already_in_the_ledger_is_known_by_its_hash(self, rig: JudgeRig) -> None:
        done = rig.sheet("scene", "--file", str(rig.files["scene#1"]))

        assert "(try 1 of the ledger)" in done.out

    def test_an_attempt_and_a_file_together_are_a_usage_error(self, rig: JudgeRig) -> None:
        done = rig.sheet("scene", "--attempt", "1", "--file", str(rig.files["scene#1"]))

        assert done.status == EXIT_USAGE

    def test_a_request_with_no_call_has_nothing_to_judge(self, make_judge: MakeJudge) -> None:
        done = make_judge(scene()).sheet("scene")

        assert done.status == EXIT_REFUSED
        assert "scene has no call in the ledger: there is nothing to judge yet" in done.err

    def test_a_call_that_is_not_fetched_yet_says_how_to_fetch_it(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene", state="completed"))

        done = rig.sheet("scene")

        assert done.status == EXIT_REFUSED
        assert "falkit fetch scene-c1 --out DIR" in done.err

    def test_a_picture_that_changed_since_it_was_fetched_is_refused(self, rig: JudgeRig) -> None:
        rig.files["scene#1"].write_bytes(b"painted over")

        done = rig.sheet("scene")

        assert done.status == EXIT_REFUSED
        assert "is no longer the file the ledger recorded" in done.err

    def test_a_video_cannot_be_judged_as_the_picture_a_request_makes(self, rig: JudgeRig) -> None:
        clip = rig.add_file("clip.mp4", b"video", probe=a_clip_of(3.0))

        done = rig.sheet("scene", "--file", str(clip))

        assert done.status == EXIT_REFUSED
        assert "is a video, and scene makes image" in done.err

    def test_a_file_that_does_not_exist_is_refused(self, rig: JudgeRig, tmp_path: Path) -> None:
        done = rig.sheet("scene", "--file", str(tmp_path / "gone.png"))

        assert done.status == EXIT_REFUSED
        assert "does not exist" in done.err


class TestTheReferences:
    def make(self, make_judge: MakeJudge) -> JudgeRig:
        rig = make_judge(
            still("tom-sheet", shows=shows(people=[person("Tom")])),
            still(
                "take",
                input={"prompt": "Tom walks on the pier", **refs("tom-sheet")},
                depends_on=["tom-sheet"],
                shows=shows(people=[person("Tom")]),
            ),
        )
        rig.lay(Laid("tom-sheet"), Laid("take"))
        return rig

    def test_the_picture_a_request_was_made_from_is_listed_with_its_file(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.make(make_judge)

        out = rig.sheet("take").out

        assert f"R1  @ref:tom-sheet  (request tom-sheet)  {rig.files['tom-sheet#1']}" in out

    def test_that_picture_is_the_face_to_compare_with(self, make_judge: MakeJudge) -> None:
        rig = self.make(make_judge)

        out = rig.sheet("take").out

        assert "face_unlike:Tom" in out
        assert "as in reference picture R1?" in out

    def test_a_reference_that_was_never_fetched_is_listed_as_not_found(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            still("tom-sheet"),
            still(
                "take",
                input={"prompt": "Tom walks", **refs("tom-sheet")},
                depends_on=["tom-sheet"],
            ),
        )
        rig.lay(Laid("tom-sheet", state="completed"), Laid("take"))

        done = rig.sheet("take")

        assert done.status == EXIT_OK
        assert "NOT FOUND: tom-sheet has no fetched file" in done.out
        assert "R1 @ref:tom-sheet: tom-sheet has no fetched file" in done.out

    def test_a_local_reference_is_listed_by_its_path(
        self, make_judge: MakeJudge, make_file: Callable[[str, bytes], Path]
    ) -> None:
        photo = make_file("refs/mara.png", b"mara")
        rig = make_judge(
            still("scene", input={"prompt": "Mara", "image_urls": [f"@file:{photo}"]}),
        )
        rig.answers[photo.name] = A_PICTURE
        rig.upload(photo, "https://v3.fal.media/files/mara.png")
        rig.lay(Laid("scene"))

        out = rig.sheet("scene").out

        assert f"R1  @file:{photo}  (local file)  {photo}" in out

    def test_a_listed_local_file_is_the_picture_the_face_question_names(
        self, make_judge: MakeJudge, make_file: Callable[[str, bytes], Path]
    ) -> None:
        photo = make_file("refs/mara.png", b"mara")
        listed = person("Mara", references=[f"@file:{photo}"])
        rig = make_judge(
            still(
                "scene",
                input={"prompt": "Mara", "image_urls": [f"@file:{photo}"]},
                shows=shows(people=[listed]),
            ),
        )
        rig.answers[photo.name] = A_PICTURE
        rig.upload(photo, "https://v3.fal.media/files/mara.png")
        rig.lay(Laid("scene"))

        out = rig.sheet("scene").out

        assert f"R1  @file:{photo}  (local file)  {photo}" in out
        assert "as in reference picture R1?" in out

    def test_the_face_pictures_the_input_lacks_are_numbered_after_it_and_resolved_alone(
        self, make_judge: MakeJudge, make_file: Callable[[str, bytes], Path]
    ) -> None:
        plate = make_file("refs/tom.png", b"tom")
        face = person("Tom", references=[f"@file:{plate}", "@ref:tom-look", "@file:refs/lost.png"])
        rig = make_judge(
            still(
                "tom-look",
                input={"prompt": "Tom, full figure", "resolution": "2K"},
                shows=shows(people=[person("Tom")]),
            ),
            still(
                "frame",
                input={"prompt": "Tom on the pier", "resolution": "2K"},
                shows=shows(people=[person("Tom")]),
            ),
            still(
                "take",
                input={"prompt": "Tom walks", **refs("frame")},
                depends_on=["frame"],
                shows=shows(people=[face]),
            ),
        )
        rig.answers[plate.name] = A_PICTURE
        rig.lay(Laid("tom-look"), Laid("frame"), Laid("take"))

        done = rig.sheet("take")

        assert done.status == EXIT_OK
        assert f"R1  @ref:frame  (request frame)  {rig.files['frame#1']}" in done.out
        assert f"R2  @file:{plate}  (local file)  {plate}" in done.out
        assert f"R3  @ref:tom-look  (request tom-look)  {rig.files['tom-look#1']}" in done.out
        assert "R4  @file:refs/lost.png  (local file)  NOT FOUND:" in done.out
        assert "as in reference pictures R2, R3 and R4?" in done.out
        assert "NOT FOUND for this question: R4 (" in done.out
        document = rig.sheet_json("take")
        [face_question] = [q for q in document["questions"] if q["key"] == "face_unlike:Tom"]  # type: ignore[attr-defined]
        assert face_question["not_found"][0].startswith("R4 (")

    def test_a_request_with_no_reference_says_so(self, rig: JudgeRig) -> None:
        assert "references: none among the inputs" in rig.sheet("scene").out

    def test_the_json_form_lists_the_references_with_their_problems(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.make(make_judge)

        listed = rig.sheet_json("take")["references"]
        assert isinstance(listed, list)
        [reference] = listed

        assert reference["label"] == "R1"
        assert reference["request"] == "tom-sheet"
        assert reference["problem"] is None


class TestWhatItRefuses:
    def test_a_request_the_plan_does_not_have_is_refused_with_the_ones_it_has(
        self, rig: JudgeRig
    ) -> None:
        done = rig.sheet("nothing")

        assert done.status == EXIT_REFUSED
        assert "the plan has no request 'nothing'; its requests are scene" in done.err

    def test_a_request_that_makes_sound_is_not_judged(self, make_judge: MakeJudge) -> None:
        done = make_judge(voice(id="narration")).sheet("narration")

        assert done.status == EXIT_REFUSED
        assert "narration makes speech; the judge looks at pictures and videos" in done.err

    def test_a_plan_that_does_not_fit_the_contract_is_refused(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.plan_path.write_text('{"requests": []}', encoding="utf-8")

        done = rig.sheet("scene")

        assert done.status == EXIT_REFUSED
        assert "does not fit the contract" in done.err

    def test_a_plan_file_that_is_not_there_is_a_usage_error(self, rig: JudgeRig) -> None:
        rig.plan_path.unlink()

        done = rig.sheet("scene")

        assert done.status == EXIT_USAGE
        assert "plan" in done.err

    def test_a_blank_step_id_is_a_usage_error(self, rig: JudgeRig) -> None:
        done = rig.sheet(" ")

        assert done.status == EXIT_USAGE

    def test_a_picture_asked_for_frames_is_given_a_note_and_no_folder(
        self, rig: JudgeRig, tmp_path: Path
    ) -> None:
        folder = tmp_path / "frames"

        done = rig.sheet("scene", "--frames", str(folder))

        assert done.status == EXIT_OK
        assert "note: --frames is for takes; the picture is given as it is" in done.err
        assert not folder.exists()


class FfmpegMissing:
    """ffprobe answers as the rig's fake does; ffmpeg is not installed."""

    def __init__(self, probe: ProbeByName) -> None:
        self._probe = probe

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] == "ffmpeg":
            raise ToolMissingError("ffmpeg is not installed")
        return self._probe.run(args, timeout)


class ToolsInstalled:
    """Both tools report a version and ffprobe answers like the rig's fake; ffmpeg is not run."""

    def __init__(self, probe: ProbeByName) -> None:
        self._probe = probe

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if "-version" in args:
            return ProcessResult(0, "version", "")
        if args[0] == "ffmpeg":
            raise AssertionError("a take that is too long must be refused before ffmpeg runs")
        return self._probe.run(args, timeout)


def clip_request(**changes: object) -> dict[str, object]:
    return a_clip_request("shot", shows=shows(people=[person()]), **changes)


def take_rig(make_judge: MakeJudge, *others: Json, **changes: object) -> JudgeRig:
    """A video request whose fetched take is a real 3-second clip, read by the real ffmpeg."""
    rig = make_judge(clip_request(**changes), *others)
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    rig.lay(Laid("shot", kind="video", content=media().moving_clip.read_bytes()))
    return rig


OUT_OF_SHOT = {
    "id": "j1",
    "with": "next",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
}
INTO_NEXT = OUT_OF_SHOT | {"with": "shot", "shot": "s2", "with_shot": "s1", "side": "after"}


def cut_rig(make_judge: MakeJudge) -> JudgeRig:
    """The take of `shot`, whose window ends 1.5 s in at the cut j1 into the take of `next`."""
    after = a_clip_request("next", joins=[INTO_NEXT | {"at_s": 0}])
    return take_rig(make_judge, after, joins=[OUT_OF_SHOT])


def out_frames(document: Json) -> list[Json]:
    """The large frames of the printed sheet that show an out point; the clip has onsets too."""
    found = document["large_frames"]
    assert isinstance(found, list)
    return [each for each in found if each["kind"] == "out_point"]


def passing(document: Json) -> Json:
    """An answer that passes every question the printed sheet asks."""
    questions = document["questions"]
    assert isinstance(questions, list)
    answers = {
        question["id"]: {"result": "pass"}
        | ({"evidence": "as seen"} if question.get("evidence_required") else {})
        for question in questions
    }
    return {"sheet": document["sheet"], "answers": answers, "summary": "Nothing stands out."}


@requires_ffmpeg
class TestSheetOfATake:
    def test_the_pictures_are_listed_with_their_cells_and_the_last_frame_large(
        self, make_judge: MakeJudge
    ) -> None:
        out = take_rig(make_judge).sheet("shot").out

        assert "judge sheet: shot (video take), plan demo" in out
        assert "pictures of the take (open each with Read, in order;" in out
        assert "  Picture 1  contact sheet, 12 cells, frames 1 to 67 (0.00 s to 2.75 s)" in out
        assert "large last frame, cited as L: frame " in out
        assert "legend of the cells:" in out
        assert "  Picture 1, cell 1 (row 1, col 1): frame 1, 0.00 s" in out
        assert "open the picture with Read" not in out

    def test_the_window_of_the_take_is_measured_beside_its_scan(
        self, make_judge: MakeJudge
    ) -> None:
        rig = take_rig(make_judge, expect={"window": {"in_s": 0.0, "out_s": 1.0}})
        done = rig.sheet("shot")

        assert "window proposed by the measure: 0.00 to 1.00 s of the file" in done.out

        take = rig.files["shot#1"]
        kept = read_metrics(take, digest_of(take.read_bytes()))

        assert kept is not None
        assert kept["window"]["window"]["to_s"] - kept["window"]["window"]["from_s"] == (  # type: ignore[index]
            pytest.approx(1.0, abs=0.01)
        )

    def test_the_scan_of_the_take_is_told(self, make_judge: MakeJudge) -> None:
        out = take_rig(make_judge).sheet("shot").out

        assert "scan of the take: 72 frames, 24.000 fps" in out

    def test_the_take_is_asked_the_questions_of_a_take(self, make_judge: MakeJudge) -> None:
        out = take_rig(make_judge).sheet("shot").out

        assert "morphing" in out
        assert "scene_flash" in out
        assert "person_pops" in out

    def test_it_says_that_motion_physics_and_lip_sync_are_not_judged(
        self, make_judge: MakeJudge
    ) -> None:
        out = take_rig(make_judge).sheet("shot").out

        assert "motion physics (weight, speed) and lip-sync are not judged" in out
        assert "a touch before its effect is asked only where the plan or the prompt" in out

    def test_the_pictures_go_into_the_folder_asked_for(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        folder = tmp_path / "pictures-of-shot"

        done = take_rig(make_judge).sheet("shot", "--frames", str(folder))

        assert done.status == EXIT_OK
        assert [path.name for path in folder.glob("picture-*.png")] == [
            "picture-01-sheet-t0.00s.png"
        ]
        assert (folder / "last-frame-large.png").is_file()
        assert str(folder / "picture-01-sheet-t0.00s.png") in done.out

    def test_a_folder_that_exists_is_not_filled_with_new_pictures(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        done = take_rig(make_judge).sheet("shot", "--frames", str(tmp_path))

        assert done.status == EXIT_REFUSED
        assert "already exists; the pictures go into a new folder" in done.err

    def test_without_a_folder_the_pictures_are_in_a_new_temporary_one(
        self, make_judge: MakeJudge
    ) -> None:
        document = take_rig(make_judge).sheet_json("shot")

        pictures = document["pictures"]
        assert isinstance(pictures, list)
        assert [picture["number"] for picture in pictures] == [1]
        assert all(Path(picture["path"]).is_file() for picture in pictures)
        assert Path(str(document["last_frame_large"])).is_file()
        assert document["kind"] == "video"
        assert "motion physics" in str(document["notes"])

    def test_the_scan_is_kept_beside_the_take_for_the_record(self, make_judge: MakeJudge) -> None:
        rig = take_rig(make_judge)

        rig.sheet("shot")

        kept = rig.files["shot#1"].with_name(rig.files["shot#1"].name + ".motion.json")
        assert kept.is_file()
        assert json.loads(kept.read_text(encoding="utf-8"))["scan"]["frames"] == 72

    def test_a_second_sheet_of_the_same_take_is_not_refused(self, make_judge: MakeJudge) -> None:
        rig = take_rig(make_judge)

        first = rig.sheet("shot")
        second = rig.sheet("shot")

        assert first.status == second.status == EXIT_OK

    def test_the_json_form_holds_the_scan_the_pictures_and_the_legend_cells(
        self, make_judge: MakeJudge
    ) -> None:
        document = take_rig(make_judge).sheet_json("shot")

        assert document["scan"]["frames"] == 72  # type: ignore[index]
        assert document["last_frame"]["ref"] == "L"  # type: ignore[index]
        assert document["pictures"][0]["cells"][0] == {  # type: ignore[index]
            "cell": 1,
            "row": 1,
            "col": 1,
            "frame": 1,
            "seconds": 0.0,
        }
        assert document["found_by_scan"] == []


@requires_ffmpeg
class TestATakeThatEndsAtAJoint:
    def test_the_frame_of_its_out_point_is_drawn_large_and_cited_as_e1(
        self, make_judge: MakeJudge
    ) -> None:
        document = cut_rig(make_judge).sheet_json("shot")

        assert document["out_points"] == [{"join": "j1", "at_s": 1.5, "ref": "E1", "frame": 37}]
        [large] = out_frames(document)
        assert (large["ref"], large["frame"]) == ("E1", 37)
        assert Path(str(large["path"])).is_file()

    def test_the_text_says_which_window_ends_there(self, make_judge: MakeJudge) -> None:
        out = cut_rig(make_judge).sheet("shot").out

        assert "large frame, cited as E1: the out point of the window at joint j1, frame 37" in out

    def test_the_side_that_starts_at_the_joint_draws_no_out_point(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            clip_request(joins=[INTO_NEXT | {"with": "next", "at_s": 0.5}]),
            a_clip_request("next", joins=[OUT_OF_SHOT | {"with": "shot"}]),
        )
        rig.sources = replace(rig.sources, runner=SubprocessRunner)
        rig.lay(Laid("shot", kind="video", content=media().moving_clip.read_bytes()))

        document = rig.sheet_json("shot")

        assert (document["out_points"], out_frames(document)) == ([], [])

    def test_an_answer_to_that_sheet_is_recorded_against_the_same_pictures(
        self, make_judge: MakeJudge
    ) -> None:
        rig = cut_rig(make_judge)
        answer = rig.write_answer(passing(rig.sheet_json("shot")))

        done = rig.record("shot", answer)

        assert done.status == EXIT_OK, done.err


def drained_clip(folder: Path, *, drains: bool) -> bytes:
    """Two seconds of a test card that, when `drains`, turns grey from the first second on."""
    target = folder / "clip.mp4"
    saturation = "if(gte(t,1),0,1)" if drains else "1"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i"]
    command += ["testsrc2=s=160x90:r=10:d=2", "-vf", f"hue=s='{saturation}'"]
    command += ["-pix_fmt", "yuv420p", "-y", str(target)]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)
    return target.read_bytes()


@requires_ffmpeg
class TestTheColourOfATake:
    def lines(self, make_judge: MakeJudge, tmp_path: Path, *, drains: bool) -> list[str]:
        rig = make_judge(clip_request())
        rig.sources = replace(rig.sources, runner=SubprocessRunner)
        rig.lay(Laid("shot", kind="video", content=drained_clip(tmp_path, drains=drains)))
        notes = rig.sheet_json("shot")["notes"]
        assert isinstance(notes, list)
        return [each for each in notes if str(each).startswith("measured colour")]

    def test_a_take_that_goes_grey_carries_the_measured_line(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        [line] = self.lines(make_judge, tmp_path, drains=True)

        assert "the whole picture holds" in line
        assert "of the colour of the first frame" in line

    def test_a_take_that_keeps_its_colour_carries_none(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        assert self.lines(make_judge, tmp_path, drains=False) == []


class TestWithoutFfmpeg:
    def test_a_missing_ffmpeg_is_a_setup_problem_not_a_bad_file(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(clip_request())
        rig.lay(Laid("shot", kind="video"))
        rig.sources = replace(rig.sources, runner=lambda: FfmpegMissing(rig.probe))

        done = rig.sheet("shot")

        assert done.status == EXIT_SETUP
        assert "ffmpeg is not installed" in done.err


class TestATakeTooLongToScan:
    def test_it_is_refused_before_anything_is_decoded(self, make_judge: MakeJudge) -> None:
        rig = make_judge(clip_request())
        rig.lay(Laid("shot", kind="video", seconds=SCAN_MAX_SECONDS + 30))
        rig.sources = replace(rig.sources, runner=lambda: ToolsInstalled(rig.probe))

        done = rig.sheet("shot")

        assert done.status == EXIT_REFUSED
        assert "lasts 150 s; a take is scanned up to 120 s" in done.err
        assert done.out == ""


@pytest.fixture(scope="module")
def dark_takes(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    """A black take and a dim one, both of the moving clip's size, rate and length."""
    folder = tmp_path_factory.mktemp("dark")
    black, dim = folder / "black.mp4", folder / "dim.mp4"
    run = ["ffmpeg", "-nostdin", "-v", "error"]
    source = ["-f", "lavfi", "-i", "color=black:s=96x54:d=3:r=24"]
    subprocess.run([*run, *source, str(black)], check=True, timeout=60)
    moving = str(media().moving_clip)
    subprocess.run(
        [*run, "-i", moving, "-vf", "eq=brightness=-0.3", str(dim)], check=True, timeout=60
    )
    return {"black": black.read_bytes(), "dim": dim.read_bytes()}


class PrefilterBroken:
    """The real tools, except that every measure of the prefilter fails in ffmpeg."""

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if any("blurdetect" in arg for arg in args):
            return ProcessResult(1, "", "Conversion failed!\n")
        return SubprocessRunner().run(args, timeout)


def laid_take(make_judge: MakeJudge, content: bytes, *others: Json) -> JudgeRig:
    rig = make_judge(clip_request(), *others)
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    rig.lay(Laid("shot", kind="video", content=content))
    return rig


@requires_ffmpeg
class TestThePrefilter:
    def test_a_dim_take_is_judged_with_the_prefilter_s_values_among_the_notes(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        done = laid_take(make_judge, dark_takes["dim"]).sheet("shot")

        assert done.status == EXIT_OK
        assert "sheet code: " in done.out
        assert "  - prefilter: exposure 0." in done.out
        assert "(display only), hash " in done.out

    def test_a_black_take_is_not_judged_and_its_fail_holds_it(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        rig = laid_take(make_judge, dark_takes["black"])
        take = rig.files["shot#1"]

        done = rig.sheet("shot")

        assert done.status == EXIT_OK
        assert done.out.startswith(
            "judge sheet: shot: the prefilter fails shot-t1.mp4, so no judge is asked\n"
        )
        assert (
            f"{BLACK}: the brightest of its 6 sampled frames has a mean grey of 0.000" in done.out
        )
        assert "sheet code" not in done.out
        assert not motion_path(take).exists()
        found = file_qc(take, digest_of(dark_takes["black"]), ())
        assert [(r.code, r.source, r.severity) for r in found.records] == [
            (BLACK, "check", "blocker")
        ]
        assert found.held_by is not None

    def test_the_json_form_of_a_skip_names_the_fails_and_the_measures(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        document = laid_take(make_judge, dark_takes["black"]).sheet_json("shot")

        assert (document["judge"], document["request"], document["kind"]) == (
            "skipped",
            "shot",
            "video",
        )
        fails = document["fails"]
        assert isinstance(fails, list)
        assert [fail["code"] for fail in fails] == [BLACK]
        assert document["prefilter"]["exposure"] == 0.0  # type: ignore[index]

    def test_a_take_with_the_bytes_of_another_shot_s_take_is_not_judged(
        self, make_judge: MakeJudge
    ) -> None:
        moving = media().moving_clip.read_bytes()
        rig = laid_take(make_judge, moving, a_clip_request("next"))
        rig.lay(Laid("next", kind="video", content=moving))

        done = rig.sheet("shot")

        assert f"{DUPLICATE}: its sampled frames repeat 'next-t1.mp4', a take of next" in done.out
        assert "sheet code" not in done.out

    def test_a_black_take_whose_fail_the_user_cleared_is_judged(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        rig = laid_take(make_judge, dark_takes["black"])
        rig.sheet("shot")
        found_at(check_path(rig.files["shot#1"]))
        says_pass(rig)

        done = rig.sheet("shot")

        assert done.status == EXIT_OK
        assert "sheet code: " in done.out
        assert f"  - {BLACK}: the brightest of its 6 sampled frames" in done.out
        assert "  - the user's pass cleared the prefilter's fail, so the judge looks" in done.out

    def test_a_pass_of_the_agent_does_not_clear_it(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        rig = laid_take(make_judge, dark_takes["black"])
        rig.sheet("shot")
        found_at(check_path(rig.files["shot#1"]))
        says_pass(rig, by="agent")

        done = rig.sheet("shot")

        assert "so no judge is asked" in done.out
        assert "sheet code" not in done.out

    def test_a_prefilter_that_cannot_measure_lets_the_judge_look(
        self, make_judge: MakeJudge, dark_takes: dict[str, bytes]
    ) -> None:
        rig = laid_take(make_judge, dark_takes["black"])
        rig.sources = replace(rig.sources, runner=PrefilterBroken)

        done = rig.sheet("shot")

        assert done.status == EXIT_OK
        assert "sheet code: " in done.out
        assert "  - the prefilter did not run, so the judge looks: ffmpeg could not measure" in (
            done.out
        )
        assert not check_path(rig.files["shot#1"]).exists()

    def test_a_still_is_judged_without_the_prefilter(self, rig: JudgeRig) -> None:
        done = rig.sheet("scene")

        assert done.status == EXIT_OK
        assert "prefilter" not in done.out
        assert not check_path(rig.files["scene#1"]).exists()
