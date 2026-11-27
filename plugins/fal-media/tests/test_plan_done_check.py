"""`falkit plan next` is done only when each chosen picture and take is judged or accepted, and
each joint between two passed takes too."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fal_cmd_docs import Result, run
from fal_judge_docs import answered, person, place, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import clip_showing, motion
from fal_pair_docs import SLIPPED, answer_joint, passed_cut, send_back
from fal_plan_docs import Json, voice
from fal_prefilter_docs import prefilter_fails, says_pass
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_prefilter import BLACK
from falkit.judge_status import NO_PAIR_RECORD, NOT_JUDGED, PREFILTERED, UNJUDGED_TAG
from falkit.plan_cli import PlanCommand

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
DONE = "every request is verified (1 request(s))\n"
# Another prompt, so the ledger ties each call to its own request.
HALL = still("hall", shows=SHOWS, input={"prompt": "Mara in the hall", "resolution": "2K"})
WATCHED = "the user watched the round"


@pytest.fixture
def picture(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(still("scene", shows=SHOWS))
    rig.lay(Laid("scene"))
    return rig


def plan_next(rig: JudgeRig, *extra: str, journal: JournalFactory | None = None) -> Result:
    command = PlanCommand(rig.sources, journal or (lambda: rig.journal))
    return run(command, "next", str(rig.plan_path), *extra)


def judge_picture(rig: JudgeRig) -> None:
    answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))
    assert rig.record("scene", answer).status == EXIT_OK


def restate(rig: JudgeRig, step: str, what: Json) -> None:
    document = rig.plan_now()
    requests = document["requests"]
    assert isinstance(requests, list)
    for each in requests:
        if each["id"] == step:
            each["shows"] = what
    rig.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def accepted(rig: JudgeRig) -> list[dict[str, object]]:
    return [dict(row.fields) for row in rig.verdicts() if row.fields.get("by") == "user"]


class TestTheDoneCheck:
    def test_a_chosen_picture_never_judged_keeps_the_plan_from_done(
        self, picture: JudgeRig
    ) -> None:
        done = plan_next(picture)

        assert (done.status, done.out) == (EXIT_REFUSED, "")
        assert done.err.splitlines()[:2] == [
            "falkit: every request is verified, but 1 chosen file(s) have no current judge "
            "record, so the plan is not done:",
            f"  scene t1 (chosen)  missing  scene-t1.png: {NOT_JUDGED}",
        ]
        assert f"`falkit judge backfill {picture.plan_path}` writes their sheets" in done.err
        assert "--accept-unjudged REASON" in done.err

    def test_a_judged_plan_is_done(self, picture: JudgeRig) -> None:
        judge_picture(picture)

        assert plan_next(picture) == Result(EXIT_OK, DONE, "")

    def test_a_stale_record_counts_as_none(self, picture: JudgeRig) -> None:
        judge_picture(picture)
        restate(picture, "scene", shows(people=[person()], place=place()))

        done = plan_next(picture)

        assert done.status == EXIT_REFUSED
        assert "  scene t1 (chosen)  stale  scene-t1.png: " in done.err

    def test_a_try_the_cut_does_not_take_needs_no_record(self, picture: JudgeRig) -> None:
        picture.lay(Laid("scene"))
        judge_picture(picture)

        assert plan_next(picture).status == EXIT_OK

    def test_sound_needs_no_judge(self, make_judge: MakeJudge) -> None:
        rig = make_judge(voice())
        rig.lay(Laid("voice"))

        assert plan_next(rig) == Result(EXIT_OK, DONE, "")

    def test_the_json_mode_is_refused_alike(self, picture: JudgeRig) -> None:
        done = plan_next(picture, "--json")

        assert (done.status, done.out) == (EXIT_REFUSED, "")
        assert "have no current judge record, so the plan is not done" in done.err


class TestTheUsersAcceptance:
    def test_it_finishes_the_plan_and_says_so(self, picture: JudgeRig) -> None:
        done = plan_next(picture, "--accept-unjudged", WATCHED)

        assert (done.status, done.out) == (EXIT_OK, DONE)
        assert done.err == "falkit: the user accepted 1 chosen file(s) unjudged\n"

    def test_it_is_a_pass_of_the_user_in_the_journal(self, picture: JudgeRig) -> None:
        plan_next(picture, "--accept-unjudged", WATCHED)

        [row] = accepted(picture)
        assert (row["verdict"], row["reason"], row["tags"]) == ("pass", WATCHED, [UNJUDGED_TAG])
        assert row["file"] == "scene-t1.png"

    def test_it_holds_on_later_runs(self, picture: JudgeRig) -> None:
        plan_next(picture, "--accept-unjudged", WATCHED)

        assert plan_next(picture) == Result(EXIT_OK, DONE, "")

    def test_it_holds_for_the_bytes_accepted_and_not_a_later_take(self, picture: JudgeRig) -> None:
        plan_next(picture, "--accept-unjudged", WATCHED)
        picture.lay(Laid("scene"))

        done = plan_next(picture)

        assert done.status == EXIT_REFUSED
        assert "  scene t2 (chosen)  missing  scene-t2.png: " in done.err

    def test_a_file_that_is_gone_cannot_be_accepted(self, picture: JudgeRig) -> None:
        picture.files["scene#1"].unlink()

        done = plan_next(picture, "--accept-unjudged", WATCHED)

        assert done.status == EXIT_REFUSED
        assert "  scene t1 (chosen)  missing: " in done.err
        assert accepted(picture) == []

    def test_the_files_in_place_are_accepted_and_a_gone_one_still_keeps_it_from_done(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS), HALL)
        rig.lay(Laid("scene"), Laid("hall"))
        rig.files["hall#1"].unlink()

        done = plan_next(rig, "--accept-unjudged", WATCHED)

        assert done.status == EXIT_REFUSED
        assert "falkit: the user accepted 1 chosen file(s) unjudged\n" in done.err
        assert "but 1 chosen file(s) have no current judge record" in done.err
        assert "  hall t1 (chosen)  missing: " in done.err
        assert [row["file"] for row in accepted(rig)] == ["scene-t1.png"]

    def test_a_plan_not_yet_done_is_refused_and_nothing_is_written(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS))

        done = plan_next(rig, "--accept-unjudged", WATCHED)

        assert (done.status, done.out) == (EXIT_REFUSED, "")
        assert done.err == (
            "falkit: --accept-unjudged is for a plan whose every request is verified; "
            "`plan next` says offer now, so nothing was accepted\n"
        )
        assert accepted(rig) == []

    def test_with_nothing_to_accept_it_says_so(self, picture: JudgeRig) -> None:
        judge_picture(picture)

        done = plan_next(picture, "--accept-unjudged", WATCHED)

        assert (done.status, done.out) == (EXIT_OK, DONE)
        assert "nothing to accept, every chosen file has a current record" in done.err
        assert accepted(picture) == []

    def test_a_journal_that_does_not_take_it_leaves_the_plan_not_done(
        self, picture: JudgeRig
    ) -> None:
        def broken() -> Journal:
            raise OSError("the journal is read-only")

        done = plan_next(picture, "--accept-unjudged", WATCHED, journal=broken)

        assert done.status == EXIT_REFUSED
        assert (
            "the journal did not take the user's acceptance of scene-t1.png: "
            "the journal is read-only" in done.err
        )

    def test_a_blank_reason_is_a_usage_error(
        self, picture: JudgeRig, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            plan_next(picture, "--accept-unjudged", "  ")

        assert stopped.value.code == EXIT_USAGE
        assert "--accept-unjudged needs the user's reason" in capsys.readouterr().err


@pytest.fixture
def black_take(make_judge: MakeJudge) -> JudgeRig:
    rig = make_judge(clip_showing(motion=motion(action="she turns to the door")))
    rig.lay(Laid("shot", kind="video", seconds=3.0))
    prefilter_fails(rig, BLACK)
    return rig


class TestATakeThePrefilterFailed:
    def test_it_keeps_the_plan_from_done_for_the_user_and_asks_no_judge(
        self, black_take: JudgeRig
    ) -> None:
        done = plan_next(black_take)

        assert (done.status, done.out) == (EXIT_REFUSED, "")
        assert done.err.splitlines()[:2] == [
            "falkit: every request is verified, but 1 chosen take(s) failed the prefilter and "
            "wait for the user, so the plan is not done:",
            f"  shot t1 (chosen)  prefiltered  shot-t1.mp4: {PREFILTERED}: {BLACK} open",
        ]
        assert "--by user --code CODE" in done.err
        assert "judge backfill" not in done.err

    def test_accepting_unjudged_files_leaves_it_to_the_user(self, black_take: JudgeRig) -> None:
        done = plan_next(black_take, "--accept-unjudged", WATCHED)

        assert done.status == EXIT_REFUSED
        assert "failed the prefilter and wait for the user" in done.err
        assert "nothing to accept" not in done.err
        assert accepted(black_take) == []

    def test_once_the_user_cleared_it_the_judge_is_asked(self, black_take: JudgeRig) -> None:
        says_pass(black_take)

        done = plan_next(black_take)

        assert done.status == EXIT_REFUSED
        assert f"  shot t1 (chosen)  missing  shot-t1.mp4: {NOT_JUDGED}" in done.err
        assert "failed the prefilter" not in done.err


@pytest.fixture
def cut(make_judge: MakeJudge) -> JudgeRig:
    return passed_cut(make_judge)


DONE_TWO = "every request is verified (2 request(s))\n"


class TestTheJoints:
    def test_a_joint_between_two_passed_takes_without_a_pair_record_keeps_it_from_done(
        self, cut: JudgeRig
    ) -> None:
        done = plan_next(cut)

        assert (done.status, done.out) == (EXIT_REFUSED, "")
        assert done.err.splitlines()[:2] == [
            "falkit: every request is verified, but 1 joint(s) between two passed takes have no "
            "pair record, so the plan is not done:",
            f"  j1 (cut) shot t1 > next t1  missing: {NO_PAIR_RECORD}",
        ]
        assert f"`falkit judge backfill {cut.plan_path}` writes their sheets" in done.err

    def test_the_pair_record_lets_it_finish(self, cut: JudgeRig) -> None:
        assert answer_joint(cut, P3=SLIPPED).status == EXIT_OK

        assert plan_next(cut) == Result(EXIT_OK, DONE_TWO, "")

    def test_a_joint_whose_take_was_sent_back_waits_and_holds_nothing(self, cut: JudgeRig) -> None:
        send_back(cut, "next")

        assert plan_next(cut).status == EXIT_OK

    def test_the_users_acceptance_covers_it_on_both_takes(self, cut: JudgeRig) -> None:
        done = plan_next(cut, "--accept-unjudged", WATCHED)

        assert (done.status, done.out) == (EXIT_OK, DONE_TWO)
        assert done.err == "falkit: the user accepted 0 chosen file(s) and 1 joint(s) unjudged\n"
        assert [(row["file"], row["join"], row["tags"]) for row in accepted(cut)] == [
            ("shot-t1.mp4", "j1", [UNJUDGED_TAG]),
            ("next-t1.mp4", "j1", [UNJUDGED_TAG]),
        ]

    def test_the_acceptance_holds_on_later_runs(self, cut: JudgeRig) -> None:
        plan_next(cut, "--accept-unjudged", WATCHED)

        assert plan_next(cut) == Result(EXIT_OK, DONE_TWO, "")
