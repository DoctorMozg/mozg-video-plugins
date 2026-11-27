"""The viewer round with the real agents on the synthetic board: hit rate of the planted lost lines
and false-alarm rate of the meanings that were never touched.

The offline tests run in `make check`. The marked test needs a signed-in `claude`, spends up to
DRAMA_VIEWER_CAP_USD a run and stays out of it: select it with `-m live_claude`. It takes
DRAMA_VIEWER_PLANTS (plants run beside the clean film, default 3), DRAMA_VIEWER_RUNS (narration
probe runs, default 3), DRAMA_VIEWER_MODEL (default: the session's) and DRAMA_VIEWER_OUT (a folder
for results.json).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from judge_scoring import score, wilson
from live_claude.viewer_boards import build_film as build
from live_claude.viewer_boards import (
    load_board,
    planted_outcomes,
    run_of,
    scoring_boards,
    verdicts,
)
from live_claude.viewer_runner import (
    Dispatch,
    RoundParams,
    ViewerRound,
    dispatches,
    extract_object,
)

DEFAULT_CAP_USD = 1.0


class TestTheDispatches:
    def test_each_run_opens_before_its_probes_and_the_control_has_no_open(self) -> None:
        plan = [(each.arm, each.part, each.run) for each in dispatches(2)]

        assert plan == [
            ("narration", "open", 1),
            ("narration", "probes", 1),
            ("narration", "open", 2),
            ("narration", "probes", 2),
            ("full", "open", 1),
            ("full", "probes", 1),
            ("control", "probes", 1),
        ]

    def test_the_prompt_names_the_folder_part_arm_and_run_and_nothing_else(self) -> None:
        prompt = Dispatch("narration", "open", 2).prompt(Path("/r/narration"))

        assert prompt.splitlines() == [
            "Arm folder: /r/narration",
            "Part: open",
            "Arm: narration, run 2",
        ]

    def test_the_answer_files_are_the_names_the_round_reader_looks_for(self) -> None:
        assert Dispatch("full", "open", 1).file == "open.run1.answer.json"
        assert Dispatch("narration", "open", 2).file == "open.run2.answer.json"
        assert Dispatch("narration", "probes", 3).file == "probes.run3.answer.json"

    def test_an_answer_in_a_fence_is_cut_to_its_object(self) -> None:
        assert extract_object('Here:\n```json\n{"a": 1}\n```') == '{"a": 1}'

    def test_a_reply_with_no_object_is_kept_so_the_gate_refuses_it(self) -> None:
        assert extract_object("cannot do that") == "cannot do that"

    def test_a_round_needs_at_least_one_narration_run(self) -> None:
        with pytest.raises(ValueError, match="narration_runs"):
            RoundParams(0, 1.0)


@pytest.mark.live_claude
def test_the_round_finds_the_planted_lost_lines(tmp_path: Path) -> None:
    board = load_board()
    count = int(os.environ.get("DRAMA_VIEWER_PLANTS", "3"))
    params = RoundParams(
        int(os.environ.get("DRAMA_VIEWER_RUNS", "3")),
        float(os.environ.get("DRAMA_VIEWER_CAP_USD", DEFAULT_CAP_USD)),
        os.environ.get("DRAMA_VIEWER_MODEL") or None,
    )
    films = [build(board, None, tmp_path)] + [
        build(board, each, tmp_path) for each in board.plants[:count]
    ]
    rounds = [(film.plant, ViewerRound(film, params).run()) for film in films]

    reports = [(plant, result.report) for plant, result in rounds]
    hits, trials, alarms, clean = planted_outcomes(reports)
    scored = score(
        scoring_boards(board),
        [run_of(None if plant is None else plant.board, report) for plant, report in reports],
    )
    spent = sum(each.usage.cost_usd for _, result in rounds for each in result.runs)
    results = {
        "models": sorted({name for _, result in rounds for name in result.models}),
        "films": len(films),
        "narration_runs": params.narration_runs,
        "hits": hits,
        "planted": trials,
        "hit_interval": wilson(hits, trials),
        "false_alarms": alarms,
        "untouched": clean,
        "false_alarm_interval": wilson(alarms, clean),
        "invented_alarms_vs_clean_film": [list(each) for each in scored.false_alarms],
        "verdicts": {
            "clean" if plant is None else plant.board: verdicts(report) for plant, report in reports
        },
        "redispatched": [each for _, result in rounds for each in result.redispatched],
        "dispatches": sum(len(result.runs) for _, result in rounds),
        "cost_usd": round(spent, 2),
    }
    out = Path(os.environ.get("DRAMA_VIEWER_OUT", str(tmp_path)))
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    assert trials == count
    assert clean > 0
