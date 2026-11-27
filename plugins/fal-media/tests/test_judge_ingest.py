"""`falkit judge ingest`: an agent's final message filed into the answer slot of its sheet."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import pytest
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_cli import JudgeCommand
from falkit.judge_ingest import WAVE, extract_answer
from falkit.ledger_cli_write import Refusal


def sheet_text(code: str) -> str:
    return f"judge sheet: demo (picture), plan p\nsheet code: {code}\nopen the picture with Read\n"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A backfill folder: three sheets, one of them a joint's."""
    for name, code in (("scene-t1", "aaaa1111"), ("shot-t2", "bbbb2222"), ("pair-j1", "cccc3333")):
        (tmp_path / f"{name}.txt").write_text(sheet_text(code), encoding="utf-8")
    return tmp_path


def reply(code: str, summary: str = "fine") -> str:
    answer = {"sheet": code, "answers": {"Q1": {"result": "pass"}}, "summary": summary}
    return f"Here is my answer.\n\n```json\n{json.dumps(answer)}\n```\n"


def run(*argv: str, stdin: str = "") -> tuple[int, str, str]:
    command = JudgeCommand(stdin=io.StringIO(stdin))
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err):
        args = build_parser([command]).parse_args(["judge", "ingest", *argv])
    status = execute(command, args, out, err)
    return status, out.getvalue(), err.getvalue()


class TestExtractingTheAnswer:
    def test_a_fenced_block_in_prose_is_read(self) -> None:
        assert extract_answer(reply("aaaa1111"))["sheet"] == "aaaa1111"

    def test_a_bare_object_is_read(self) -> None:
        text = json.dumps({"sheet": "x", "answers": {}, "summary": "s"})

        assert extract_answer(text)["sheet"] == "x"

    def test_an_object_in_prose_without_a_fence_is_read(self) -> None:
        text = 'Done. {"sheet": "x", "answers": {"Q1": {"result": "pass"}}, "summary": "s"} Bye.'

        assert extract_answer(text)["sheet"] == "x"

    def test_the_last_block_with_answers_wins(self) -> None:
        first = reply("aaaa1111", "first").replace("Here is", "Draft:")
        text = (
            first
            + '\nCorrected:\n```json\n{"sheet": "aaaa1111", "answers": {}, "summary": "last"}\n```'
        )

        assert extract_answer(text)["summary"] == "last"

    def test_a_braced_string_inside_the_answer_does_not_cut_it_short(self) -> None:
        answer = {"sheet": "x", "answers": {"Q1": {"evidence": "a } here"}}, "summary": "s"}

        found = extract_answer("text " + json.dumps(answer))

        assert found == answer

    @pytest.mark.parametrize("text", ["", "no json here", '{"sheet": "x"}', '```json\n{"a": \n```'])
    def test_text_with_no_answer_is_refused(self, text: str) -> None:
        with pytest.raises(Refusal, match="no JSON object with answers"):
            extract_answer(text)


class TestFilingIt:
    def test_the_answer_goes_to_the_slot_of_the_sheet_it_names(self, folder: Path) -> None:
        output = folder / "agent.txt"
        output.write_text(reply("bbbb2222"), encoding="utf-8")

        status, out, _ = run(str(folder), str(output))

        slot = folder / "shot-t2.answer.json"
        assert status == EXIT_OK
        assert json.loads(slot.read_text(encoding="utf-8"))["sheet"] == "bbbb2222"
        assert f"filed {slot}" in out

    def test_standard_input_is_read_for_a_dash(self, folder: Path) -> None:
        status, _, _ = run(str(folder), "-", stdin=reply("cccc3333"))

        assert status == EXIT_OK
        assert (folder / "pair-j1.answer.json").exists()

    def test_a_code_no_sheet_has_is_refused_and_files_nothing(self, folder: Path) -> None:
        status, _, err = run(str(folder), "-", stdin=reply("ffff9999"))

        assert status == EXIT_REFUSED
        assert "ffff9999" in err
        assert not list(folder.glob("*.answer.json"))

    def test_an_answer_without_a_code_is_refused(self, folder: Path) -> None:
        text = '{"answers": {"Q1": {"result": "pass"}}, "summary": "s"}'

        status, _, err = run(str(folder), "-", stdin=text)

        assert status == EXIT_REFUSED
        assert "names no sheet" in err

    def test_two_sheets_with_one_code_are_refused(self, folder: Path) -> None:
        (folder / "twin.txt").write_text(sheet_text("aaaa1111"), encoding="utf-8")

        status, _, err = run(str(folder), "-", stdin=reply("aaaa1111"))

        assert status == EXIT_REFUSED
        assert "scene-t1" in err
        assert "twin" in err

    def test_an_answer_already_filed_is_replaced_only_with_replace(self, folder: Path) -> None:
        slot = folder / "scene-t1.answer.json"
        slot.write_text("{}", encoding="utf-8")

        status, _, err = run(str(folder), "-", stdin=reply("aaaa1111"))
        assert (status, slot.read_text(encoding="utf-8")) == (EXIT_REFUSED, "{}")
        assert "--replace" in err

        status, _, _ = run(str(folder), "-", "--replace", stdin=reply("aaaa1111"))
        assert status == EXIT_OK
        assert json.loads(slot.read_text(encoding="utf-8"))["sheet"] == "aaaa1111"

    def test_a_folder_with_no_sheets_is_refused(self, tmp_path: Path) -> None:
        status, _, err = run(str(tmp_path), "-", stdin=reply("aaaa1111"))

        assert status == EXIT_REFUSED
        assert "no sheet" in err

    def test_several_outputs_are_filed_in_one_run(self, folder: Path) -> None:
        for number, code in enumerate(("aaaa1111", "bbbb2222")):
            (folder / f"out{number}.txt").write_text(reply(code), encoding="utf-8")

        status, out, _ = run(str(folder), str(folder / "out0.txt"), str(folder / "out1.txt"))

        assert status == EXIT_OK
        assert "1 of 3 sheets" not in out
        assert "2 of 3 sheets answered" in out


class TestTheWaves:
    def test_the_next_wave_lists_the_sheets_without_an_answer(self, folder: Path) -> None:
        (folder / "scene-t1.answer.json").write_text("{}", encoding="utf-8")

        status, out, _ = run(str(folder), "--json")

        assert status == EXIT_OK
        document = json.loads(out)
        assert document["answered"] == 1
        assert document["total"] == 3
        assert document["next_wave"] == ["pair-j1", "shot-t2"]

    def test_a_wave_holds_at_most_the_size_asked(self, folder: Path) -> None:
        _, out, _ = run(str(folder), "--wave", "2", "--json")

        document = json.loads(out)
        assert document["next_wave"] == ["pair-j1", "scene-t1"]
        assert document["waiting"] == ["shot-t2"]

    def test_the_default_wave_stays_under_the_agent_limit_of_about_twenty(self) -> None:
        assert 1 <= WAVE < 20

    def test_a_wave_size_below_one_is_refused(self, folder: Path) -> None:
        with pytest.raises(SystemExit):
            run(str(folder), "--wave", "0")

    def test_the_text_tells_when_every_sheet_is_answered(self, folder: Path) -> None:
        for sheet in folder.glob("*.txt"):
            sheet.with_suffix(".answer.json").write_text("{}", encoding="utf-8")

        _, out, _ = run(str(folder))

        assert "3 of 3 sheets answered" in out
        assert "record" in out
