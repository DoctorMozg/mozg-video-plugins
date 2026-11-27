"""The drama viewer's definition and the answer shape `dramakit` holds it to."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.viewer_answer import (
    AnswerError,
    AnswerIdError,
    EvidenceError,
    ViewerAnswer,
    load_answer,
)

PLUGIN = Path(__file__).resolve().parents[1]
AGENT = PLUGIN / "agents" / "drama-viewer.md"
COLOURS = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
FIRST_PERSON = re.compile(r"\b(?:I|I'm|I'll|my|me|we|our)\b")

Reply = dict[str, Any]
Save = Callable[..., Path]


def split_agent() -> tuple[dict[str, str], str]:
    text = AGENT.read_text(encoding="utf-8")
    assert text.startswith("---\n"), "the definition must open with frontmatter"
    head, _, body = text[4:].partition("\n---\n")
    return dict(line.split(": ", 1) for line in head.splitlines()), body


@pytest.fixture(scope="module")
def front() -> dict[str, str]:
    return split_agent()[0]


@pytest.fixture(scope="module")
def body() -> str:
    return split_agent()[1]


class TestFrontmatter:
    def test_the_name_is_the_file_name(self, front: dict[str, str]) -> None:
        assert front["name"] == AGENT.stem == "drama-viewer"

    def test_it_reads_and_can_do_nothing_else(self, front: dict[str, str]) -> None:
        assert front["tools"] == "Read"

    def test_the_instructions_of_the_project_stay_out(self, front: dict[str, str]) -> None:
        assert front["omitClaudeMd"] == "true"

    def test_it_runs_on_the_model_of_the_drama_judge(self, front: dict[str, str]) -> None:
        judge = (PLUGIN / "agents" / "drama-judge.md").read_text(encoding="utf-8")

        assert front["model"] == "inherit"
        assert "model: inherit" in judge

    def test_the_description_is_quoted_and_says_when_not_to_use_it(
        self, front: dict[str, str]
    ) -> None:
        value = front["description"]

        assert value[0] == value[-1]
        assert value[0] in "'\""
        assert value.startswith("'Pipeline-only blind viewer of one finished film")
        assert "Not for judging a review pass" in value

    def test_a_valid_color_is_set(self, front: dict[str, str]) -> None:
        assert front["color"] in COLOURS


class TestTheBody:
    def test_it_is_written_without_a_first_person(self, body: str) -> None:
        assert FIRST_PERSON.search(body) is None

    def test_it_has_its_sections_with_red_flags_last(self, body: str) -> None:
        headings = re.findall(r"^## .+$", body, re.MULTILINE)

        assert {"## When to invoke", "## Process", "## Output"} <= set(headings)
        assert headings[-1] == "## Red Flags"

    @pytest.mark.parametrize(
        "rule",
        [
            "Answer only from what the folder shows",
            "Outside knowledge, recognising a known story and guessing are out",
            "the answer is `cannot_tell`",
            "a `quote` copied from `transcript.txt` with its `time_s`",
            "in the full arm a `frame_s` read from `sheets.txt`",
            "no film",
            "`quote`, `time_s` and `frame_s` are always null",
            "Answer each of O1, O2 and O3",
            "One entry for each probe id",
        ],
    )
    def test_it_states_the_rules_of_a_blind_viewer(self, body: str, rule: str) -> None:
        assert rule in body

    def test_the_reply_is_the_object_alone(self, body: str) -> None:
        assert "Reply with the JSON object only" in body

    def test_its_example_object_passes_the_validator(self, body: str, tmp_path: Path) -> None:
        block = re.search(r"```json\n(.*?)\n```", body, re.DOTALL)
        assert block is not None
        path = tmp_path / "example.json"
        path.write_text(block.group(1), encoding="utf-8")

        answer = load_answer(path, "narration", "probes", ["P01", "P02"])

        assert [r.cannot_tell for r in answer.answers] == [False, True]


@pytest.fixture
def save(tmp_path: Path) -> Save:
    def write(*replies: Reply, arm: str = "narration", part: str = "probes", **top: object) -> Path:
        document = {"arm": arm, "run": 1, "part": part, "answers": list(replies)} | top
        path = tmp_path / "answer.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


def quoted(ident: str = "P01", **edits: object) -> Reply:
    reply: Reply = {
        "id": ident,
        "answer": "The blue boat leaves first.",
        "cannot_tell": False,
        "time_s": 1.4,
        "quote": "the blue boat leaves first",
        "frame_s": None,
    }
    return reply | edits


def abstained(ident: str = "P01") -> Reply:
    return quoted(ident, answer=None, cannot_tell=True, time_s=None, quote=None)


class TestLoadAnswer:
    def test_a_quoted_answer_and_an_abstention_are_read(self, save: Save) -> None:
        answer = load_answer(
            save(quoted("P01"), abstained("P02")), "narration", "probes", ["P01", "P02"]
        )

        assert isinstance(answer, ViewerAnswer)
        assert (answer.arm, answer.run, answer.part) == ("narration", 1, "probes")
        assert answer.answers[0].quote == "the blue boat leaves first"
        assert answer.answers[1].answer is None

    def test_prose_and_a_code_fence_around_the_object_are_tolerated(
        self, save: Save, tmp_path: Path
    ) -> None:
        path = save(quoted())
        path.write_text("Here:\n```json\n" + path.read_text() + "\n```\n", encoding="utf-8")

        assert load_answer(path, "narration", "probes", ["P01"]).answers[0].id == "P01"

    def test_an_open_part_is_checked_against_the_o_ids(self, save: Save) -> None:
        path = save(quoted("O1"), quoted("O2"), abstained("O3"), part="open")

        assert len(load_answer(path, "narration", "open", ["O1", "O2", "O3"]).answers) == 3

    def test_a_frame_alone_is_evidence_in_the_full_arm(self, save: Save) -> None:
        reply = quoted(time_s=None, quote=None, frame_s=2.5)

        assert (
            load_answer(save(reply, arm="full"), "full", "probes", ["P01"]).answers[0].frame_s
            == 2.5
        )

    def test_the_control_arm_answers_with_no_evidence(self, save: Save) -> None:
        reply = quoted(time_s=None, quote=None)

        assert (
            load_answer(save(reply, arm="control"), "control", "probes", ["P01"]).arm == "control"
        )


class TestIdsAndHeader:
    def test_an_unknown_id_is_named(self, save: Save) -> None:
        with pytest.raises(AnswerIdError, match=r"\['P09'\] are not asked"):
            load_answer(save(quoted("P01"), quoted("P09")), "narration", "probes", ["P01"])

    def test_a_skipped_id_is_named(self, save: Save) -> None:
        with pytest.raises(AnswerIdError, match=r"\['P02'\] are skipped"):
            load_answer(save(quoted("P01")), "narration", "probes", ["P01", "P02"])

    def test_a_repeated_id_is_named(self, save: Save) -> None:
        with pytest.raises(AnswerIdError, match=r"\['P01'\] are answered more than once"):
            load_answer(save(quoted("P01"), quoted("P01")), "narration", "probes", ["P01"])

    def test_the_wrong_arm_or_part_is_refused(self, save: Save) -> None:
        with pytest.raises(AnswerError, match="expected the 'full' arm"):
            load_answer(save(quoted()), "full", "probes", ["P01"])
        with pytest.raises(AnswerError, match="part 'probes'"):
            load_answer(save(quoted("O1")), "narration", "open", ["O1"])

    def test_a_run_below_one_is_refused(self, save: Save) -> None:
        with pytest.raises(AnswerError, match="run must be"):
            load_answer(save(quoted(), run=0), "narration", "probes", ["P01"])

    def test_text_with_no_object_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "answer.json"
        path.write_text("I cannot tell", encoding="utf-8")

        with pytest.raises(AnswerError, match="no JSON object"):
            load_answer(path, "narration", "probes", ["P01"])

    def test_an_unknown_arm_asked_for_is_a_programming_error(self, save: Save) -> None:
        with pytest.raises(ValueError, match="expected_arm"):
            load_answer(save(quoted()), "everyone", "probes", ["P01"])


class TestEvidenceRules:
    @pytest.mark.parametrize("field", ["answer", "quote", "time_s", "frame_s"])
    def test_a_cannot_tell_with_a_field_set_is_refused(self, save: Save, field: str) -> None:
        reply = abstained() | {field: 1.0 if field.endswith("_s") else "x"}

        with pytest.raises(EvidenceError, match=rf"cannot_tell, so \['{field}'\]"):
            load_answer(save(reply, arm="full"), "full", "probes", ["P01"])

    def test_an_answer_with_no_evidence_is_refused(self, save: Save) -> None:
        with pytest.raises(EvidenceError, match="without evidence it is cannot_tell"):
            load_answer(save(quoted(time_s=None, quote=None)), "narration", "probes", ["P01"])

    def test_a_quote_without_its_time_is_refused(self, save: Save) -> None:
        with pytest.raises(EvidenceError, match="come together"):
            load_answer(save(quoted(time_s=None)), "narration", "probes", ["P01"])

    def test_a_frame_in_the_narration_arm_is_refused(self, save: Save) -> None:
        with pytest.raises(EvidenceError, match="only the full arm has frames"):
            load_answer(save(quoted(frame_s=1.0)), "narration", "probes", ["P01"])

    @pytest.mark.parametrize(
        ("field", "value"), [("quote", "x"), ("time_s", 1.0), ("frame_s", 1.0)]
    )
    def test_the_control_arm_may_cite_nothing(self, save: Save, field: str, value: object) -> None:
        reply = quoted(time_s=None, quote=None) | {field: value}

        with pytest.raises(EvidenceError, match="control arm has no film"):
            load_answer(save(reply, arm="control"), "control", "probes", ["P01"])

    def test_an_answer_that_is_empty_and_not_cannot_tell_is_refused(self, save: Save) -> None:
        with pytest.raises(AnswerError, match="gives no answer"):
            load_answer(save(quoted(answer=" ")), "narration", "probes", ["P01"])

    def test_a_negative_time_is_refused(self, save: Save) -> None:
        with pytest.raises(EvidenceError, match="time_s must be a number"):
            load_answer(save(quoted(time_s=-1)), "narration", "probes", ["P01"])
