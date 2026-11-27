"""`falkit judge backfill`: a sheet and a record line for each chosen file not judged now, and
for each joint due without a pair record."""

from __future__ import annotations

import json
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_judge_docs import a_clip_request, answered, person, place, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_pair_docs import IN, OUT, Drawing, answer_joint, passed_cut, status_json
from fal_plan_docs import Json
from fal_prefilter_docs import found_at, says_pass
from falkit import judge_backfill
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.fetch_process import SubprocessRunner
from falkit.judge_backfill import NEXT
from falkit.judge_motion_file import motion_path, read_motion
from falkit.judge_prefilter import BLACK, DUPLICATE, check_path
from falkit.judge_supersede import FLAG, superseded_path
from falkit.ledger_cli_write import Refusal

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
# Another prompt, so the ledger ties each call to its own request.
HALL = still("hall", shows=SHOWS, input={"prompt": "Mara in the hall", "resolution": "2K"})
OTHER_QUESTIONS = "backfill: its record answered other questions than the sheet asks today"


@pytest.fixture
def picture(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(still("scene", shows=SHOWS))
    rig.lay(Laid("scene"))
    return rig


def judge_picture(rig: JudgeRig, step: str = "scene") -> None:
    answer = rig.write_answer(answered(sheet_in(rig.plan_now(), step)), f"{step}.answer.json")
    assert rig.record(step, answer).status == EXIT_OK


def backfill(rig: JudgeRig, folder: Path, *extra: str) -> Json:
    done = rig.run("backfill", str(rig.plan_path), "--into", str(folder), "--json", *extra)
    assert done.status == EXIT_OK, done.err
    return json.loads(done.out)  # type: ignore[no-any-return]


def only_file(document: Json) -> dict[str, object]:
    files = document["files"]
    assert isinstance(files, list)
    [found] = files
    assert isinstance(found, dict)
    return found


def file_the_answer(rig: JudgeRig, found: dict[str, object], answer: Json) -> None:
    """Saves the judge's reply where backfill said and runs the record line it printed."""
    record, path = found["record"], found["answer"]
    assert isinstance(record, list)
    assert isinstance(path, str)
    Path(path).write_text(json.dumps(answer), encoding="utf-8")
    assert record[:3] == ["falkit", "judge", "record"]
    done = rig.run(*record[2:])
    assert done.status == EXIT_OK, done.err


def states(rig: JudgeRig) -> list[str]:
    done = rig.run("status", str(rig.plan_path), "--json")
    return [each["state"] for each in json.loads(done.out)["files"]]


def restate(rig: JudgeRig, step: str, what: Json) -> None:
    document = rig.plan_now()
    requests = document["requests"]
    assert isinstance(requests, list)
    for each in requests:
        if each["id"] == step:
            each["shows"] = what
    rig.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


class TestAPictureWithoutARecord:
    def test_its_sheet_is_the_one_judge_sheet_prints(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        found = only_file(backfill(picture, tmp_path / "sheets"))

        assert found["state"] == "missing"
        assert found["sheet"] == str(tmp_path / "sheets" / "scene-t1.txt")
        sheet = Path(str(found["sheet"])).read_text(encoding="utf-8")
        assert sheet == picture.sheet("scene").out

    def test_its_record_line_names_the_try_and_the_answer_file(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        found = only_file(backfill(picture, tmp_path / "sheets"))

        assert found["answer"] == str(tmp_path / "sheets" / "scene-t1.answer.json")
        assert found["record"] == [
            "falkit",
            "judge",
            "record",
            str(picture.plan_path),
            "--step",
            "scene",
            "--attempt",
            "1",
            "--answer",
            found["answer"],
        ]

    def test_the_answer_filed_by_that_line_makes_the_record_current(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        found = only_file(backfill(picture, tmp_path / "sheets"))

        file_the_answer(picture, found, answered(sheet_in(picture.plan_now(), "scene")))

        assert states(picture) == ["current"]

    def test_the_text_gives_the_sheet_the_record_line_and_what_to_do_next(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        folder = tmp_path / "sheets"

        done = picture.run("backfill", str(picture.plan_path), "--into", str(folder))

        assert done.status == EXIT_OK
        lines = done.out.splitlines()
        assert lines[0] == (
            f"backfill of {picture.plan_now()['plan_id']}: 1 sheet(s) in {folder}, "
            "0 chosen file(s) without one"
        )
        assert lines[1] == f"  scene t1  missing  sheet: {folder / 'scene-t1.txt'}"
        assert lines[2].startswith(f"    record: falkit judge record {picture.plan_path} ")
        assert lines[-1] == NEXT


class TestAStaleRecord:
    def test_it_is_replaced_through_supersede_with_the_reason_it_is_stale(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        judge_picture(picture)
        restate(picture, "scene", shows(people=[person()], place=place()))

        found = only_file(backfill(picture, tmp_path / "sheets"))

        record = found["record"]
        assert isinstance(record, list)
        assert record[-2:] == [FLAG, OTHER_QUESTIONS]

    def test_filing_the_new_answer_keeps_the_old_record_and_is_current(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        judge_picture(picture)
        restate(picture, "scene", shows(people=[person()], place=place()))
        found = only_file(backfill(picture, tmp_path / "sheets"))

        file_the_answer(picture, found, answered(sheet_in(picture.plan_now(), "scene")))

        assert states(picture) == ["current"]
        assert superseded_path(picture.files["scene#1"], 1).exists()


class TestWhatItLeavesAlone:
    def test_a_plan_whose_chosen_files_are_current_needs_no_folder(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        judge_picture(picture)
        folder = tmp_path / "sheets"

        done = picture.run("backfill", str(picture.plan_path), "--into", str(folder))

        assert done.status == EXIT_OK
        assert done.out == (
            f"backfill of {picture.plan_now()['plan_id']}: every chosen file has a current record\n"
        )
        assert not folder.exists()

    def test_a_try_the_cut_does_not_take_gets_no_sheet(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        picture.lay(Laid("scene"))
        judge_picture(picture)

        document = backfill(picture, tmp_path / "sheets")

        assert states(picture) == ["missing", "current"]
        assert document["files"] == []
        assert document["folder"] is None


class TestAChosenFileWithoutASheet:
    def test_it_is_named_the_others_still_get_theirs_and_the_run_is_refused(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS), HALL)
        rig.lay(Laid("scene"), Laid("hall"))
        rig.files["hall#1"].unlink()
        folder = tmp_path / "sheets"

        done = rig.run("backfill", str(rig.plan_path), "--into", str(folder))

        assert done.status == EXIT_REFUSED
        assert f"  scene t1  missing  sheet: {folder / 'scene-t1.txt'}" in done.out
        assert "  hall t1  missing  no sheet: " in done.out
        assert "falkit: 1 chosen file(s) got no sheet" in done.err
        assert (folder / "scene-t1.txt").exists()

    def test_a_folder_that_exists_is_refused_before_anything_is_written(
        self, picture: JudgeRig, tmp_path: Path
    ) -> None:
        done = picture.run("backfill", str(picture.plan_path), "--into", str(tmp_path))

        assert done.status == EXIT_REFUSED
        assert "already exists" in done.err
        assert not (tmp_path / "scene-t1.txt").exists()

    def test_without_a_folder_a_new_temporary_one_is_made(
        self, picture: JudgeRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

        done = picture.run("backfill", str(picture.plan_path), "--json")

        folder = Path(json.loads(done.out)["folder"])
        assert folder.parent == tmp_path
        assert (folder / "scene-t1.txt").exists()


def take_rig(make_judge: MakeJudge, content: bytes | None = None, *others: Json) -> JudgeRig:
    """A video request whose fetched take is a real 3-second clip, read by the real ffmpeg."""
    rig = make_judge(a_clip_request("shot", shows=SHOWS), *others)
    rig.sources = replace(rig.sources, runner=SubprocessRunner)
    taken = media().moving_clip.read_bytes() if content is None else content
    rig.lay(Laid("shot", kind="video", content=taken))
    return rig


@pytest.fixture(scope="module")
def black(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """A black take of the moving clip's size, rate and length."""
    path = tmp_path_factory.mktemp("black") / "black.mp4"
    source = ["-f", "lavfi", "-i", "color=black:s=96x54:d=3:r=24"]
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", *source, str(path)], check=True, timeout=60
    )
    return path.read_bytes()


def fails_of(found: dict[str, object]) -> list[str]:
    lines = found["prefiltered"]
    assert isinstance(lines, list)
    return [str(line).split(":")[0] for line in lines]


@requires_ffmpeg
class TestATake:
    def test_it_is_scanned_and_its_pictures_go_into_its_own_folder(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge)
        folder = tmp_path / "sheets"

        found = only_file(backfill(rig, folder))

        sheet = Path(str(found["sheet"])).read_text(encoding="utf-8")
        assert "judge sheet: shot (video take)" in sheet
        assert str(folder / "shot-t1") in sheet
        assert sorted(path.suffix for path in (folder / "shot-t1").iterdir())[0] == ".png"
        assert motion_path(rig.files["shot#1"]).exists()

    def test_the_answer_to_its_sheet_makes_the_record_current(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge)
        found = only_file(backfill(rig, tmp_path / "sheets"))
        take = rig.files["shot#1"]
        scan = read_motion(take, digest_of(take.read_bytes()))

        file_the_answer(rig, found, answered(rig.take_sheet("shot", scan)))

        assert states(rig) == ["current"]


@requires_ffmpeg
class TestATakeThePrefilterFails:
    def test_it_gets_no_sheet_and_waits_for_the_user(
        self, make_judge: MakeJudge, black: bytes, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge, black)

        found = only_file(backfill(rig, tmp_path / "sheets"))

        assert (found["state"], found["sheet"], found["record"]) == ("prefiltered", None, None)
        assert fails_of(found) == [BLACK]
        assert check_path(rig.files["shot#1"]).exists()
        assert states(rig) == ["prefiltered"]

    def test_a_later_run_lists_it_again_with_its_fails(
        self, make_judge: MakeJudge, black: bytes, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge, black)
        backfill(rig, tmp_path / "first")

        found = only_file(backfill(rig, tmp_path / "second"))

        assert (found["state"], found["sheet"], fails_of(found)) == ("prefiltered", None, [BLACK])

    def test_two_takes_of_the_same_bytes_each_repeat_the_other(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        moving = media().moving_clip.read_bytes()
        rig = take_rig(make_judge, moving, a_clip_request("next"))
        rig.lay(Laid("next", kind="video", content=moving))

        files = backfill(rig, tmp_path / "sheets")["files"]

        assert isinstance(files, list)
        assert [(each["step_id"], fails_of(each)) for each in files] == [
            ("shot", [DUPLICATE]),
            ("next", [DUPLICATE]),
        ]

    def test_the_text_says_no_judge_is_asked_and_who_clears_it(
        self, make_judge: MakeJudge, black: bytes, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge, black)

        done = rig.run("backfill", str(rig.plan_path), "--into", str(tmp_path / "sheets"))

        assert done.status == EXIT_OK, done.err
        lines = done.out.splitlines()
        assert lines[0].endswith(
            "0 sheet(s) in "
            + str(tmp_path / "sheets")
            + ", 0 chosen file(s) without one, 1 take(s) the prefilter failed"
        )
        assert lines[1] == "  shot t1  prefiltered: no judge is asked"
        assert lines[2].startswith(f"    {BLACK}: the brightest")
        assert "only the user's pass clears" in done.out
        assert NEXT not in done.out

    def test_once_the_user_cleared_it_its_sheet_is_written(
        self, make_judge: MakeJudge, black: bytes, tmp_path: Path
    ) -> None:
        rig = take_rig(make_judge, black)
        backfill(rig, tmp_path / "first")
        found_at(check_path(rig.files["shot#1"]))
        says_pass(rig)

        found = only_file(backfill(rig, tmp_path / "second"))

        assert (found["state"], found["prefiltered"]) == ("missing", None)
        assert "sheet code: " in Path(str(found["sheet"])).read_text(encoding="utf-8")


@pytest.fixture
def cut(make_judge: MakeJudge) -> JudgeRig:
    rig = passed_cut(make_judge)
    rig.sources = replace(rig.sources, runner=lambda: Drawing(rig.probe))
    return rig


def only_joint(document: Json) -> dict[str, object]:
    joints = document["joints"]
    assert isinstance(joints, list)
    [found] = joints
    assert isinstance(found, dict)
    return found


class TestAJointDue:
    def test_it_gets_its_pair_sheet_with_its_frames_and_the_line_that_files_it(
        self, cut: JudgeRig, tmp_path: Path
    ) -> None:
        folder = tmp_path / "sheets"

        document = backfill(cut, folder)

        assert document["files"] == []
        found = only_joint(document)
        answer = str(folder / "pair-j1.answer.json")
        assert (found["joint"], found["state"], found["answer"]) == ("j1", "missing", answer)
        assert found["record"] == [
            *("falkit", "judge", "pair", str(cut.plan_path)),
            *("--join", "j1", "--answer", answer),
        ]
        sheet = (folder / "pair-j1.txt").read_text(encoding="utf-8")
        assert sheet.startswith("pair sheet: joint j1 (cut), plan demo")
        assert len(list((folder / "pair-j1").iterdir())) == 4

    def test_the_answer_filed_by_that_line_makes_the_joint_current(
        self, cut: JudgeRig, tmp_path: Path
    ) -> None:
        found = only_joint(backfill(cut, tmp_path / "sheets"))
        record, path = found["record"], found["answer"]
        assert isinstance(record, list)
        assert isinstance(path, str)
        answers = {f"P{n}": {"result": "pass", "evidence": "A: one; B: one"} for n in range(1, 8)}
        Path(path).write_text(json.dumps({"answers": answers, "summary": "It holds."}))

        done = cut.run(*record[2:])

        assert done.status == EXIT_OK, done.err
        pairs = status_json(cut)["pairs"]
        assert isinstance(pairs, list)
        assert [pair["state"] for pair in pairs] == ["current"]

    def test_the_text_names_the_joint_its_sheet_and_its_record_line(
        self, cut: JudgeRig, tmp_path: Path
    ) -> None:
        folder = tmp_path / "sheets"

        done = cut.run("backfill", str(cut.plan_path), "--into", str(folder))

        assert done.status == EXIT_OK, done.err
        lines = done.out.splitlines()
        assert lines[:2] == [
            f"backfill of demo: 1 sheet(s) in {folder}, 0 chosen file(s) or joint(s) without one",
            f"  joint j1 (cut)  missing  sheet: {folder / 'pair-j1.txt'}",
        ]
        assert lines[2].startswith("    record: falkit judge pair ")
        assert lines[-1] == NEXT

    def test_a_joint_whose_sheet_is_refused_is_named_and_the_run_is_refused(
        self, cut: JudgeRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refused(*_: object) -> int:
            raise Refusal("next-t1.mp4 is gone")

        monkeypatch.setattr(judge_backfill, "run_pair_sheet", refused)

        done = cut.run("backfill", str(cut.plan_path), "--into", str(tmp_path / "sheets"))

        assert done.status == EXIT_REFUSED
        assert "  joint j1 (cut)  missing  no sheet: next-t1.mp4 is gone" in done.out
        assert "falkit: 1 chosen file(s) or joint(s) got no sheet" in done.err

    def test_a_joint_with_its_pair_record_gets_no_sheet(
        self, cut: JudgeRig, tmp_path: Path
    ) -> None:
        assert answer_joint(cut).status == EXIT_OK
        folder = tmp_path / "sheets"

        done = cut.run("backfill", str(cut.plan_path), "--into", str(folder))

        assert done.out == (
            "backfill of demo: every chosen file has a current record, and no joint lacks its "
            "pair record\n"
        )
        assert not folder.exists()


@pytest.fixture(scope="module")
def other_clip(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """A moving clip that is no copy of the shared one, so the prefilter finds no duplicate."""
    path = tmp_path_factory.mktemp("other") / "other.mp4"
    source = ["-f", "lavfi", "-i", "testsrc2=s=96x54:d=3:r=24"]
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", *source, str(path)], check=True, timeout=60
    )
    return path.read_bytes()


@requires_ffmpeg
class TestAJointWaitingOnAListedTake:
    @pytest.fixture
    def unjudged_cut(self, make_judge: MakeJudge, other_clip: bytes) -> JudgeRig:
        """Both takes of the cut are real clips with no judge record yet."""
        rig = make_judge(
            a_clip_request("shot", shows=SHOWS, joins=[OUT]),
            a_clip_request("next", shows=SHOWS, joins=[IN], input={"prompt": "a pier"}),
        )
        rig.sources = replace(rig.sources, runner=SubprocessRunner)
        clip = media().moving_clip.read_bytes()
        rig.lay(
            Laid("shot", kind="video", content=clip), Laid("next", kind="video", content=other_clip)
        )
        return rig

    def test_the_text_names_the_joint_after_the_files_that_hold_it_up(
        self, unjudged_cut: JudgeRig, tmp_path: Path
    ) -> None:
        plan = str(unjudged_cut.plan_path)

        done = unjudged_cut.run("backfill", plan, "--into", str(tmp_path / "s"))

        assert done.status == EXIT_OK, done.err
        assert "  shot t1  missing  sheet: " in done.out
        assert "then 1 joint(s) wait on the records above" in done.out
        assert "  j1 (cut)  waiting: shot t1 has not passed its own judge" in done.out

    def test_the_json_lists_it_apart_from_the_joints_with_sheets(
        self, unjudged_cut: JudgeRig, tmp_path: Path
    ) -> None:
        document = backfill(unjudged_cut, tmp_path / "s")

        assert document["joints"] == []
        waiting = document["waiting_joints"]
        assert isinstance(waiting, list)
        assert [(each["joint"], each["state"]) for each in waiting] == [("j1", "waiting")]

    def test_a_plan_with_nothing_waiting_lists_none(self, cut: JudgeRig, tmp_path: Path) -> None:
        assert backfill(cut, tmp_path / "s")["waiting_joints"] == []
