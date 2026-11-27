"""The prompt an endpoint's own rewriter ran is kept from the answer, filed with the fetch and shown
on the judge sheet beside the prompt that was sent (H3 returns it, null when it changed nothing)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_fetch_cli_docs import link
from fal_fetch_docs import CLIP_BODY, CLIP_URL, GOOD_PROBE, media_reply
from fal_fetch_run_docs import make_rig
from fal_judge_docs import still
from fal_judge_rig import JudgeRig, Laid
from fal_ledger_docs import PutRows, entry_of, event, reserved, state_of
from falkit.expanded_prompt import expanded_prompt_in
from falkit.journal_rows import Row
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.ledger_events import Event

MakeJudge = Callable[..., JudgeRig]
WORDS = "A woman turns her head and the camera holds."
VIDEO = "minimax/h3-max/image-to-video"


def answer(**fields: object) -> str:
    return json.dumps({"video": {"url": CLIP_URL}, **fields})


class TestReadingTheAnswer:
    def test_it_is_found_beside_the_video(self) -> None:
        assert expanded_prompt_in(answer(expanded_prompt=WORDS)) == WORDS

    def test_it_is_found_one_level_down(self) -> None:
        nested = json.dumps({"data": {"expanded_prompt": WORDS}})

        assert expanded_prompt_in(nested) == WORDS

    def test_it_is_read_down_six_levels_and_not_past_them(self) -> None:
        def wrapped(levels: int) -> str:
            body: object = {"expanded_prompt": WORDS}
            for _ in range(levels):
                body = {"data": body}
            return json.dumps(body)

        assert expanded_prompt_in(wrapped(6)) == WORDS
        assert expanded_prompt_in(wrapped(7)) is None

    @pytest.mark.parametrize("value", [None, "", "  ", 4])
    def test_a_null_blank_or_odd_value_is_no_expansion(self, value: object) -> None:
        assert expanded_prompt_in(answer(expanded_prompt=value)) is None

    @pytest.mark.parametrize("body", [None, "", "{", "[1, 2"])
    def test_a_missing_or_cut_answer_says_nothing(self, body: str | None) -> None:
        assert expanded_prompt_in(body) is None

    def test_an_answer_without_the_field_says_nothing(self) -> None:
        assert expanded_prompt_in(answer()) is None


def completed(body: str | None) -> list[Event]:
    answered: dict[str, object] = {} if body is None else {"body": body}
    return [
        reserved("toolu_1", endpoint=VIDEO),
        event("pending", tool_use_id="toolu_1", request_id="req-1"),
        event("completed", 1000.0, tool_use_id="toolu_1", urls=[link(CLIP_URL)], **answered),
    ]


class TestTheLedgerKeepsIt:
    def test_a_completed_call_has_the_prompt_its_answer_named(self) -> None:
        entry = entry_of(state_of(*completed(answer(expanded_prompt=WORDS))))

        assert entry.expanded_prompt == WORDS

    def test_one_whose_answer_has_null_has_none(self) -> None:
        entry = entry_of(state_of(*completed(answer(expanded_prompt=None))))

        assert entry.expanded_prompt is None

    def test_a_call_with_no_stored_answer_has_none(self) -> None:
        assert entry_of(state_of(*completed(None))).expanded_prompt is None


def verified_row(journal: Journal) -> Row:
    [row] = [each for each in journal.read().rows if each.kind == "outcome"]
    return row


class TestTheFetchFilesIt:
    def fetch(self, ledger: Ledger, put_rows: PutRows, tmp_path: Path, body: str) -> None:
        put_rows(*completed(body))
        make_rig(ledger, tmp_path / "out", [media_reply(CLIP_BODY)], GOOD_PROBE).fetch("toolu_1")

    def test_the_verified_row_carries_the_prompt_the_endpoint_ran(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, tmp_path: Path
    ) -> None:
        self.fetch(ledger, put_rows, tmp_path, answer(expanded_prompt=WORDS))

        assert verified_row(journal).fields["expanded_prompt"] == WORDS

    def test_a_null_expansion_files_no_field(
        self, ledger: Ledger, journal: Journal, put_rows: PutRows, tmp_path: Path
    ) -> None:
        self.fetch(ledger, put_rows, tmp_path, answer(expanded_prompt=None))

        assert "expanded_prompt" not in verified_row(journal).fields


class TestTheSheetShowsIt:
    def laid(self, make_judge: MakeJudge, body: str | None) -> JudgeRig:
        rig: JudgeRig = make_judge(still("plate"))
        rig.lay(Laid("plate"))
        if body is not None:
            rig.put_rows(event("completed", tool_use_id="plate-c1", body=body))
        return rig

    def test_the_text_sheet_prints_it_beside_the_prompt_sent(self, make_judge: MakeJudge) -> None:
        rig = self.laid(make_judge, answer(expanded_prompt=WORDS))

        lines = rig.sheet("plate").out.splitlines()

        assert "prompt: Mara on the pier at dawn" in lines
        assert f"expanded prompt (what the endpoint ran): {WORDS}" in lines

    def test_the_json_sheet_carries_it(self, make_judge: MakeJudge) -> None:
        rig = self.laid(make_judge, answer(expanded_prompt=WORDS))

        assert rig.sheet_json("plate")["expanded_prompt"] == WORDS

    def test_a_call_without_one_prints_no_line_and_a_null_in_json(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.laid(make_judge, None)

        assert "expanded prompt" not in rig.sheet("plate").out
        assert rig.sheet_json("plate")["expanded_prompt"] is None
