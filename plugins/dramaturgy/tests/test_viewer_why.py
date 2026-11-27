"""`dramakit viewer ask` and `viewer key --why`: the sheet, the lint and the merge of why probes."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main
from fixtures_package import WritePackage

Run = Callable[..., tuple[int, str, str]]
PutWhy = Callable[[object], Path]


@pytest.fixture
def run_viewer() -> Run:
    def run(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["viewer", *(str(each) for each in argv)], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def put_why(tmp_path: Path) -> PutWhy:
    """Writes a keeper's answer; text as it is, anything else as JSON."""

    def put(data: object) -> Path:
        path = tmp_path / "why.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    return put


GOOD = {
    "question": "How come the harbour is empty by the end?",
    "answer": "the fisherman rows out at dawn",
    "beat_id": "b2",
}


@pytest.fixture
def merge(
    run_viewer: Run, write_package: WritePackage, put_why: PutWhy, tmp_path: Path
) -> Callable[..., tuple[int, str, dict[str, Any] | None]]:
    """Runs `viewer key --why`; the status, the error and the key when one was written."""

    def run(why: object, *, base: str = "harbour") -> tuple[int, str, dict[str, Any] | None]:
        out = tmp_path / "key.json"
        status, _, err = run_viewer(
            "key", write_package(base=base), "--why", put_why(why), "--out", out
        )
        key = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        return status, err, key

    return run


class TestAskSheet:
    @pytest.fixture
    def sheet(self, run_viewer: Run, write_package: WritePackage, tmp_path: Path) -> str:
        status, text, err = run_viewer("ask", write_package(), tmp_path / "round")

        assert (status, err) == (0, "")
        assert text == f"ask: sheet written to {tmp_path / 'round' / 'why_sheet.md'}\n"
        return (tmp_path / "round" / "why_sheet.md").read_text(encoding="utf-8")

    def test_it_lists_each_beat_with_its_fields(self, sheet: str) -> None:
        assert "| id | function | state_change | plants | pays_off | carried_by |" in sheet
        assert (
            "| b2 | ending | the fisherman leaves the harbour for open water |  |  | visual |"
            in sheet
        )

    def test_it_lists_the_questions_already_asked_and_no_answers(self, sheet: str) -> None:
        assert "- P01: At first, where is the fisherman?" in sheet
        assert "the fisherman is on the pier" not in sheet

    def test_it_carries_the_brief_for_why_probes(self, sheet: str) -> None:
        assert "## How to write why probes" in sheet
        assert '{"why": [{"question": "Why ...?"' in sheet

    def test_the_sheet_of_a_package_without_facts_lists_its_beat_questions(
        self, run_viewer: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        run_viewer("ask", write_package(base="kitchen"), tmp_path)

        sheet = (tmp_path / "why_sheet.md").read_text(encoding="utf-8")
        assert "- P01: What changes during the teardown?" in sheet
        assert "| b2 | result | the finished kitchen is shown with the time it took |" in sheet


class TestMerge:
    def test_why_probes_continue_the_numbering_with_beat_carrier_and_parent(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        status, err, key = merge({"why": [GOOD]})

        assert (status, err) == (0, "")
        assert key is not None
        assert [p["id"] for p in key["probes"]] == ["P01", "P02", "P03", "P04", "P05"]
        why = key["probes"][-1]
        assert why == {**GOOD, "id": "P05", "kind": "why", "carried_by": "visual", "parent": "P02"}

    def test_two_why_probes_of_one_beat_share_the_first_probe_of_the_beat(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        second = {**GOOD, "question": "Why does the morning look so calm?", "answer": "no hurry"}

        _, _, key = merge({"why": [GOOD, second]})

        assert key is not None
        assert [(p["id"], p["parent"]) for p in key["probes"][-2:]] == [
            ("P05", "P02"),
            ("P06", "P02"),
        ]

    def test_a_fenced_answer_with_prose_around_it_is_read(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        text = "Here it is:\n```json\n" + json.dumps({"why": [GOOD]}) + "\n```\n"

        status, _, key = merge(text)

        assert status == 0
        assert key is not None
        assert key["probes"][-1]["kind"] == "why"

    def test_a_package_without_facts_merges_onto_its_beat_probes(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        item = {"question": "How come it ends on a number?", "answer": "proof", "beat_id": "b2"}

        _, _, key = merge({"why": [item]}, base="kitchen")

        assert key is not None
        assert key["probes"][-1]["id"] == "P04"
        assert key["probes"][-1]["parent"] == "P02"
        assert key["probes"][-1]["carried_by"] == "narration"


class TestRefusals:
    def test_a_leaking_question_is_refused_naming_the_probe_and_no_key_is_written(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        leaking = {**GOOD, "question": "Why does the fisherman row out?"}

        status, err, key = merge({"why": [leaking]})

        assert status == 2
        assert err.startswith("dramakit: probe P05: the question 'Why does the fisherman row out?'")
        assert "['fisherman', 'row']" in err
        assert key is None

    def test_an_unknown_beat_id_is_refused(
        self, merge: Callable[..., tuple[int, str, dict[str, Any] | None]]
    ) -> None:
        status, err, key = merge({"why": [{**GOOD, "beat_id": "b9"}]})

        assert status == 2
        assert "probe P05 names beat 'b9', which the script lacks" in err
        assert key is None

    @pytest.mark.parametrize("field", ["question", "answer", "beat_id"])
    @pytest.mark.parametrize("value", ["", "  ", None])
    def test_an_empty_or_missing_field_is_refused(
        self,
        merge: Callable[..., tuple[int, str, dict[str, Any] | None]],
        field: str,
        value: str | None,
    ) -> None:
        status, err, key = merge({"why": [{**GOOD, field: value}]})

        assert status == 2
        assert f"why probe 1 has an empty or missing {field}" in err
        assert key is None

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("no json here", "holds no JSON object"),
            ('{"why": "b2"}', "needs an object with a why list"),
            ('{"why": [3]}', "why probe 1 is not an object"),
            ("{not json}", "is not JSON"),
        ],
    )
    def test_an_answer_that_is_not_the_why_object_is_refused(
        self,
        merge: Callable[..., tuple[int, str, dict[str, Any] | None]],
        text: str,
        message: str,
    ) -> None:
        status, err, key = merge(text)

        assert status == 2
        assert message in err
        assert key is None
