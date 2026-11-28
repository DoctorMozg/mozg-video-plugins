"""`falkit judge record` for a take: the kept scan, cells in the answer, what the scan adds."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_judge_docs import (
    a_clip_request,
    answered,
    everything_passes,
    failed,
    sheet_in,
    shows,
)
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_media_check_docs import ProbeByName
from fal_motion_docs import clip_showing, event, framed_clip, motion, scan_of, start_and_end
from fal_plan_docs import Json
from fal_relip_docs import RELIP_YES, lips_at, lips_stuck, speaking
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.fetch_process import ProcessResult
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_render import NOT_JUDGED
from falkit.judge_sheet import Sheet
from falkit.judge_take_scan import TakeScan
from falkit.qc_record import LIP_CODE, LIP_UNCHECKED_CODE, QcRecord, file_qc

MakeJudge = Callable[..., JudgeRig]
PLANNED = motion(action="she turns to the door")
SECONDS = 3.0
CALM = scan_of(72)


class NoDecoding:
    """ffprobe answers as the rig's fake does, and any call to ffmpeg fails the test."""

    def __init__(self, probe: ProbeByName) -> None:
        self._probe = probe

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] == "ffmpeg":
            raise AssertionError("record must read the kept scan and never decode the take")
        return self._probe.run(args, timeout)


def seen(cells: list[str], **more: object) -> Json:
    fault = failed("a second person stands at the door", "Only one person stands at the door.")
    return fault | {"cells": cells} | more


@pytest.fixture
def take(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(clip_showing(motion=PLANNED))
    rig.lay(Laid("shot", kind="video", seconds=SECONDS))
    rig.sources = replace(rig.sources, runner=lambda: NoDecoding(rig.probe))
    return rig


def answer_for(rig: JudgeRig, scan: TakeScan, **by_key: object) -> Path:
    """The answer to the sheet `judge sheet` would have made for a take with this scan."""
    return rig.write_answer(answered(rig.take_sheet("shot", scan), **by_key))


class TestACriticalTake:
    def test_a_fault_with_cells_redraws_the_take_and_says_where_it_lies(
        self, take: JudgeRig
    ) -> None:
        take.keep_scan("shot", CALM)

        done = take.record("shot", answer_for(take, CALM, person_pops=seen(["1.2", "1.4"])))

        assert done.status == EXIT_OK
        assert "(request shot, video): redraw" in done.out
        assert "critical Q" in done.out
        assert "next: falkit judge redraw " in done.out
        assert "at 0.25 s to 0.75 s" in done.out
        assert f"note: {NOT_JUDGED}" in done.out

    def test_the_journal_row_carries_the_place_and_that_motion_went_unjudged(
        self, take: JudgeRig
    ) -> None:
        take.keep_scan("shot", CALM)

        take.record("shot", answer_for(take, CALM, person_pops=seen(["1.2", "1.4"])))

        [row] = take.verdicts()
        assert row.fields["verdict"] == "redo"
        assert "at 0.25 s to 0.75 s" in str(row.fields["reason"])
        assert NOT_JUDGED in str(row.fields["reason"])

    def test_the_record_keeps_the_cells_the_seconds_and_the_scan(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)

        take.record("shot", answer_for(take, CALM, person_pops=seen(["1.2", "1.4"])))

        record = take.record_of(take.files["shot#1"])
        assert record["kind"] == "video"
        assert record["not_judged"] == NOT_JUDGED
        assert record["scan"]["frames"] == 72
        [entry] = [e for e in record["answers"].values() if e["result"] == "fail"]
        assert (entry["cells"], entry["from_s"], entry["to_s"]) == (["1.2", "1.4"], 0.25, 0.75)

    def test_a_fault_the_first_frame_shows_too_is_kept_and_told(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(*start_and_end(), framed_clip("from", "to", motion=PLANNED))
        rig.lay(Laid("from"), Laid("to"), Laid("shot", kind="video", seconds=SECONDS))
        rig.sources = replace(rig.sources, runner=lambda: NoDecoding(rig.probe))
        rig.keep_scan("shot", CALM)

        done = rig.record("shot", answer_for(rig, CALM, action=seen(["1.2"], in_first_frame=True)))

        assert done.status == EXIT_OK
        assert "the first frame it was sent shows it too" in done.out
        [entry] = [
            e
            for e in rig.record_of(rig.files["shot#1"])["answers"].values()
            if e["result"] == "fail"
        ]
        assert entry["in_first_frame"] is True

    def test_the_flag_is_refused_where_no_first_frame_was_sent(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)

        done = take.record(
            "shot", answer_for(take, CALM, action=seen(["1.2"], in_first_frame=True))
        )

        assert done.status == EXIT_REFUSED
        assert "no first frame was sent with this take" in done.err


END_STATE: Json = {
    "subjects": [{"name": "Mara", "holds": {"right": "the rope"}, "position": {"screen": "left"}}],
    "light": "low sun from the right",
}
OUT_OF_SHOT: Json = {
    "id": "j1",
    "with": "next",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
}


def ending(rig: JudgeRig, ends: dict[str, float]) -> Sheet:
    """The take's sheet as `judge sheet` lays it out for a plan whose windows end at `ends`."""
    sheet = rig.take_sheet("shot", CALM)
    return replace(sheet, take=TakeFacts(CALM, plan_layout(CALM, ends)))


class TestTheEndState:
    def test_the_record_keeps_the_last_frame_described_at_its_seconds(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)
        document = everything_passes(take.take_sheet("shot", CALM)) | {"observed": {"L": END_STATE}}

        done = take.record("shot", take.write_answer(document))

        assert done.status == EXIT_OK, done.err
        assert take.record_of(take.files["shot#1"])["observed"] == [
            {"at_s": pytest.approx(71 / 24), "from": "last_frame", "ref": "L", "frame": 72}
            | END_STATE
        ]

    def test_a_window_that_ends_at_a_joint_is_described_at_the_seconds_of_that_joint(
        self, make_judge: MakeJudge
    ) -> None:
        later = {"with": "shot", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0}
        rig = make_judge(
            a_clip_request("shot", shows=shows(motion=PLANNED), joins=[OUT_OF_SHOT]),
            a_clip_request("next", joins=[OUT_OF_SHOT | later]),
        )
        rig.lay(Laid("shot", kind="video", seconds=SECONDS))
        rig.sources = replace(rig.sources, runner=lambda: NoDecoding(rig.probe))
        rig.keep_scan("shot", CALM)
        document = everything_passes(ending(rig, {"j1": 1.5})) | {"observed": {"E1": END_STATE}}

        done = rig.record("shot", rig.write_answer(document))

        assert done.status == EXIT_OK, done.err
        [observed] = rig.record_of(rig.files["shot#1"])["observed"]
        assert (observed["at_s"], observed["from"], observed["join"]) == (1.5, "join", "j1")
        assert (observed["ref"], observed["frame"]) == ("E1", 37)

    def test_an_answer_without_it_leaves_it_out_of_the_record(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)

        take.record("shot", take.write_answer(everything_passes(take.take_sheet("shot", CALM))))

        assert "observed" not in take.record_of(take.files["shot#1"])

    def test_a_fault_in_it_refuses_the_answer_and_files_nothing(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)
        # The take ends at no joint, so its end state is that of the last frame.
        wrong = {"E1": END_STATE}
        document = everything_passes(take.take_sheet("shot", CALM)) | {"observed": wrong}

        done = take.record("shot", take.write_answer(document))

        assert done.status == EXIT_REFUSED
        assert "observed names 'E1', which is no frame of the end-state block (L)" in done.err
        assert not take.files["shot#1"].with_name("shot-t1.mp4.judge.json").exists()
        assert take.verdicts() == []


class TestAPassingTake:
    def test_a_calm_take_that_passes_every_question_is_filed_as_a_pass(
        self, take: JudgeRig
    ) -> None:
        take.keep_scan("shot", CALM)
        passing = take.write_answer(everything_passes(take.take_sheet("shot", CALM)))

        done = take.record("shot", passing)

        assert done.status == EXIT_OK
        assert "(request shot, video): pass" in done.out
        assert f"note: {NOT_JUDGED}" in done.out
        assert take.record_of(take.files["shot#1"])["decision"] == "pass"


class TestWhatTheScanFoundByItself:
    def test_a_freeze_flags_the_take_whatever_the_judge_answers(self, take: JudgeRig) -> None:
        frozen = scan_of(72, event("freeze", 20, 50))
        take.keep_scan("shot", frozen)
        passing = take.write_answer(everything_passes(take.take_sheet("shot", frozen)))

        done = take.record("shot", passing)

        assert "(request shot, video): flag" in done.out
        assert "major S1 freeze:" in done.out
        [row] = take.verdicts()
        assert "artefact" in str(row.fields["tags"])

    def test_the_finding_stands_in_the_record_beside_the_answers(self, take: JudgeRig) -> None:
        frozen = scan_of(72, event("freeze", 20, 50))
        take.keep_scan("shot", frozen)

        take.record("shot", take.write_answer(everything_passes(take.take_sheet("shot", frozen))))

        record = take.record_of(take.files["shot#1"])
        assert record["answers"]["S1"]["result"] == "fail"
        assert [q["id"] for q in record["questions"]][-1] == "S1"

    def test_an_answer_to_it_is_refused(self, take: JudgeRig) -> None:
        frozen = scan_of(72, event("freeze", 20, 50))
        take.keep_scan("shot", frozen)
        document = everything_passes(take.take_sheet("shot", frozen))
        document["answers"]["S1"] = {"result": "pass"}  # type: ignore[index]

        done = take.record("shot", take.write_answer(document))

        assert done.status == EXIT_REFUSED
        assert "S1 was found by a measure, and takes no answer" in done.err


class TestWhenTheScanIsNotThere:
    def test_without_a_sheet_first_there_is_no_scan_and_it_says_what_to_run(
        self, take: JudgeRig
    ) -> None:
        done = take.record("shot", answer_for(take, CALM))

        assert done.status == EXIT_REFUSED
        assert "there is no scan of shot-t1.mp4" in done.err
        assert "run `falkit judge sheet`" in done.err
        assert take.verdicts() == []

    def test_a_scan_of_another_take_is_not_used(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)
        file = take.files["shot#1"]
        file.write_bytes(b"another take altogether")

        done = take.record("shot", answer_for(take, CALM))

        assert done.status == EXIT_REFUSED

    def test_a_scan_that_has_been_damaged_is_refused_with_the_way_out(self, take: JudgeRig) -> None:
        kept = take.keep_scan("shot", CALM)
        document = json.loads(kept.read_text(encoding="utf-8"))
        document["scan"]["times"] = []
        kept.write_text(json.dumps(document), encoding="utf-8")

        done = take.record("shot", answer_for(take, CALM))

        assert done.status == EXIT_REFUSED
        assert "is damaged" in done.err
        assert "run `falkit judge sheet`" in done.err


class TestTheAnswerMustMatchTheScan:
    def test_an_answer_made_for_a_scan_without_a_freeze_is_refused_after_one_is_found(
        self, take: JudgeRig
    ) -> None:
        answer = answer_for(take, CALM)
        take.keep_scan("shot", scan_of(72, event("freeze", 20, 50)))
        document = json.loads(answer.read_text(encoding="utf-8"))

        done = take.record("shot", answer)

        assert done.status == EXIT_REFUSED
        assert f"is for sheet '{document['sheet']}'" in done.err
        assert "ask for the sheet again" in done.err

    def test_a_cell_that_is_not_in_the_legend_is_named(self, take: JudgeRig) -> None:
        take.keep_scan("shot", CALM)

        done = take.record("shot", answer_for(take, CALM, person_pops=seen(["7.1"])))

        assert done.status == EXIT_REFUSED
        assert "'7.1'" in done.err
        assert "not a cell of this sheet" in done.err

    def test_a_failed_question_about_movement_without_cells_is_recorded_with_a_note(
        self, take: JudgeRig
    ) -> None:
        take.keep_scan("shot", CALM)
        entry = failed("a second person stands there", "Keep the doorway empty.")

        done = take.record("shot", answer_for(take, CALM, person_pops=entry))

        assert done.status == EXIT_OK
        assert "(request shot, video): redraw" in done.out
        assert "note: Q" in done.out
        assert "names no cells" in done.out
        assert '["2.5", "2.9"]' in done.out


OUTSIDE_THE_BAND = "+240 ms (the sound first) for Mara, outside the acceptable band +90/-185 ms"


def lip_finding(rig: JudgeRig) -> QcRecord | None:
    take = rig.files["shot#1"]
    found = file_qc(take, digest_of(take.read_bytes()), rig.journal.read().rows)
    return next((each for each in found.records if each.code == LIP_CODE), None)


@pytest.fixture
def spoken(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(*speaking())
    rig.lay(Laid("sheet"), Laid("line", kind="sound"), Laid("shot", kind="video"))
    rig.keep_scan("shot", CALM)
    return rig


class TestARelip:
    """A relip is offered on the lip offset alone, and only the person's yes decides it."""

    def test_a_passed_take_with_its_lips_outside_the_band_is_offered_one_with_its_price(
        self, spoken: JudgeRig
    ) -> None:
        lips_at(spoken, 240)

        done = spoken.record("shot", answer_for(spoken, CALM))

        assert done.status == EXIT_OK, done.err
        assert "(request shot, video): pass" in done.out
        assert f"relip offered: the lip offset is {OUTSIDE_THE_BAND}" in done.out
        assert "one relip costs $5.25 at most" in done.out
        assert "--relip --by user --supersede" in done.out
        record = spoken.record_of(spoken.files["shot#1"])
        assert record["decision"] == "pass"
        assert record["relip_offer"] == {
            "ms": 240,
            "peak": 0.82,
            "person": "Mara",
            "band": "acceptable",
            "lead_ms": 90,
            "lag_ms": 185,
            "worst_case_usd": 5.25,
            "accepted": False,
        }
        assert [row.fields["verdict"] for row in spoken.verdicts()] == ["pass"]

    def test_an_offer_nobody_answered_is_an_open_issue_that_holds_nothing(
        self, spoken: JudgeRig
    ) -> None:
        lips_at(spoken, -200)

        spoken.record("shot", answer_for(spoken, CALM))

        found = lip_finding(spoken)
        assert found is not None
        assert (found.category, found.severity, found.disposition, found.source) == (
            "speech",
            "issue",
            "open",
            "check",
        )
        assert not found.holds
        assert found.evidence is not None
        assert "-200 ms (Mara), outside +90/-185 ms" in found.evidence

    def test_the_person_s_yes_makes_the_decision_relip(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 240)
        answer = answer_for(spoken, CALM)
        spoken.record("shot", answer)

        done = spoken.record("shot", answer, *RELIP_YES)

        assert done.status == EXIT_OK, done.err
        assert "(request shot, video): relip" in done.out
        assert "relip: decided on the person's yes; it costs $5.25 at most" in done.out
        assert "next: falkit judge relip " in done.out
        record = spoken.record_of(spoken.files["shot#1"])
        assert (record["decision"], record["relip_offer"]["accepted"]) == ("relip", True)
        latest = spoken.verdicts()[-1].fields
        assert (latest["verdict"], latest["tags"]) == ("redo", ["lips"])
        found = lip_finding(spoken)
        assert found is not None
        assert (found.disposition, found.decided_by) == ("will_fix", "user")
        assert found.holds

    @pytest.mark.parametrize(
        "asked", [("--relip",), ("--relip", "--by", "agent")], ids=["nobody", "agent"]
    )
    def test_no_one_but_the_user_decides_it(self, spoken: JudgeRig, asked: tuple[str, ...]) -> None:
        lips_at(spoken, 240)

        done = spoken.record("shot", answer_for(spoken, CALM), *asked)

        assert done.status == EXIT_REFUSED
        assert "only the person says yes to a relip" in done.err
        assert not (spoken.files["shot#1"].parent / "shot-t1.mp4.judge.json").exists()

    def test_by_agent_alone_is_the_default_recorder(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 240)

        done = spoken.record("shot", answer_for(spoken, CALM), "--by", "agent")

        assert done.status == EXIT_OK, done.err
        assert "relip offered" in done.out

    def test_by_user_alone_is_refused(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 240)

        done = spoken.record("shot", answer_for(spoken, CALM), "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "--by user names who said yes to --relip" in done.err

    @pytest.mark.parametrize(("ms", "readable"), [(60, True), (-185, True)], ids=["near", "edge"])
    def test_lips_inside_the_band_offer_none(
        self, spoken: JudgeRig, ms: int, readable: bool
    ) -> None:
        lips_at(spoken, ms, readable=readable)
        answer = answer_for(spoken, CALM)

        done = spoken.record("shot", answer)
        again = spoken.record("shot", answer, *RELIP_YES)

        assert "relip offered" not in done.out
        assert "relip_offer" not in spoken.record_of(spoken.files["shot#1"])
        assert again.status == EXIT_REFUSED
        assert "no relip is offered for this take" in again.err

    def test_the_person_s_yes_files_a_relip_where_the_offset_cannot_be_read(
        self, spoken: JudgeRig
    ) -> None:
        lips_at(spoken, 240, readable=False)
        answer = answer_for(spoken, CALM)
        spoken.record("shot", answer)

        done = spoken.record("shot", answer, *RELIP_YES)

        assert done.status == EXIT_OK, done.err
        assert "(request shot, video): relip" in done.out
        assert "no lip offset outside the bands was read" in done.out
        record = spoken.record_of(spoken.files["shot#1"])
        assert record["decision"] == "relip"
        assert "relip_offer" not in record

    def test_the_person_s_yes_files_a_relip_where_no_offset_is_kept(self, spoken: JudgeRig) -> None:
        answer = answer_for(spoken, CALM)
        spoken.record("shot", answer)

        done = spoken.record("shot", answer, *RELIP_YES)

        assert done.status == EXIT_OK, done.err
        assert spoken.record_of(spoken.files["shot#1"])["decision"] == "relip"

    def test_an_agent_cannot_file_a_relip_without_an_offset(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 240, readable=False)

        done = spoken.record("shot", answer_for(spoken, CALM), "--relip", "--by", "agent")

        assert done.status == EXIT_REFUSED
        assert "only the person says yes to a relip" in done.err

    def test_a_take_whose_picture_failed_is_offered_none(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 240)
        answer = answer_for(spoken, CALM, person_pops=seen(["1.2", "1.4"]))

        done = spoken.record("shot", answer, "--relip", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "no relip is offered for this take: the decision is redraw" in done.err

    def test_a_take_that_speaks_in_its_own_sound_is_told_why_none_is_offered(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(*speaking(voiced=False))
        rig.lay(Laid("sheet"), Laid("line", kind="sound"), Laid("shot", kind="video"))
        rig.keep_scan("shot", CALM)
        lips_at(rig, 240)

        done = rig.record("shot", answer_for(rig, CALM))

        assert done.status == EXIT_OK, done.err
        assert "relip offered" not in done.out
        assert "the take's own sound and no voice input, so no relip can be offered" in done.out

    def test_a_mouth_that_does_not_follow_is_offered_one_with_no_offset(
        self, spoken: JudgeRig
    ) -> None:
        lips_stuck(spoken)

        done = spoken.record("shot", answer_for(spoken, CALM))

        assert done.status == EXIT_OK, done.err
        assert "relip offered: the mouth does not follow the speech within 300 ms" in done.out
        offer = spoken.record_of(spoken.files["shot#1"])["relip_offer"]
        assert (offer["ms"], offer["peak"], offer["accepted"]) == (None, 0.09, False)
        found = lip_finding(spoken)
        assert found is not None
        assert found.evidence is not None
        assert "does not follow the speech within 300 ms (Mara), peak 0.09" in found.evidence

    def test_a_still_is_never_read_for_lips(self, spoken: JudgeRig) -> None:
        sheet = spoken.files["sheet#1"]
        sheet.with_name(sheet.name + ".metrics.json").write_text("not json", encoding="utf-8")
        answer = spoken.write_answer(answered(sheet_in(spoken.plan_now(), "sheet")))

        done = spoken.record("sheet", answer)

        assert done.status == EXIT_OK, done.err
        assert "lip offset" not in done.out


def unchecked_finding(rig: JudgeRig) -> QcRecord | None:
    take = rig.files["shot#1"]
    found = file_qc(take, digest_of(take.read_bytes()), rig.journal.read().rows)
    return next((each for each in found.records if each.code == LIP_UNCHECKED_CODE), None)


class TestUncheckedLips:
    """A take synced to a voice whose lips nothing could read says so at the gate."""

    def test_an_unread_offset_is_an_open_issue_that_holds_nothing(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 0, readable=False)

        done = spoken.record("shot", answer_for(spoken, CALM))

        assert done.status == EXIT_OK, done.err
        assert "open issue: the lip sync is unchecked: its lip offset cannot tell" in done.out
        record = spoken.record_of(spoken.files["shot#1"])
        assert record["lip_unchecked"].startswith("the lip sync is unchecked")
        found = unchecked_finding(spoken)
        assert found is not None
        assert (found.category, found.severity, found.disposition) == ("speech", "issue", "open")
        assert not found.holds

    def test_a_take_never_measured_says_what_keeps_the_offset(self, spoken: JudgeRig) -> None:
        done = spoken.record("shot", answer_for(spoken, CALM))

        assert "no lip offset is kept beside it (`falkit measure sound` keeps one)" in done.out
        assert unchecked_finding(spoken) is not None

    def test_lips_read_in_a_band_leave_no_issue(self, spoken: JudgeRig) -> None:
        lips_at(spoken, 40)

        done = spoken.record("shot", answer_for(spoken, CALM))

        assert "unchecked" not in done.out
        assert unchecked_finding(spoken) is None

    def test_a_take_that_speaks_in_its_own_sound_is_not_flagged(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(*speaking(voiced=False))
        rig.lay(Laid("sheet"), Laid("line", kind="sound"), Laid("shot", kind="video"))
        rig.keep_scan("shot", CALM)

        done = rig.record("shot", answer_for(rig, CALM))

        assert done.status == EXIT_OK, done.err
        assert "unchecked" not in done.out
