"""A call found through the journal: what it sent, how a take is picked, a journal that fails."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_judge_docs import a_clip_request, still
from fal_judge_rig import JudgeRig, Laid
from falkit.fetch_process import SubprocessRunner
from falkit.journal_rows import Head
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_context import load_context
from falkit.judge_files import ReferenceFile, find_file, reference_files
from falkit.judge_sent import SentCalls, SentRequest, as_sent, sent_by
from falkit.judge_sent_input import LinkTracer
from falkit.plan_input import SEED_FIELD, TEXT_SLOT, MarkerSlot, SeedRange
from falkit.plan_model import Step
from falkit.plan_status import StepStatus

MakeJudge = Callable[..., JudgeRig]
PLAN = "demo"


def step_of(prompt: str | None) -> Step:
    fields: dict[str, object] = {} if prompt is None else {"prompt": prompt}
    return Step(1, "scene", "image", "fal-ai/x", fields)


def add_call(
    journal: Journal, call: str, *, step: str = "scene", take: int | None = 1, plan: str = PLAN
) -> None:
    """A fetched call as the journal holds it: what it sent, then a verified outcome."""
    head = Head(call, "fal-ai/x", step_id=step, plan_id=plan)
    journal.add("sent", head, {"tool": "submit_job", "input": {}, "input_sha256": "a" * 64})
    outcome: dict[str, object] = {"result": "verified", "files": []}
    if take is not None:
        outcome["take"] = take
    journal.add("outcome", head, outcome)


class TestTheNote:
    def test_a_reworded_prompt_says_what_was_sent(self) -> None:
        sent = SentRequest("c1", "Mara at dawn", "Mara at dusk")

        assert sent.reworded
        assert "reworded after c1 was sent" in sent.note
        assert "Mara at dawn" in sent.note

    def test_a_prompt_that_is_the_same_says_something_else_changed(self) -> None:
        sent = SentRequest("c1", "Mara at dawn", "Mara at dawn")

        assert not sent.reworded
        assert "something else in the request's input changed" in sent.note

    def test_a_call_with_no_prompt_in_the_journal_says_so(self) -> None:
        sent = SentRequest("c1", None, "Mara at dusk")

        assert not sent.reworded
        assert "holds no row of what it sent" in sent.note

    def test_a_long_prompt_is_cut_in_the_note(self) -> None:
        sent = SentRequest("c1", "x" * 1000, "y")

        assert len(sent.note) < 400


class TestTheRequestAsSent:
    def test_only_the_prompt_is_replaced(self) -> None:
        step = Step(1, "scene", "image", "fal-ai/x", {"prompt": "new", "resolution": "2K"})

        found = as_sent(step, SentRequest("c1", "old", "new"))

        assert found.input == {"prompt": "old", "resolution": "2K"}
        assert found.id == step.id
        assert step.input["prompt"] == "new"

    @pytest.mark.parametrize(
        "sent",
        [None, SentRequest("c1", None, "new"), SentRequest("c1", "new", "new")],
        ids=["no call", "no prompt known", "not reworded"],
    )
    def test_the_step_stays_as_it_is_when_nothing_was_reworded(
        self, sent: SentRequest | None
    ) -> None:
        step = step_of("new")

        assert as_sent(step, sent) is step

    def test_a_request_with_no_prompt_gets_the_one_that_was_sent(self) -> None:
        found = as_sent(step_of(None), SentRequest("c1", "old", None))

        assert found.input == {"prompt": "old"}


class TestPickingACall:
    @pytest.fixture
    def journal(self, tmp_path: Path) -> Journal:
        return Journal(tmp_path / "journal.jsonl")

    def calls(self, journal: Journal) -> SentCalls:
        return SentCalls(lambda: journal)

    def test_the_newest_try_of_the_request_is_picked(self, journal: Journal) -> None:
        add_call(journal, "c1", take=1)
        add_call(journal, "c2", take=2)

        found = self.calls(journal).of_step(PLAN, "scene", None)

        assert found is not None
        assert found.call == "c2"

    def test_a_named_try_is_picked(self, journal: Journal) -> None:
        add_call(journal, "c1", take=1)
        add_call(journal, "c2", take=2)

        found = self.calls(journal).of_step(PLAN, "scene", 1)

        assert found is not None
        assert found.call == "c1"

    def test_a_call_of_another_request_or_plan_is_not_picked(self, journal: Journal) -> None:
        add_call(journal, "c1", step="other")
        add_call(journal, "c2", plan="elsewhere")

        assert self.calls(journal).of_step(PLAN, "scene", None) is None

    def test_a_call_that_ended_in_a_failure_is_not_picked(self, journal: Journal) -> None:
        head = Head("c1", "fal-ai/x", step_id="scene", plan_id=PLAN)
        journal.add("sent", head, {"tool": "submit_job", "input": {}, "input_sha256": "a" * 64})
        journal.add("outcome", head, {"result": "failed", "take": 1})

        assert self.calls(journal).of_step(PLAN, "scene", None) is None

    def test_a_call_with_no_try_number_is_picked_when_none_is_named(self, journal: Journal) -> None:
        add_call(journal, "c1", take=None)

        found = self.calls(journal).of_step(PLAN, "scene", None)

        assert found is not None
        assert self.calls(journal).of_step(PLAN, "scene", 1) is None

    def test_the_journal_is_read_once(self, journal: Journal) -> None:
        add_call(journal, "c1")
        opened: list[int] = []

        def factory() -> Journal:
            opened.append(1)
            return journal

        calls = SentCalls(factory)
        calls.of_step(PLAN, "scene", None)
        calls.get("c1")

        assert len(opened) == 1

    def test_a_journal_that_cannot_be_read_holds_no_call(self) -> None:
        def broken() -> Journal:
            raise OSError("the journal is read-only")

        factory: JournalFactory = broken

        assert SentCalls(factory).of_step(PLAN, "scene", None) is None
        assert SentCalls(factory).get("c1") is None


class TestTheFieldsThatChanged:
    """A call of the journal that is not a take of the request: which fields it sent otherwise."""

    @pytest.fixture
    def journal(self, tmp_path: Path) -> Journal:
        return Journal(tmp_path / "journal.jsonl")

    def changed(self, journal: Journal, sent: dict[str, object], slot: MarkerSlot | None) -> object:
        row = {"tool": "submit_job", "input": sent, "input_sha256": "a" * 64}
        journal.add("sent", Head("c1", "fal-ai/x"), row)
        step = Step(1, "scene", "image", "fal-ai/x", {"prompt": "a pier", "seed": 3})
        item = StepStatus(step, (), (), (), 1, slot=slot)
        tracer = LinkTracer((item,), (), lambda _call: None, lambda: None)

        found = sent_by(SentCalls(lambda: journal), item, "c1", tracer)

        assert found is not None
        return found.changed

    def test_the_seed_that_marks_a_take_is_no_change(self, journal: Journal) -> None:
        sent: dict[str, object] = {"prompt": "a quay", "seed": 1561522259, "end_user_id": "x"}

        assert self.changed(journal, sent, MarkerSlot(SEED_FIELD, SeedRange())) == ()

    @pytest.mark.parametrize("slot", [None, TEXT_SLOT], ids=["no marker", "text marker"])
    def test_a_seed_of_an_endpoint_marked_otherwise_is_a_change(
        self, journal: Journal, slot: MarkerSlot | None
    ) -> None:
        sent: dict[str, object] = {"prompt": "a quay", "seed": 1561522259}

        assert self.changed(journal, sent, slot) == ("seed",)


class TestATakeWithAMarker:
    """A Seedance call carries the marker of its request, so a reworded one is an altered call."""

    def test_it_is_found_by_the_journal_and_judged_as_sent(self, make_judge: MakeJudge) -> None:
        shot = a_clip_request("shot", depends_on=["scene"])
        shot["input"] = {"duration": "4", "prompt": "waves", "image_urls": ["@ref:scene"]}
        rig = make_judge(still("scene"), shot)
        rig.lay(Laid("scene"), Laid("shot", kind="video"))
        rig.journal_fetch("shot")
        rig.reword("shot", "waves, then a gull")
        ctx = load_context(rig.sources, rig.plan_path, "shot", lambda: rig.journal)

        found = find_file(ctx.status, "shot", ctx.sources.runner(), calls=ctx.calls)

        assert found.attempt == 1
        assert found.entry is not None
        assert found.entry.tool_use_id == "shot-c1"
        assert found.sent is not None
        assert found.sent.reworded
        assert found.sent.prompt == "waves"


class TestThePicturesAsSent:
    """A take judged as sent starts from the frame it was sent, even after that frame moved on."""

    @pytest.fixture
    def rig(self, make_judge: MakeJudge) -> JudgeRig:
        shot = a_clip_request("shot", depends_on=["scene"])
        shot["input"] = {"duration": "4", "prompt": "waves", "image_urls": ["@ref:scene"]}
        rig = make_judge(still("scene"), shot)
        rig.lay(Laid("scene"), Laid("shot", kind="video", content=media().moving_clip.read_bytes()))
        rig.journal_fetch("shot")
        return rig

    def first_frame(self, rig: JudgeRig) -> ReferenceFile:
        ctx = load_context(rig.sources, rig.plan_path, "shot", lambda: rig.journal)
        judged = find_file(ctx.status, "shot", ctx.sources.runner(), calls=ctx.calls)
        return reference_files(ctx.status, ctx.step, judged.sent)[0]

    def test_a_frame_reworded_since_is_shown_as_it_was_sent(self, rig: JudgeRig) -> None:
        rig.reword("scene", "a harbour at dusk")
        rig.reword("shot", "waves, then a gull")

        first = self.first_frame(rig)

        assert first.path == rig.files["scene#1"]
        assert first.problem is None
        assert first.request == "scene"

    def test_a_frame_drawn_again_since_is_not_the_one_shown(self, rig: JudgeRig) -> None:
        rig.reword("scene", "a harbour at dusk")
        rig.lay(Laid("scene"))
        rig.reword("shot", "waves, then a gull")

        assert self.first_frame(rig).path == rig.files["scene#1"]

    def test_a_frame_drawn_again_in_the_same_words_is_not_the_one_shown(
        self, rig: JudgeRig
    ) -> None:
        rig.lay(Laid("scene"))

        assert self.first_frame(rig).path == rig.files["scene#1"]

    def test_a_link_the_ledger_does_not_know_leaves_the_frame_of_the_plan(
        self, rig: JudgeRig
    ) -> None:
        ctx = load_context(rig.sources, rig.plan_path, "shot", lambda: rig.journal)
        sent = SentRequest("c9", "waves", "waves", {"image_urls": ["https://v3.fal.media/x.png"]})

        [first] = reference_files(ctx.status, ctx.step, sent)

        assert first.path == rig.files["scene#1"]

    @requires_ffmpeg
    def test_the_sheet_lists_the_frame_it_was_sent(self, rig: JudgeRig) -> None:
        rig.sources = replace(rig.sources, runner=SubprocessRunner)
        rig.reword("scene", "a harbour at dusk")
        rig.reword("shot", "waves, then a gull")

        references = rig.sheet_json("shot")["references"]

        assert isinstance(references, list)
        assert references[0]["path"] == str(rig.files["scene#1"])
