"""Reading the answer of a judge, which may come wrapped in prose or a code fence."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.review_answer import MAX_ANSWER_BYTES, evidenced, read_answer

WriteAnswer = Callable[[str | object], Path]

NEEDS = "needs a JSON object with a checked list and a findings list"
BODY = {"checked": [{"rule": "SCR-009", "result": "holds", "evidence": "read it"}], "findings": []}


@pytest.fixture
def write_answer(tmp_path: Path) -> WriteAnswer:
    """The answer file of a judge: a text as it is, or any other value as JSON."""

    def write(content: str | object) -> Path:
        path = tmp_path / "answer.json"
        path.write_text(
            content if isinstance(content, str) else json.dumps(content), encoding="utf-8"
        )
        return path

    return write


class TestReadAnswer:
    def test_a_plain_json_object_is_read(self, write_answer: WriteAnswer) -> None:
        answer = read_answer(write_answer(BODY))

        assert answer.checked == BODY["checked"]
        assert answer.findings == []

    @pytest.mark.parametrize(
        "wrapped",
        [
            pytest.param("Here is the answer.\n```json\n{body}\n```\nDone.", id="a code fence"),
            pytest.param("The judges agree.\n\n{body}", id="prose before"),
            pytest.param("{body}\nThat is all.", id="prose after"),
            pytest.param("\n\n   {body}   \n\n", id="blank lines"),
        ],
    )
    def test_prose_and_a_code_fence_around_the_object_are_skipped(
        self, write_answer: WriteAnswer, wrapped: str
    ) -> None:
        answer = read_answer(write_answer(wrapped.replace("{body}", json.dumps(BODY))))

        assert answer.checked == BODY["checked"]

    @pytest.mark.parametrize(
        ("content", "why"),
        [
            pytest.param("no json here", "holds no object", id="no braces"),
            pytest.param("} before {", "holds no object", id="braces the wrong way round"),
            pytest.param("{}", "lacks a checked list or a findings list", id="an empty object"),
            pytest.param(
                {"checked": []}, "lacks a checked list or a findings list", id="no findings"
            ),
            pytest.param(
                {"findings": []}, "lacks a checked list or a findings list", id="no checked"
            ),
            pytest.param(
                {"checked": {}, "findings": []},
                "lacks a checked list or a findings list",
                id="checked is an object",
            ),
            pytest.param(
                {"checked": [], "findings": "none"},
                "lacks a checked list or a findings list",
                id="findings is a text",
            ),
            pytest.param('{"checked": [], "findings": [}', "is not JSON", id="broken json"),
            pytest.param(
                '{"checked": [], "findings": [], "findings": []}',
                "'findings' appears twice",
                id="a repeated key",
            ),
            pytest.param(
                '{"checked": [], "findings": [], "weight": NaN}',
                "NaN is not a finite JSON number",
                id="not a number",
            ),
        ],
    )
    def test_an_answer_without_the_two_lists_is_refused_with_the_reason(
        self, write_answer: WriteAnswer, content: str | object, why: str
    ) -> None:
        with pytest.raises(ValueError, match=NEEDS) as refused:
            read_answer(write_answer(content))

        assert why in str(refused.value)

    def test_the_refusal_names_the_file(self, write_answer: WriteAnswer) -> None:
        path = write_answer("nothing")

        with pytest.raises(ValueError, match=str(path)):
            read_answer(path)

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="the judge's answer not found"):
            read_answer(tmp_path / "none.json")

    def test_a_file_that_is_not_utf8_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "answer.json"
        path.write_bytes(b'{"checked": [], "findings": []} \xff')

        with pytest.raises(ValueError, match="is not UTF-8 text"):
            read_answer(path)

    def test_a_file_beyond_the_size_cap_is_refused_unread(self, tmp_path: Path) -> None:
        path = tmp_path / "answer.json"
        path.write_text(" " * (MAX_ANSWER_BYTES + 1), encoding="utf-8")

        with pytest.raises(ValueError, match="is larger than"):
            read_answer(path)


class TestTheParts:
    def test_the_parts_a_judge_may_leave_out_read_as_not_given(
        self, write_answer: WriteAnswer
    ) -> None:
        answer = read_answer(write_answer(BODY))

        assert (answer.verdict, answer.no_rule, answer.has_rubric) == (None, [], False)

    def test_the_parts_a_judge_gave_are_there(self, write_answer: WriteAnswer) -> None:
        body = {**BODY, "verdict": "revise", "no_rule": [{"message": "m"}], "rubric": []}

        answer = read_answer(write_answer(body))

        assert answer.verdict == "revise"
        assert answer.no_rule == [{"message": "m"}]
        assert (answer.has_rubric, answer.rubric) == (True, [])

    def test_a_rubric_that_is_null_is_still_a_rubric_that_was_given(
        self, write_answer: WriteAnswer
    ) -> None:
        answer = read_answer(write_answer({**BODY, "rubric": None}))

        assert (answer.has_rubric, answer.rubric) == (True, None)


class TestEvidenced:
    @pytest.mark.parametrize("evidence", ["read the beats", " x "])
    def test_some_text_is_evidence(self, evidence: str) -> None:
        assert evidenced({"evidence": evidence})

    @pytest.mark.parametrize(
        "entry",
        [
            {},
            {"evidence": ""},
            {"evidence": " \n"},
            {"evidence": None},
            {"evidence": 3},
            {"evidence": ["a"]},
        ],
    )
    def test_nothing_or_something_that_is_no_text_is_not(self, entry: dict[str, object]) -> None:
        assert not evidenced(entry)
