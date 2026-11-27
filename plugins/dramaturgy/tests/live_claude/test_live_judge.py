"""The judge harness: the command line, the scrubbed environment and the parse of a recorded result
run offline; the one real run is marked `live_claude` and stays out of `make check`.

Select it with `-m live_claude`: it needs a signed-in `claude` and spends up to DRAMA_JUDGE_CAP_USD.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from live_claude.runner import (
    AGENT,
    JUDGE_BRIEF,
    PLUGIN_DIR,
    JudgeRequest,
    JudgeRunError,
    Round,
    gate,
    judge_argv,
    parse_result,
    run_judge,
    save_run,
    session_env,
)

# The result object of a Claude Code 2.1.311 session recorded on 2026-10-28 (haiku, two turns).
RECORDED = Path(__file__).with_name("recorded") / "result.json"


@pytest.fixture
def request_in(tmp_path: Path) -> JudgeRequest:
    return JudgeRequest(tmp_path / "round", "pacing", "no", 1.5)


class TestTheRecordedResult:
    def test_the_four_numbers_of_a_run(self) -> None:
        run = parse_result(RECORDED.read_text(encoding="utf-8"))
        assert (run.usage.fresh, run.usage.cache_read, run.usage.output) == (4 + 999, 5238, 68)
        assert run.usage.cost_usd == pytest.approx(0.00028658)
        assert (run.turns, run.subtype, run.is_error, run.answer) == (2, "success", False, "DONE")

    def test_without_model_rows_the_usage_block_stands_in(self) -> None:
        result = json.loads(RECORDED.read_text(encoding="utf-8"))
        del result["modelUsage"]
        usage = parse_result(json.dumps(result)).usage
        assert (usage.fresh, usage.cache_read, usage.output) == (1003, 5238, 68)

    @pytest.mark.parametrize(
        ("printed", "message"),
        [
            ("Error: not signed in", "printed no JSON"),
            ('{"type": "assistant"}', "no result object"),
            ('{"type": "result", "num_turns": 1}', "no total_cost_usd"),
            (
                '{"type": "result", "total_cost_usd": 0.1, "usage": {"output_tokens": -1}}',
                "output_tokens",
            ),
        ],
    )
    def test_a_result_that_cannot_be_read_is_refused(self, printed: str, message: str) -> None:
        with pytest.raises(JudgeRunError, match=message):
            parse_result(printed)


class TestTheCommandLine:
    def test_the_prompt_is_the_four_lines_and_comes_first(self, request_in: JudgeRequest) -> None:
        argv = judge_argv(Path("/usr/bin/claude"), request_in)
        assert argv[1:3] == ["-p", argv[2]]
        assert argv[2].splitlines() == [
            f"Read {JUDGE_BRIEF} and follow it.",
            f"Round folder: {request_in.round_folder}",
            "Pass: pacing",
            "Rubric: no",
        ]

    def test_the_agent_the_plugin_the_cap_and_the_folders(self, request_in: JudgeRequest) -> None:
        argv = judge_argv(Path("/usr/bin/claude"), request_in)
        after = {flag: argv[argv.index(flag) + 1] for flag in ("--agent", "--plugin-dir")}
        assert after == {"--agent": AGENT, "--plugin-dir": str(PLUGIN_DIR)}
        assert argv[argv.index("--output-format") + 1] == "json"
        assert argv[argv.index("--max-budget-usd") + 1] == "1.5"
        assert argv[argv.index("--tools") + 1] == "Read,Grep"
        assert argv[-3:] == ["--add-dir", str(PLUGIN_DIR), str(request_in.round_folder)]
        assert "--model" not in argv

    def test_a_named_model_is_passed(self, tmp_path: Path) -> None:
        argv = judge_argv(Path("claude"), JudgeRequest(tmp_path, "general", "yes", 2.0, "sonnet"))
        assert argv[argv.index("--model") + 1] == "sonnet"

    @pytest.mark.parametrize(
        ("folder", "cap", "message"),
        [(Path("round"), 1.0, "must be absolute"), (Path("/r"), 0.0, "above 0 dollars")],
    )
    def test_a_relative_folder_or_no_cap_is_refused(
        self, folder: Path, cap: float, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            JudgeRequest(folder, "general", "no", cap)

    def test_the_session_gets_none_of_the_callers_variables(self) -> None:
        parent = {"PATH": "/bin", "CLAUDECODE": "1", "ANTHROPIC_API_KEY": "k", "HOME": "/tmp/x"}
        environment = session_env(parent)
        assert environment["PATH"] == "/bin"
        assert not {"CLAUDECODE", "ANTHROPIC_API_KEY"} & set(environment)
        assert environment["HOME"] != "/tmp/x"
        assert environment["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"


class TestTheRoundWithoutAJudge:
    def test_the_round_holds_the_view_and_the_rules_and_the_gate_reads_an_answer(
        self, make_round: Callable[[str, str], Round]
    ) -> None:
        found = make_round("harbour-morning", "general")
        rules = (found.folder / "general.rules.md").read_text(encoding="utf-8")
        assert [line.split(" ")[0] for line in rules.splitlines() if line] == list(found.rules)
        assert (found.folder / "view.json").is_file()
        answer: dict[str, list[object]] = {"checked": [], "findings": []}
        (found.folder / "general.answer.json").write_text(json.dumps(answer), encoding="utf-8")
        status, report = gate(found)
        assert status == 1
        assert "unjudged" in report


@pytest.mark.live_claude
def test_one_pass_on_the_contract_example(
    make_round: Callable[[str, str], Round], cap_usd: float, judge_model: str | None
) -> None:
    found = make_round("harbour-morning", "general")
    request = JudgeRequest(found.folder, found.pass_name, "no", cap_usd, judge_model)
    run = run_judge(request)
    save_run(run, request)
    assert not run.is_error, f"the run ended {run.subtype}: {run.answer[:300]}"
    assert run.usage.output > 0
    assert run.usage.fresh + run.usage.cache_read > 0
    status, report = gate(found)
    assert status in (0, 1), report
    assert (found.folder / "general.accepted.json").is_file()
