"""`falkit judge relip`: the take's lips synced again to its voice, on the person's yes alone."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fal_judge_docs import answered
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_media_check_docs import holding
from fal_motion_docs import scan_of
from fal_plan_docs import Json
from fal_recast_docs import Outcome
from fal_relip_docs import RELIP_YES, VOICE, lips_at, speaking
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.estimate import Estimate
from falkit.estimate_relip import RELIP_ENDPOINT
from falkit.judge_context import load_context
from falkit.judge_relip import RelipEdit, plan_relip, relip_text
from falkit.ledger_cli_write import Refusal

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
# Starts from the last two seconds of the take, so it takes the take and moves with it.
AFTER = holding("after", video_urls=["@tail:shot:2"]) | {"depends_on": ["shot"]}


def relip(rig: JudgeRig, *extra: str, step: str = "shot") -> Outcome:
    return rig.run("relip", str(rig.plan_path), "--step", step, *extra)


def film(make_judge: MakeJudge, *extra: Json, voiced: bool = True) -> JudgeRig:
    """The speaking take laid and scanned, its lips 240 ms off, and a request that takes it."""
    rig = make_judge(*speaking(voiced=voiced), AFTER, *extra)
    rig.lay(Laid("sheet"), Laid("line", kind="sound"), Laid("shot", kind="video"))
    rig.keep_scan("shot", CALM)
    lips_at(rig, 240)
    return rig


def said_yes(rig: JudgeRig) -> None:
    answer = rig.write_answer(answered(rig.take_sheet("shot", CALM)))
    assert rig.record("shot", answer).status == EXIT_OK
    yes = rig.record("shot", answer, *RELIP_YES)
    assert yes.status == EXIT_OK, yes.err


def edit_of(rig: JudgeRig, step: str = "shot") -> RelipEdit:
    """The relip as the command would write it into the plan file."""
    ctx = load_context(rig.sources, rig.plan_path, step, lambda: rig.journal)
    return plan_relip(json.loads(rig.plan_text()), ctx.status, ctx.step)


def request_in(edit: RelipEdit, step: str) -> Json:
    requests: list[Json] = edit.document["requests"]  # type: ignore[assignment]
    found = [each for each in requests if each["id"] == step]
    assert len(found) == 1
    return found[0]


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    return film(make_judge)


class TestTheRelipItAdds:
    def test_it_comes_right_after_the_take_and_mends_it_with_its_voice(self, rig: JudgeRig) -> None:
        edit = edit_of(rig)

        requests: list[Json] = edit.document["requests"]  # type: ignore[assignment]
        assert [each["id"] for each in requests] == [
            "sheet",
            "line",
            "shot",
            "shot-relip1",
            "after",
        ]
        added, take = request_in(edit, "shot-relip1"), request_in(edit, "shot")
        assert added["endpoint"] == RELIP_ENDPOINT
        assert added["kind"] == "video"
        assert added["input"] == {"video_url": "@ref:shot", "audio_url": VOICE}
        assert added["depends_on"] == ["shot", "line"]
        assert added["repairs"] == {"kind": "relip", "of": "shot"}
        assert (added["shows"], added["links"]) == (take["shows"], take["links"])

    def test_the_takers_without_a_call_take_the_relip(self, rig: JudgeRig) -> None:
        edit = edit_of(rig)

        after = request_in(edit, "after")
        assert after["input"]["video_urls"] == ["@tail:shot-relip1:2"]  # type: ignore[index]
        assert after["depends_on"] == ["shot-relip1"]
        assert edit.repointed == ("after",)

    def test_the_take_stays_as_it_is(self, rig: JudgeRig) -> None:
        before = rig.request_now("shot")

        assert request_in(edit_of(rig), "shot") == before

    def test_the_contract_is_raised_to_the_first_that_has_repairs(self, rig: JudgeRig) -> None:
        edit = edit_of(rig)

        assert edit.document["contract_version"] == "0.8.0"
        assert "0.8.0 is the first that has `repairs`" in edit.notes[0]

    def test_a_relip_of_a_relip_is_numbered_from_the_chain_root(
        self, make_judge: MakeJudge
    ) -> None:
        first = edit_of(film(make_judge))
        again = film(make_judge, request_in(first, "shot-relip1"))

        assert edit_of(again, "shot-relip1").request_id == "shot-relip2"


class TestWhatTheEditRefuses:
    def test_a_take_that_speaks_in_its_own_sound_has_no_voice_to_sync_to(
        self, make_judge: MakeJudge
    ) -> None:
        rig = film(make_judge, voiced=False)

        with pytest.raises(Refusal, match="holds no voice input, so there is no voice to sync"):
            edit_of(rig)

    def test_a_taker_with_a_call_stops_it(self, rig: JudgeRig) -> None:
        rig.lay(Laid("after"))

        with pytest.raises(Refusal, match="after took the output of shot and already has a call"):
            edit_of(rig)

    def test_a_take_with_a_relip_after_it_is_not_relipped_again(
        self, make_judge: MakeJudge
    ) -> None:
        first = edit_of(film(make_judge))
        again = film(make_judge, request_in(first, "shot-relip1"))

        with pytest.raises(Refusal, match="shot-relip1 already stands after shot; judge that one"):
            edit_of(again)


class TestTheCommand:
    def refused(self, rig: JudgeRig, done: Outcome, words: str) -> None:
        assert done.status == EXIT_REFUSED
        assert words in done.err
        assert "relip" not in rig.plan_text()

    def test_a_take_the_person_did_not_say_yes_to_is_not_relipped(self, rig: JudgeRig) -> None:
        rig.record("shot", rig.write_answer(answered(rig.take_sheet("shot", CALM))))

        self.refused(rig, relip(rig), "the record of shot-t1.mp4 decides pass")

    def test_a_take_with_no_record_is_not_relipped(self, rig: JudgeRig) -> None:
        self.refused(rig, relip(rig), "shot-t1.mp4 has no record")

    def test_a_take_that_speaks_in_its_own_sound_is_refused(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, voiced=False)
        take = rig.files["shot#1"]
        # Filed by hand: `judge record` offers no relip on such a take, so none can be said yes to.
        record = {"schema_version": 1, "sha256": digest_of(take.read_bytes()), "decision": "relip"}
        take.with_name(take.name + ".judge.json").write_text(json.dumps(record), encoding="utf-8")

        self.refused(rig, relip(rig), "holds no voice input, so there is no voice to sync")

    def test_a_relip_whose_input_lengths_are_unknown_is_refused_with_why(
        self, rig: JudgeRig
    ) -> None:
        said_yes(rig)

        done = relip(rig)

        self.refused(rig, done, "shot-relip1 is not added, because it cannot be priced")
        assert "the length of another request's output (@ref:) is not known" in done.err
        assert "until those lengths are known, a retake is the way" in done.err

    def test_a_still_is_never_relipped(self, rig: JudgeRig) -> None:
        done = relip(rig, step="sheet")

        assert done.status == EXIT_REFUSED
        assert "sheet makes image; only a take is relipped" in done.err


def test_the_report_names_the_request_the_voice_the_price_and_what_is_next(
    rig: JudgeRig,
) -> None:
    price = Estimate(RELIP_ENDPOINT, "sync", 5.0, 5.25, (), (), (), ())

    out = relip_text(edit_of(rig), price, rig.plan_path, "indent 2")

    assert f"relip added: shot-relip1 ({RELIP_ENDPOINT}), right after shot" in out
    assert f"the lips of shot are synced again to its voice {VOICE}" in out
    assert "now take it instead: after" in out
    assert "price: expected $5.00, worst case $5.25 (one call)" in out
    assert "next: falkit plan check " in out
