"""A prompt reworded after the fetch: the take is found through the journal, judged as sent."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_judge_docs import a_clip_request, answered, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid, payload_of
from fal_motion_docs import scan_of
from fal_plan_docs import Json, demo_seed
from fal_redraw_docs import correction
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.fetch_process import SubprocessRunner
from falkit.judge_fix_prompt import OPENING
from falkit.judge_redraw_prompt import amend_prompt
from falkit.request_hash import input_sha256

MakeJudge = Callable[..., JudgeRig]
SENT = "Mara on the pier at dawn"
REWORDED = "Mara on the pier at dusk, in a red coat"
SHOWS = shows(people=[person()])


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    """A fetched picture, with the journal rows of its fetch, and the prompt reworded since."""
    laid = make_judge(still("scene", shows=SHOWS))
    laid.lay(Laid("scene"))
    laid.journal_fetch("scene")
    laid.reword("scene", REWORDED)
    return laid


def notes_of(shown: Json) -> list[str]:
    notes = shown["notes"]
    assert isinstance(notes, list)
    return [str(note) for note in notes]


def sent_answer(rig: JudgeRig, **by_key: object) -> Path:
    """An answer to the sheet of the request as it was sent, which `rig.document` still holds."""
    return rig.write_answer(answered(sheet_in(rig.document, "scene"), **by_key))


def reworded_answer(rig: JudgeRig) -> Path:
    return rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))


class TestTheSheetOfAReworkedRequest:
    def test_it_shows_the_prompt_that_was_sent_and_says_so(self, rig: JudgeRig) -> None:
        shown = rig.sheet_json("scene")

        assert shown["prompt"] == SENT
        assert any("reworded after scene-c1 was sent" in note for note in notes_of(shown))
        assert any(SENT in note for note in notes_of(shown))

    def test_it_is_the_sheet_of_the_request_as_sent_so_that_a_record_can_follow_it(
        self, rig: JudgeRig
    ) -> None:
        shown = rig.sheet_json("scene")

        assert shown["sheet"] == sheet_in(rig.document, "scene").fingerprint
        assert shown["sheet"] != sheet_in(rig.plan_now(), "scene").fingerprint

    def test_the_text_form_carries_the_note_too(self, rig: JudgeRig) -> None:
        done = rig.sheet("scene")

        assert done.status == EXIT_OK
        assert f"prompt: {SENT}" in done.out
        assert "reworded after scene-c1 was sent" in done.out

    def test_a_request_that_was_not_reworded_has_no_such_note(self, make_judge: MakeJudge) -> None:
        plain = make_judge(still("scene", shows=SHOWS))
        plain.lay(Laid("scene"))
        plain.journal_fetch("scene")

        shown = plain.sheet_json("scene")

        assert not [note for note in notes_of(shown) if "sent" in note]
        assert shown["prompt"] == SENT


class TestRecordingAReworkedRequest:
    def test_the_take_is_found_without_naming_its_file(self, rig: JudgeRig) -> None:
        done = rig.record("scene", sent_answer(rig))

        assert done.status == EXIT_OK, done.err
        assert "judged scene-t1.png (request scene, picture): pass" in done.out
        assert "note: the prompt of the request was reworded after scene-c1 was sent" in done.out

    def test_the_record_says_which_request_it_judged_the_take_against(self, rig: JudgeRig) -> None:
        rig.record("scene", sent_answer(rig))

        record = rig.record_of(rig.files["scene#1"])
        assert record["sheet"] == sheet_in(rig.document, "scene").fingerprint
        assert any("reworded after scene-c1 was sent" in note for note in record["notes"])
        assert any(SENT in note for note in record["notes"])

    def test_the_verdict_goes_to_the_journal_under_the_call_that_made_the_file(
        self, rig: JudgeRig
    ) -> None:
        rig.record("scene", sent_answer(rig, extra_person=fixable()))

        [row] = rig.verdicts()
        assert row.head.call == "scene-c1"
        assert row.fields["verdict"] == "redo"
        assert row.fields["file"] == "scene-t1.png"

    def test_an_answer_to_the_reworded_sheet_is_refused_since_the_take_was_not_made_from_it(
        self, rig: JudgeRig
    ) -> None:
        done = rig.record("scene", reworded_answer(rig))

        assert done.status == EXIT_REFUSED
        assert "ask for the sheet again" in done.err
        assert rig.verdicts() == []

    def test_a_named_try_is_found_the_same_way(self, rig: JudgeRig) -> None:
        done = rig.record("scene", sent_answer(rig), "--attempt", "1")

        assert done.status == EXIT_OK, done.err
        assert "judged scene-t1.png" in done.out

    def test_the_newest_fetched_call_of_the_request_is_the_one_found(
        self, make_judge: MakeJudge
    ) -> None:
        both = make_judge(still("scene", shows=SHOWS))
        both.lay(Laid("scene"), Laid("scene"))
        both.journal_fetch("scene", 1)
        both.journal_fetch("scene", 2)
        both.reword("scene", REWORDED)

        done = both.record("scene", sent_answer(both))

        assert "judged scene-t2.png" in done.out

    def test_a_try_the_journal_does_not_know_is_refused(self, rig: JudgeRig) -> None:
        done = rig.record("scene", sent_answer(rig), "--attempt", "4")

        assert done.status == EXIT_REFUSED
        assert "scene has no try 4" in done.err


class TestByTheFile:
    def test_a_file_the_ledger_holds_under_another_request_hash_is_judged_as_sent(
        self, rig: JudgeRig
    ) -> None:
        done = rig.record("scene", sent_answer(rig), "--file", str(rig.files["scene#1"]))

        assert done.status == EXIT_OK, done.err
        assert "note: the prompt of the request was reworded after scene-c1 was sent" in done.out
        [row] = rig.verdicts()
        assert row.head.call == "scene-c1"

    def test_the_sheet_agrees_when_given_the_file(self, rig: JudgeRig) -> None:
        shown = rig.sheet_json("scene", "--file", str(rig.files["scene#1"]))

        assert shown["prompt"] == SENT
        assert shown["attempt"] == 1

    def test_a_converted_copy_with_the_same_bytes_is_found_too(self, rig: JudgeRig) -> None:
        copy = rig.add_file("copy.png", rig.files["scene#1"].read_bytes())

        shown = rig.sheet_json("scene", "--file", str(copy))

        assert shown["prompt"] == SENT

    def test_a_file_no_call_made_is_judged_against_the_plan_as_it_stands(
        self, rig: JudgeRig
    ) -> None:
        other = rig.add_file("retouched.png", b"retouched")

        shown = rig.sheet_json("scene", "--file", str(other))

        assert shown["prompt"] == REWORDED
        assert not [note for note in notes_of(shown) if "sent" in note]

    def test_a_call_the_journal_has_no_row_of_is_judged_as_the_plan_has_it_and_says_so(
        self, make_judge: MakeJudge
    ) -> None:
        silent = make_judge(still("scene", shows=SHOWS))
        silent.lay(Laid("scene"))
        silent.reword("scene", REWORDED)

        shown = silent.sheet_json("scene", "--file", str(silent.files["scene#1"]))

        assert shown["prompt"] == REWORDED
        assert any("holds no row of what it sent" in note for note in notes_of(shown))


class TestWhenNothingIsFound:
    def refused(self, rig: JudgeRig) -> str:
        done = rig.record("scene", reworded_answer(rig))
        assert done.status == EXIT_REFUSED, done.out
        assert rig.verdicts() == []
        return done.err

    @pytest.fixture
    def unjournaled(self, make_judge: MakeJudge) -> JudgeRig:
        """A fetched call whose journal rows are missing, as a journal from before 0.7.0 is."""
        laid = make_judge(still("scene", shows=SHOWS))
        laid.lay(Laid("scene"))
        laid.reword("scene", REWORDED)
        return laid

    def test_the_message_names_the_request_hash_it_looked_for(self, unjournaled: JudgeRig) -> None:
        message = self.refused(unjournaled)

        # The still has no `end_user_id`, so the hash is that of its next take, marked by the seed.
        seed = demo_seed("scene", 1)
        wanted = input_sha256(payload_of(unjournaled.plan_now(), "scene", {}) | {"seed": seed})
        assert "scene has no call in the ledger" in message
        assert f"the request hash looked for was {wanted}" in message

    def test_the_message_says_that_a_backup_of_the_plan_with_the_old_prompt_works(
        self, unjournaled: JudgeRig
    ) -> None:
        message = self.refused(unjournaled)

        assert "backup of the plan that still has the old prompt" in message
        assert "--file PATH" in message

    def test_a_request_that_was_never_called_is_refused_the_same_way(
        self, make_judge: MakeJudge
    ) -> None:
        fresh = make_judge(still("scene", shows=SHOWS))

        message = self.refused(fresh)

        assert "the request hash looked for was" in message
        assert re.search(r"[0-9a-f]{64}", message)

    def test_a_call_of_another_request_in_the_journal_is_not_taken_for_this_one(
        self, make_judge: MakeJudge
    ) -> None:
        elsewhere: dict[str, object] = {"prompt": "a harbour at night"}
        other = make_judge(
            still("scene", shows=SHOWS), still("other", shows=SHOWS, input=elsewhere)
        )
        other.lay(Laid("other"))
        other.journal_fetch("other")

        message = self.refused(other)

        assert "scene has no call in the ledger" in message


FIXED = f"{OPENING} Remove the second person and keep the rest."
TAKE_SENT = "Mara turns to the sea. One continuous take."


def recorded(rig: JudgeRig, step: str, answer: Path) -> Path:
    """The answer, once `judge record` has filed it for the request's file."""
    done = rig.record(step, answer)
    assert done.status == EXIT_OK, done.err
    return answer


class TestAfterAFixOrARedraw:
    def test_the_sheet_of_a_fix_reads_the_repair_prompt_it_was_sent(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=SHOWS))
        rig.lay(Laid("scene"))
        answer = rig.write_answer(
            answered(sheet_in(rig.plan_now(), "scene"), extra_person=fixable())
        )
        assert rig.fix("scene", recorded(rig, "scene", answer)).status == EXIT_OK
        rig.lay(Laid("scene-fix1"))
        rig.journal_fetch("scene-fix1")
        rig.reword("scene-fix1", REWORDED)

        shown = rig.sheet_json("scene-fix1")

        assert shown["prompt"] == FIXED
        assert any("reworded after scene-fix1-c1 was sent" in note for note in notes_of(shown))

    @requires_ffmpeg
    def test_the_sheet_of_a_redrawn_take_reads_the_amended_prompt_it_was_sent(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(a_clip_request("shot", input={"duration": "4", "prompt": TAKE_SENT}))
        rig.lay(Laid("shot", kind="video", seconds=3.0))
        calm = scan_of(72)
        rig.keep_scan("shot", calm)
        answer = rig.write_answer(answered(rig.take_sheet("shot", calm), anatomy=fixable()))
        assert rig.redraw("shot", recorded(rig, "shot", answer)).status == EXIT_OK
        rig.sources = replace(rig.sources, runner=SubprocessRunner)
        rig.lay(Laid("shot-redraw1", kind="video", content=media().moving_clip.read_bytes()))
        rig.journal_fetch("shot-redraw1")
        rig.reword("shot-redraw1", REWORDED)

        shown = rig.sheet_json("shot-redraw1")

        assert shown["prompt"] == amend_prompt(
            TAKE_SENT, ["Remove the second person and keep the rest.", correction("anatomy")]
        )
        assert any("reworded after shot-redraw1-c1 was sent" in note for note in notes_of(shown))
