"""`falkit judge status`: which fetched pictures and takes have a current judge record."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, answered, person, place, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_media_check_docs import ProbeByName
from fal_motion_docs import clip_showing, motion, scan_of
from fal_pair_docs import (
    IN,
    OUT,
    SLIPPED,
    answer_joint,
    cut_rig,
    pass_take,
    passed_cut,
    send_back,
    status_json,
)
from fal_plan_docs import Json, voice
from fal_prefilter_docs import prefilter_fails, says_pass
from fal_qc_docs import verdict
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.fetch_process import ProcessResult
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.judge_motion_file import motion_path
from falkit.judge_pair_record import pair_record_path
from falkit.judge_prefilter import BLACK, DUPLICATE
from falkit.judge_status import (
    NO_PAIR_RECORD,
    NO_SCAN,
    NO_SHEET,
    NOT_JUDGED,
    OTHER_SHEET,
    OTHER_TAKES,
    PREFILTERED,
    UNJUDGED_TAG,
    FileJudgement,
    PairJudgement,
    PlanJudgement,
    accept_unjudged,
    judge_plan,
    lacking,
    lacking_pairs,
    waivable,
    waived_files,
    waived_pairs,
)

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
# Another prompt, so the ledger ties each call to its own request.
HALL = still("hall", shows=SHOWS, input={"prompt": "Mara in the hall", "resolution": "2K"})
CALM = scan_of(72)


class NoDecoding:
    """ffprobe answers as the rig's fake does, and any call to ffmpeg fails the test."""

    def __init__(self, probe: ProbeByName) -> None:
        self._probe = probe

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] == "ffmpeg":
            raise AssertionError("status must read the kept scan and never decode the take")
        return self._probe.run(args, timeout)


@pytest.fixture
def picture(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(still("scene", shows=SHOWS))
    rig.lay(Laid("scene"))
    return rig


@pytest.fixture
def take(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(clip_showing(motion=motion(action="she turns to the door")))
    rig.lay(Laid("shot", kind="video", seconds=3.0))
    rig.sources = replace(rig.sources, runner=lambda: NoDecoding(rig.probe))
    return rig


def judge_picture(rig: JudgeRig) -> None:
    answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))
    assert rig.record("scene", answer).status == EXIT_OK


def judge_take(rig: JudgeRig) -> None:
    rig.keep_scan("shot", CALM)
    answer = rig.write_answer(answered(rig.take_sheet("shot", CALM)))
    assert rig.record("shot", answer).status == EXIT_OK


def status_of(rig: JudgeRig) -> Json:
    done = rig.run("status", str(rig.plan_path), "--json")
    assert done.status == EXIT_OK, done.err
    return json.loads(done.out)  # type: ignore[no-any-return]


def states(rig: JudgeRig) -> list[tuple[str, int, str, str | None]]:
    files = status_of(rig)["files"]
    assert isinstance(files, list)
    return [(f["step_id"], f["attempt"], f["state"], f["why"]) for f in files]


def restate(rig: JudgeRig, step: str, what: Json) -> None:
    """Changes what a request shows, which changes its questions and leaves its input as it was."""
    document = rig.plan_now()
    requests = document["requests"]
    assert isinstance(requests, list)
    for each in requests:
        if each["id"] == step:
            each["shows"] = what
    rig.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def edit_record(file: Path, change: Callable[[dict[str, object]], object]) -> None:
    record = file.with_name(file.name + ".judge.json")
    document = json.loads(record.read_text(encoding="utf-8"))
    change(document)
    record.write_text(json.dumps(document), encoding="utf-8")


class TestAPicture:
    def test_one_judged_under_todays_questions_is_current(self, picture: JudgeRig) -> None:
        judge_picture(picture)

        assert states(picture) == [("scene", 1, "current", None)]

    def test_one_never_judged_is_missing(self, picture: JudgeRig) -> None:
        assert states(picture) == [("scene", 1, "missing", NOT_JUDGED)]

    def test_one_whose_questions_changed_after_judging_is_stale(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        restate(picture, "scene", shows(people=[person()], place=place()))

        assert states(picture) == [("scene", 1, "stale", OTHER_SHEET)]

    def test_one_fetched_for_an_older_prompt_is_no_try_of_the_request(
        self, picture: JudgeRig
    ) -> None:
        judge_picture(picture)
        picture.reword("scene", "a pier at dusk, two boats tied up")

        assert states(picture) == []

    def test_a_record_that_names_no_sheet_is_stale(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        edit_record(picture.files["scene#1"], lambda record: record.pop("sheet"))

        assert states(picture) == [("scene", 1, "stale", NO_SHEET)]

    def test_a_record_for_other_bytes_is_missing_and_says_how_to_replace_it(
        self, picture: JudgeRig
    ) -> None:
        judge_picture(picture)
        edit_record(picture.files["scene#1"], lambda record: record.update(sha256="ab" * 32))

        [(_, _, state, why)] = states(picture)

        assert state == "missing"
        assert why is not None
        assert "--supersede REASON" in why

    def test_a_file_changed_since_the_fetch_is_missing(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        picture.files["scene#1"].write_bytes(b"painted over")

        [(_, _, state, why)] = states(picture)

        assert state == "missing"
        assert why is not None
        assert why != NOT_JUDGED

    def test_a_file_that_is_gone_is_missing(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        picture.files["scene#1"].unlink()

        [(_, _, state, why)] = states(picture)

        assert state == "missing"
        assert why is not None
        assert "scene-t1.png" in why


class TestATake:
    def test_one_judged_with_its_scan_is_current_and_nothing_is_decoded(
        self, take: JudgeRig
    ) -> None:
        judge_take(take)

        assert states(take) == [("shot", 1, "current", None)]

    def test_one_never_judged_is_missing(self, take: JudgeRig) -> None:
        assert states(take) == [("shot", 1, "missing", NOT_JUDGED)]

    def test_a_record_made_without_a_scan_is_stale(self, take: JudgeRig) -> None:
        judge_take(take)
        edit_record(take.files["shot#1"], lambda record: record.pop("scan"))

        assert states(take) == [("shot", 1, "stale", NO_SCAN)]

    def test_one_whose_kept_scan_is_gone_is_stale_and_says_why(self, take: JudgeRig) -> None:
        judge_take(take)
        motion_path(take.files["shot#1"]).unlink()

        [(_, _, state, why)] = states(take)

        assert state == "stale"
        assert why is not None
        assert why.startswith("today's sheet cannot be built: ")

    def test_one_whose_action_changed_after_judging_is_stale(self, take: JudgeRig) -> None:
        judge_take(take)
        restate(take, "shot", shows(motion=motion(action="she walks out of the door")))

        assert states(take) == [("shot", 1, "stale", OTHER_SHEET)]


class TestWhichFilesAreListed:
    def test_every_fetched_try_is_listed_and_the_chosen_one_is_marked(
        self, picture: JudgeRig
    ) -> None:
        picture.lay(Laid("scene"))

        files = status_of(picture)["files"]

        assert isinstance(files, list)
        assert [(f["attempt"], f["chosen"]) for f in files] == [(1, False), (2, True)]

    def test_a_try_that_fetched_nothing_is_not_listed(self, picture: JudgeRig) -> None:
        picture.lay(Laid("scene", state="failed"))

        assert [attempt for _, attempt, _, _ in states(picture)] == [1]

    def test_a_request_not_yet_made_is_not_listed(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=SHOWS))

        assert status_of(rig)["files"] == []

    def test_sound_is_not_listed(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=SHOWS), voice())
        rig.lay(Laid("scene"), Laid("voice"))

        assert [step for step, _, _, _ in states(rig)] == ["scene"]


class TestATakeThePrefilterFailed:
    def test_a_black_one_is_prefiltered_and_asks_no_judge(self, take: JudgeRig) -> None:
        prefilter_fails(take, BLACK)

        assert states(take) == [("shot", 1, "prefiltered", f"{PREFILTERED}: {BLACK} open")]
        judged = judgement_of(take)
        assert judged.unjudged == ()
        assert tries(judged.blocked) == [("shot", 1, "prefiltered")]

    def test_a_repeat_of_another_take_is_prefiltered_alike(self, take: JudgeRig) -> None:
        prefilter_fails(take, DUPLICATE)

        assert states(take) == [("shot", 1, "prefiltered", f"{PREFILTERED}: {DUPLICATE} open")]

    def test_the_users_pass_after_the_fail_puts_it_back_to_needing_the_judge(
        self, take: JudgeRig
    ) -> None:
        prefilter_fails(take, BLACK)
        says_pass(take)

        assert states(take) == [("shot", 1, "missing", NOT_JUDGED)]
        assert tries(judgement_of(take).unjudged) == [("shot", 1, "missing")]

    def test_a_pass_of_the_agent_leaves_it_prefiltered(self, take: JudgeRig) -> None:
        prefilter_fails(take, BLACK)
        says_pass(take, by="agent")

        assert states(take)[0][2] == "prefiltered"

    def test_the_text_counts_it_and_says_why(self, take: JudgeRig) -> None:
        prefilter_fails(take, BLACK)

        done = take.run("status", str(take.plan_path))

        assert done.out.splitlines() == [
            f"judge status of {take.plan_now()['plan_id']}: "
            "0 current, 0 stale, 0 missing, 1 prefiltered of 1 fetched file(s)",
            f"  shot t1 (chosen)  prefiltered  shot-t1.mp4: {PREFILTERED}: {BLACK} open",
        ]


class TestTheReport:
    def test_the_json_counts_each_state(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=SHOWS), HALL)
        rig.lay(Laid("scene"), Laid("hall"))
        judge_picture(rig)

        found = status_of(rig)

        assert found["plan_id"] == rig.plan_now()["plan_id"]
        assert found["counts"] == {"current": 1, "stale": 0, "missing": 1, "prefiltered": 0}

    def test_the_json_names_the_file_and_its_bytes(self, picture: JudgeRig) -> None:
        file = picture.files["scene#1"]

        files = status_of(picture)["files"]
        assert isinstance(files, list)
        [found] = files

        assert found["file"] == str(file)
        assert isinstance(found["sha256"], str)
        assert len(found["sha256"]) == 64

    def test_the_text_gives_the_tally_and_a_line_per_file(self, picture: JudgeRig) -> None:
        done = picture.run("status", str(picture.plan_path))

        assert done.status == EXIT_OK
        assert done.out.splitlines() == [
            f"judge status of {picture.plan_now()['plan_id']}: "
            "0 current, 0 stale, 1 missing, 0 prefiltered of 1 fetched file(s)",
            f"  scene t1 (chosen)  missing  scene-t1.png: {NOT_JUDGED}",
        ]

    def test_a_plan_that_does_not_fit_the_contract_is_refused(self, picture: JudgeRig) -> None:
        picture.plan_path.write_text('{"plan_id": "x"}', encoding="utf-8")

        done = picture.run("status", str(picture.plan_path))

        assert done.status == EXIT_REFUSED
        assert "does not fit the contract; `falkit plan check` lists why" in done.err


class TestAFileJudgement:
    def test_a_current_one_has_no_why(self) -> None:
        with pytest.raises(ValueError, match="only a current record goes without a why"):
            FileJudgement("scene", 1, True, "current", why="stale anyway")

    def test_one_that_is_not_current_says_why(self) -> None:
        with pytest.raises(ValueError, match="only a current record goes without a why"):
            FileJudgement("scene", 1, True, "missing")

    def test_its_state_is_one_of_four(self) -> None:
        with pytest.raises(
            ValueError, match="state must be one of current, stale, missing, prefiltered"
        ):
            FileJudgement("scene", 1, True, "judged", why="x")  # type: ignore[arg-type]

    def test_a_plan_with_no_fetched_file_counts_none(self) -> None:
        assert PlanJudgement("p", ()).as_text() == (
            "judge status of p: 0 current, 0 stale, 0 missing, 0 prefiltered of 0 fetched file(s)\n"
        )


def judgement_of(rig: JudgeRig) -> PlanJudgement:
    return judge_plan(rig.sources, rig.plan_path, lambda: rig.journal)


def tries(files: Sequence[FileJudgement]) -> list[tuple[str, int, str]]:
    return [(each.step_id, each.attempt, each.state) for each in files]


class TestWhatTheCutWouldTakeUnjudged:
    def test_the_chosen_try_without_a_record_and_no_other(self, picture: JudgeRig) -> None:
        picture.lay(Laid("scene"))

        assert tries(judgement_of(picture).unjudged) == [("scene", 2, "missing")]

    def test_a_chosen_try_whose_record_is_stale(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        restate(picture, "scene", shows(people=[person()], place=place()))

        assert tries(judgement_of(picture).unjudged) == [("scene", 1, "stale")]

    def test_not_a_chosen_try_whose_record_is_current(self, picture: JudgeRig) -> None:
        judge_picture(picture)

        assert judgement_of(picture).unjudged == ()

    def test_the_chosen_try_of_every_request(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=SHOWS), HALL)
        rig.lay(Laid("scene"), Laid("hall"))

        assert tries(judgement_of(rig).unjudged) == [
            ("scene", 1, "missing"),
            ("hall", 1, "missing"),
        ]


class TestARootDrawnAgain:
    @pytest.fixture
    def drawn(self, make_judge: MakeJudge) -> JudgeRig:
        """A take and its redraw, both fetched; only the redraw is judged."""
        rig = make_judge(
            a_clip_request("shot"),
            a_clip_request("shot-redraw1", redraws="shot"),
        )
        rig.lay(Laid("shot", kind="video"), Laid("shot-redraw1", kind="video"))
        rig.keep_scan("shot", CALM)
        rig.keep_scan("shot-redraw1", CALM)
        return rig

    def test_a_redraw_that_passed_is_the_one_chosen_take_of_the_shot(self, drawn: JudgeRig) -> None:
        pass_take(drawn, "shot-redraw1")

        files = judgement_of(drawn).files

        assert [(each.step_id, each.chosen) for each in files] == [
            ("shot", False),
            ("shot-redraw1", True),
        ]
        assert judgement_of(drawn).unjudged == ()

    def test_a_redraw_not_judged_yet_leaves_the_root_chosen(self, drawn: JudgeRig) -> None:
        files = judgement_of(drawn).files

        assert [(each.step_id, each.chosen) for each in files] == [
            ("shot", True),
            ("shot-redraw1", True),
        ]


UNJUDGED = [UNJUDGED_TAG]


class TestWhatTheUserAcceptedUnjudged:
    def test_a_pass_of_the_user_tagged_unjudged(self) -> None:
        assert waived_files([verdict(1.0, "user", sha256="ab" * 32, tags=UNJUDGED)]) == {"ab" * 32}

    @pytest.mark.parametrize(
        "row",
        [
            verdict(1.0, "user"),
            verdict(1.0, "user", tags=["framing"]),
            verdict(1.0, "agent", reason="fine", tags=UNJUDGED),
            verdict(1.0, "judge", tags=UNJUDGED),
            verdict(1.0, "user", "redo", reason="x", tags=UNJUDGED),
        ],
        ids=["a plain pass", "another tag", "the agent", "the judge", "a redo"],
    )
    def test_nothing_else(self, row: Row) -> None:
        assert waived_files([row]) == frozenset()


class TestWhatIsLacking:
    def test_a_file_the_user_accepted_is_not(self, picture: JudgeRig) -> None:
        judged = judgement_of(picture)
        [file] = judged.unjudged

        assert lacking(judged, {str(file.sha256)}) == ()

    def test_a_file_whose_bytes_nobody_accepted_is(self, picture: JudgeRig) -> None:
        judged = judgement_of(picture)

        assert lacking(judged, {"ab" * 32}) == judged.unjudged

    def test_a_file_that_is_gone_is_whatever_was_accepted(self, picture: JudgeRig) -> None:
        picture.files["scene#1"].unlink()
        judged = judgement_of(picture)

        assert tries(lacking(judged, {"ab" * 32})) == [("scene", 1, "missing")]


class TestWhatCanBeAccepted:
    def test_a_fetched_file_in_place(self, picture: JudgeRig) -> None:
        [file] = judgement_of(picture).unjudged

        assert waivable(file)

    @pytest.mark.parametrize(
        "without",
        [
            lambda each: replace(each, entry=None),
            lambda each: replace(each, file=None),
            lambda each: replace(each, sha256=None),
        ],
        ids=["no call", "no path", "no bytes"],
    )
    def test_not_one_without_its_call_its_path_or_its_bytes(
        self, picture: JudgeRig, without: Callable[[FileJudgement], FileJudgement]
    ) -> None:
        [file] = judgement_of(picture).unjudged

        assert not waivable(without(file))


class TestTheUsersAcceptance:
    def test_each_file_gets_a_pass_of_the_user_tagged_unjudged(self, picture: JudgeRig) -> None:
        [file] = judgement_of(picture).unjudged

        assert accept_unjudged(lambda: picture.journal, [file], "watched the round") == ()

        [row] = picture.verdicts()
        assert row.head.call == "scene-c1"
        assert dict(row.fields) == {
            "by": "user",
            "verdict": "pass",
            "file_sha256": file.sha256,
            "file": "scene-t1.png",
            "reason": "watched the round",
            "tags": [UNJUDGED_TAG],
        }

    def test_what_it_files_is_read_back_as_accepted(self, picture: JudgeRig) -> None:
        judged = judgement_of(picture)
        accept_unjudged(lambda: picture.journal, judged.unjudged, "watched the round")

        assert lacking(judged, waived_files(picture.verdicts())) == ()

    def test_a_row_the_journal_does_not_take_is_named(self, picture: JudgeRig) -> None:
        def broken() -> Journal:
            raise OSError("the journal is read-only")

        [file] = judgement_of(picture).unjudged

        assert accept_unjudged(broken, [file], "watched") == (
            "scene-t1.png: the journal is read-only",
        )

    def test_a_file_that_is_gone_is_refused(self, picture: JudgeRig) -> None:
        picture.files["scene#1"].unlink()
        [file] = judgement_of(picture).unjudged

        with pytest.raises(ValueError, match="scene t1 has no fetched file to accept"):
            accept_unjudged(lambda: picture.journal, [file], "watched")
        assert picture.verdicts() == []

    def test_a_reason_is_required(self, picture: JudgeRig) -> None:
        [file] = judgement_of(picture).unjudged

        with pytest.raises(ValueError, match="the user's acceptance needs a reason"):
            accept_unjudged(lambda: picture.journal, [file], "  ")


def joint_of(rig: JudgeRig) -> PairJudgement:
    [pair] = judgement_of(rig).pairs
    return pair


def said(pair: PairJudgement) -> tuple[str, str | None]:
    return pair.state, pair.why


@pytest.fixture
def cut(make_judge: MakeJudge) -> JudgeRig:
    return passed_cut(make_judge)


class TestAJoint:
    def test_between_two_passed_takes_without_a_pair_record_it_is_missing(
        self, cut: JudgeRig
    ) -> None:
        pair = joint_of(cut)

        assert said(pair) == ("missing", NO_PAIR_RECORD)
        assert [(each.step_id, each.attempt) for each in pair.sides] == [("shot", 1), ("next", 1)]

    def test_the_pair_record_of_those_takes_makes_it_current_whatever_it_found(
        self, cut: JudgeRig
    ) -> None:
        assert answer_joint(cut, P3=SLIPPED).status == EXIT_OK

        pair = joint_of(cut)

        assert said(pair) == ("current", None)
        assert pair.record == pair_record_path(cut.files["next#1"], "j1")

    def test_it_stands_on_the_chosen_try_and_not_a_later_one(self, cut: JudgeRig) -> None:
        cut.lay(Laid("next", kind="video", state="fetched"))

        pair = joint_of(cut)

        assert pair.state == "missing"
        assert [(each.step_id, each.attempt) for each in pair.sides] == [("shot", 1), ("next", 1)]

    def test_a_pair_record_kept_beside_the_earlier_take_counts_too(self, cut: JudgeRig) -> None:
        answer_joint(cut)
        kept = pair_record_path(cut.files["next#1"], "j1")
        moved = pair_record_path(cut.files["shot#1"], "j1")
        kept.rename(moved)

        assert joint_of(cut).record == moved

    @pytest.mark.parametrize("side", ["earlier", "later"])
    def test_a_pair_record_made_for_other_takes_does_not(self, cut: JudgeRig, side: str) -> None:
        answer_joint(cut)
        record = pair_record_path(cut.files["next#1"], "j1")
        document = json.loads(record.read_text(encoding="utf-8"))
        document[side]["sha256"] = "ab" * 32
        record.write_text(json.dumps(document), encoding="utf-8")

        assert said(joint_of(cut)) == ("missing", OTHER_TAKES)

    def test_a_pair_record_that_cannot_be_read_is_named(self, cut: JudgeRig) -> None:
        pair_record_path(cut.files["next#1"], "j1").write_text("{", encoding="utf-8")

        state, why = said(joint_of(cut))

        assert state == "missing"
        assert str(why).startswith("next-t1.mp4.pair-j1.judge.json cannot be read: ")

    def test_it_waits_while_a_take_has_no_record_of_its_own(self, make_judge: MakeJudge) -> None:
        rig = cut_rig(make_judge)
        pass_take(rig, "next")

        assert said(joint_of(rig)) == ("waiting", "shot t1 has not passed its own judge")

    def test_it_waits_while_a_take_was_accepted_without_a_record_of_its_own(
        self, make_judge: MakeJudge
    ) -> None:
        rig = cut_rig(make_judge)
        pass_take(rig, "shot")
        accept_unjudged(lambda: rig.journal, judgement_of(rig).unjudged, "watched")

        assert said(joint_of(rig)) == ("waiting", "next t1 has not passed its own judge")

    def test_it_waits_while_a_take_was_sent_back(self, cut: JudgeRig) -> None:
        send_back(cut, "next")

        assert said(joint_of(cut)) == ("waiting", "next t1 has not passed its own judge")

    def test_it_waits_for_a_take_not_yet_made(self, make_judge: MakeJudge) -> None:
        rig = make_judge(a_clip_request("shot", joins=[OUT]), a_clip_request("next", joins=[IN]))
        rig.lay(Laid("shot", kind="video"))
        rig.keep_scan("shot", CALM)
        pass_take(rig, "shot")

        assert said(joint_of(rig)) == ("waiting", "next has no take yet")

    def test_a_journal_that_cannot_be_read_makes_no_joint_due(self, cut: JudgeRig) -> None:
        def broken() -> Journal:
            raise OSError("the journal is gone")

        [pair] = judge_plan(cut.sources, cut.plan_path, broken).pairs

        assert pair.state == "waiting"

    def test_the_report_counts_the_joints_and_gives_a_line_each(self, cut: JudgeRig) -> None:
        done = cut.run("status", str(cut.plan_path))
        document = status_json(cut)

        assert done.out.splitlines()[-2:] == [
            "joints: 0 current, 1 missing, 0 waiting of 1",
            f"  j1 (cut) shot t1 > next t1  missing: {NO_PAIR_RECORD}",
        ]
        assert document["pair_counts"] == {"current": 0, "missing": 1, "waiting": 0}
        pairs = document["pairs"]
        assert isinstance(pairs, list)
        [pair] = pairs
        assert (pair["joint"], pair["earlier"]["step_id"], pair["record"]) == ("j1", "shot", None)


class TestAPairJudgement:
    def test_only_a_current_one_goes_without_a_why(self) -> None:
        with pytest.raises(ValueError, match="only a current pair goes without a why"):
            PairJudgement("j1", "cut", "waiting")

    def test_its_state_is_one_of_three(self) -> None:
        with pytest.raises(ValueError, match="state must be one of current, missing, waiting"):
            PairJudgement("j1", "cut", "judged", why="x")  # type: ignore[arg-type]

    def test_one_that_is_due_names_both_takes(self) -> None:
        with pytest.raises(ValueError, match="a missing pair needs both chosen takes"):
            PairJudgement("j1", "cut", "missing", why=NO_PAIR_RECORD)


class TestJointsTheUserAccepted:
    def test_a_pass_of_the_user_tagged_unjudged_that_names_a_joint(self) -> None:
        row = verdict(1.0, "user", sha256="ab" * 32, tags=UNJUDGED, join="j1")

        assert waived_pairs([row]) == {("j1", "ab" * 32)}
        assert waived_files([row]) == frozenset()

    @pytest.mark.parametrize(
        "row",
        [
            verdict(1.0, "user", join="j1"),
            verdict(1.0, "judge", "redo", tags=UNJUDGED, join="j1"),
            verdict(1.0, "user", "redo", reason="x", tags=UNJUDGED, join="j1"),
            verdict(1.0, "user", tags=UNJUDGED),
        ],
        ids=["a plain pass", "the judge", "a redo", "no joint"],
    )
    def test_nothing_else_accepts_a_joint(self, row: Row) -> None:
        assert waived_pairs([row]) == frozenset()

    def test_a_joint_that_waits_is_never_lacking_whatever_it_holds(self, cut: JudgeRig) -> None:
        [pair] = judgement_of(cut).pairs
        waiting = replace(pair, state="waiting", why="next t1 has not passed its own judge")

        assert lacking_pairs(PlanJudgement("demo", (), (waiting,)), frozenset()) == ()

    def test_both_takes_must_be_accepted_at_the_joint(self, cut: JudgeRig) -> None:
        judged = judgement_of(cut)
        [pair] = judged.pairs
        earlier, later = (("j1", str(each.sha256)) for each in pair.sides)

        assert lacking_pairs(judged, {earlier, later}) == ()
        assert lacking_pairs(judged, {later, ("j2", str(pair.sides[0].sha256))}) == (pair,)

    def test_a_current_or_waiting_joint_is_never_lacking(self, cut: JudgeRig) -> None:
        send_back(cut, "next")

        assert lacking_pairs(judgement_of(cut), frozenset()) == ()

    def test_the_acceptance_names_the_joint_on_each_take_and_is_read_back(
        self, cut: JudgeRig
    ) -> None:
        judged = judgement_of(cut)
        [pair] = judged.pairs

        assert accept_unjudged(lambda: cut.journal, pair.sides, "watched", pair.joint) == ()

        rows = [row for row in cut.verdicts() if row.fields["by"] == "user"]
        assert [(row.head.call, row.fields["join"]) for row in rows] == [
            ("shot-c1", "j1"),
            ("next-c1", "j1"),
        ]
        assert lacking_pairs(judged, waived_pairs(cut.verdicts())) == ()
        assert lacking(judged, waived_files(cut.verdicts())) == ()
