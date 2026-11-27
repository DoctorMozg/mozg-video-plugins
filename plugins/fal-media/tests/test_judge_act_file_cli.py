"""`judge fix` and `judge redraw` with `--file`: a file the ledger need not know, and its record."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import answered, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_motion_docs import framed_clip, scan_of
from fal_recast_docs import a_clip_of
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.judge_motion_file import write_motion

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
CALM = scan_of(72)
CLOSE = "The camera is close: the face and shoulders fill the frame."
FRAMING = {"result": "fail", "evidence": "frame 1: a wide shot, the face is small", "fix": CLOSE}
OUTSIDE = b"retouched in another program"


def answer_for(rig: JudgeRig, step: str = "scene", /, **by_key: object) -> Path:
    """An answer to the sheet of a picture as the plan stands; a fixable fault unless told."""
    entries = by_key or {"extra_person": fixable()}
    return rig.write_answer(answered(sheet_in(rig.plan_now(), step), **entries))


def ids_of(rig: JudgeRig) -> list[object]:
    requests = rig.plan_now()["requests"]
    assert isinstance(requests, list)
    return [each["id"] for each in requests]


@pytest.fixture
def new_ledger(make_judge: MakeJudge) -> JudgeRig:
    """A plan whose request has no call in the ledger at all, as in a ledger made anew."""
    return make_judge(still("scene", shows=SHOWS))


def judged_outside(rig: JudgeRig, **by_key: object) -> tuple[Path, Path]:
    """A file the ledger does not know, recorded with --file; gives the file and the answer."""
    file = rig.add_file("retouched.png", OUTSIDE)
    answer = answer_for(rig, **by_key)
    assert rig.record("scene", answer, "--file", str(file)).status == EXIT_OK
    return file, answer


class TestFix:
    def test_a_picture_judged_by_its_file_is_fixed_in_a_ledger_that_has_no_call_for_it(
        self, new_ledger: JudgeRig
    ) -> None:
        file, answer = judged_outside(new_ledger)

        done = new_ledger.fix("scene", answer, "--file", str(file))

        assert done.status == EXIT_OK, done.err
        assert ids_of(new_ledger) == ["scene", "scene-fix1"]

    def test_without_the_file_the_same_fix_is_refused_for_want_of_a_call(
        self, new_ledger: JudgeRig
    ) -> None:
        _file, answer = judged_outside(new_ledger)
        before = new_ledger.plan_text()

        done = new_ledger.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "scene has no call in the ledger" in done.err
        assert new_ledger.plan_text() == before

    def test_a_file_nobody_recorded_may_be_fixed_since_nothing_was_filed_for_other_bytes(
        self, new_ledger: JudgeRig
    ) -> None:
        file = new_ledger.add_file("retouched.png", OUTSIDE)

        done = new_ledger.fix("scene", answer_for(new_ledger), "--file", str(file))

        assert done.status == EXIT_OK, done.err

    def test_a_named_try_is_the_file_acted_on(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=SHOWS))
        rig.lay(Laid("scene"), Laid("scene"))

        done = rig.fix("scene", answer_for(rig), "--attempt", "1")

        assert done.status == EXIT_OK, done.err

    def test_a_try_that_is_not_there_is_refused_and_the_plan_stays(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS))
        rig.lay(Laid("scene"))
        before = rig.plan_text()

        done = rig.fix("scene", answer_for(rig), "--attempt", "3")

        assert done.status == EXIT_REFUSED
        assert "scene has no try 3" in done.err
        assert rig.plan_text() == before

    def test_the_two_ways_to_name_a_file_cannot_be_mixed(self, new_ledger: JudgeRig) -> None:
        file, answer = judged_outside(new_ledger)

        done = new_ledger.fix("scene", answer, "--file", str(file), "--attempt", "1")

        assert done.status == EXIT_USAGE
        assert "not allowed with argument" in done.err


class TestTheRecordBesideTheFile:
    def test_a_file_changed_since_it_was_judged_is_refused_and_the_plan_stays(
        self, new_ledger: JudgeRig
    ) -> None:
        file, answer = judged_outside(new_ledger)
        file.write_bytes(b"painted over after the judge looked")
        before = new_ledger.plan_text()

        done = new_ledger.fix("scene", answer, "--file", str(file))

        assert done.status == EXIT_REFUSED
        assert "retouched.png.judge.json was filed for other bytes" in done.err
        assert f"sha256 begins {digest_of(OUTSIDE)[:12]}" in done.err
        assert new_ledger.plan_text() == before

    def test_the_same_holds_for_a_redraw(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("from", shows=SHOWS), framed_clip("from"))
        file = rig.add_file("retouched.png", OUTSIDE)
        answer = answer_for(rig, "from", framing=FRAMING)
        assert rig.record("from", answer, "--file", str(file)).status == EXIT_OK
        file.write_bytes(b"painted over after the judge looked")
        before = rig.plan_text()

        done = rig.redraw("from", answer, "--file", str(file))

        assert done.status == EXIT_REFUSED
        assert "was filed for other bytes" in done.err
        assert rig.plan_text() == before

    def test_a_record_that_cannot_be_read_is_refused_by_name(self, new_ledger: JudgeRig) -> None:
        file, answer = judged_outside(new_ledger)
        file.with_name("retouched.png.judge.json").write_text("{ not json", encoding="utf-8")

        done = new_ledger.fix("scene", answer, "--file", str(file))

        assert done.status == EXIT_REFUSED
        assert "retouched.png.judge.json cannot be read" in done.err

    def test_a_record_of_a_ledger_file_that_was_changed_is_refused_by_the_ledger_first(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS))
        rig.lay(Laid("scene"))
        answer = answer_for(rig)
        assert rig.record("scene", answer).status == EXIT_OK
        rig.files["scene#1"].write_bytes(b"painted over")

        done = rig.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "is no longer the file the ledger recorded" in done.err


class TestRedraw:
    def test_a_frame_judged_by_its_file_is_drawn_again_in_a_ledger_without_a_call(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("from", shows=SHOWS), framed_clip("from"))
        file = rig.add_file("retouched.png", OUTSIDE)
        answer = answer_for(rig, "from", framing=FRAMING)
        assert rig.record("from", answer, "--file", str(file)).status == EXIT_OK

        done = rig.redraw("from", answer, "--file", str(file))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "shot"]

    def test_a_take_judged_by_its_file_is_drawn_again_from_the_scan_kept_beside_that_file(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("from", shows=SHOWS), framed_clip("from"))
        rig.lay(Laid("from"))
        clip = rig.add_file("outside.mp4", b"a clip", a_clip_of(3.0))
        write_motion(clip, digest_of(b"a clip"), CALM)
        answer = rig.write_answer(answered(rig.take_sheet("shot", CALM), anatomy=fixable()))
        assert rig.record("shot", answer, "--file", str(clip)).status == EXIT_OK

        done = rig.redraw("shot", answer, "--file", str(clip))

        assert done.status == EXIT_OK, done.err
        assert "shot-redraw1" in ids_of(rig)

    def test_a_take_without_its_file_is_refused_for_want_of_a_call(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("from", shows=SHOWS), framed_clip("from"))
        rig.lay(Laid("from"))
        answer = rig.write_answer(answered(rig.take_sheet("shot", CALM), anatomy=fixable()))
        before = rig.plan_text()

        done = rig.redraw("shot", answer)

        assert done.status == EXIT_REFUSED
        assert "shot has no call in the ledger" in done.err
        assert rig.plan_text() == before


class TestAfterTheRequestWasReworded:
    def test_a_fix_follows_the_answer_that_was_recorded_against_the_request_as_sent(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS))
        rig.lay(Laid("scene"))
        rig.journal_fetch("scene")
        rig.reword("scene", "Mara on the pier at dusk, in a red coat")
        answer = rig.write_answer(answered(sheet_in(rig.document, "scene"), extra_person=fixable()))
        assert rig.record("scene", answer).status == EXIT_OK

        done = rig.fix("scene", answer)

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["scene", "scene-fix1"]
