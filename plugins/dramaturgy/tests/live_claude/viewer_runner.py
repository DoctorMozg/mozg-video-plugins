"""A viewer round end to end with the real agents: `claude -p` runs `drama-viewer` on each arm
folder and `viewer-keeper` on the grading sheet, dramakit writes the folders and reads the answers.
A viewer sees only its arm folder; the key and the package stay in the film folder above it."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dramakit.errors import DramaError
from dramakit.viewer_answer import load_answer
from live_claude.runner import PLUGIN_DIR, JudgeRun, JudgeRunError, parse_result, session_env
from live_claude.viewer_boards import BuiltBoard, run_viewer

LOG = logging.getLogger(__name__)

VIEWER = "dramaturgy:drama-viewer"
KEEPER = "dramaturgy:viewer-keeper"
RUN_TIMEOUT_S = 1200.0
WORKERS = 4
# No settings, MCP server or skill of the user's; Read alone, as the two agents declare.
ISOLATION_FLAGS = (
    "--restricted",
    "--strict-mcp-config",
    "--tools",
    "Read",
    "--disable-slash-commands",
    "--no-chrome",
    "--permission-prompts",
    "none",
    "--no-session-persistence",
    "--settings",
    '{"disableClaudeAiConnectors": true}',
)


@dataclass(frozen=True)
class RoundParams:
    narration_runs: int
    cap_usd: float
    model: str | None = None

    def __post_init__(self) -> None:
        if self.narration_runs < 1:
            raise ValueError(f"narration_runs must be 1 or more, got {self.narration_runs}")
        if not self.cap_usd > 0:
            raise ValueError(f"the cap must be above 0 dollars, got {self.cap_usd}")


@dataclass(frozen=True)
class Dispatch:
    arm: str
    part: str
    run: int

    @property
    def file(self) -> str:
        return f"{self.part}.run{self.run}.answer.json"

    def prompt(self, arm_folder: Path) -> str:
        return f"Arm folder: {arm_folder}\nPart: {self.part}\nArm: {self.arm}, run {self.run}\n"


@dataclass(frozen=True)
class RoundResult:
    report: dict[str, Any]
    runs: tuple[JudgeRun, ...]
    models: tuple[str, ...]
    redispatched: tuple[str, ...]


def dispatches(narration_runs: int) -> list[Dispatch]:
    """Run k of an arm opens, then probes: `narration_runs` narration runs, one full run."""
    plan = []
    for run in range(1, narration_runs + 1):
        plan += [Dispatch("narration", "open", run), Dispatch("narration", "probes", run)]
    plan += [Dispatch("full", "open", 1), Dispatch("full", "probes", 1)]
    return [*plan, Dispatch("control", "probes", 1)]


def extract_object(text: str) -> str:
    """The first `{` to the last `}`, as the answer reader takes it; no object, the text whole."""
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if 0 <= start < end else text


def run_agent(
    agent: str, prompt: str, cwd: Path, add_dirs: Sequence[Path], params: RoundParams
) -> tuple[JudgeRun, dict[str, Any]]:
    """One paid run of an agent; also the raw result object, for the model names."""
    claude = shutil.which("claude")
    if claude is None:
        raise JudgeRunError("claude is not on the PATH of this run")
    argv = [claude, "-p", prompt, "--plugin-dir", str(PLUGIN_DIR), "--agent", agent]
    argv += ["--output-format", "json", "--max-budget-usd", f"{params.cap_usd:g}"]
    if params.model is not None:
        argv += ["--model", params.model]
    argv += [*ISOLATION_FLAGS, "--add-dir", *(str(each) for each in add_dirs)]
    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT_S,
        cwd=cwd,
        env=session_env(),
        check=False,
    )
    try:
        run = parse_result(done.stdout)
    except JudgeRunError as error:
        raise JudgeRunError(f"{agent}: {error}; stderr: {done.stderr[-500:]}") from error
    if run.is_error:
        raise JudgeRunError(f"{agent} ended {run.subtype}: {run.answer[:300]}")
    LOG.info("%s: %d turns, %s", agent, run.turns, run.usage)
    return run, json.loads(done.stdout)


def _models(result: dict[str, Any]) -> list[str]:
    models = result.get("modelUsage")
    return sorted(models) if isinstance(models, dict) else []


class ViewerRound:
    """Runs the whole round on one built film: view, viewers, grade-sheet, keeper, gate."""

    def __init__(self, film: BuiltBoard, params: RoundParams) -> None:
        self.film = film
        self.params = params
        self.round = film.key.parent / "round"
        self.runs: list[JudgeRun] = []
        self.models: set[str] = set()
        self.redispatched: list[str] = []

    def run(self) -> RoundResult:
        run_viewer(
            "view",
            self.film.key,
            self.film.viewing,
            self.round,
            "--runs",
            str(self.params.narration_runs),
        )
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            list(pool.map(self._view, dispatches(self.params.narration_runs)))
        sheet = self.film.key.parent / "grading.md"
        run_viewer("grade-sheet", self.film.key, self.round, sheet)
        grades = self.film.key.parent / "grades.json"
        prompt = f"Mode: grade\nSheet: {sheet}\nKey: {self.film.key}\n"
        folder = self.film.key.parent
        self._ask(KEEPER, prompt, folder, grades, lambda: json.loads(grades.read_text("utf-8")))
        run_viewer("gate", self.film.key, self.round, grades)
        report = json.loads((self.round / "viewer.report.json").read_text(encoding="utf-8"))
        return RoundResult(
            report, tuple(self.runs), tuple(sorted(self.models)), tuple(self.redispatched)
        )

    def _view(self, item: Dispatch) -> None:
        folder = self.round / item.arm
        target = folder / item.file
        ids = self._ids(item.part)
        self._ask(
            VIEWER,
            item.prompt(folder),
            folder,
            target,
            lambda: load_answer(target, item.arm, item.part, ids),
        )

    def _ids(self, part: str) -> list[str]:
        key = json.loads(self.film.key.read_text(encoding="utf-8"))
        return [each["id"] for each in key["open" if part == "open" else "probes"]]

    def _ask(
        self, agent: str, prompt: str, folder: Path, target: Path, check: Callable[[], object]
    ) -> None:
        """Runs the agent and saves its object; a reply that fails `check` is asked once more."""
        for attempt in (1, 2):
            run, result = run_agent(agent, prompt, folder, [folder], self.params)
            self._note(run, result)
            target.write_text(extract_object(run.answer), encoding="utf-8")
            try:
                check()
                return
            except (DramaError, ValueError) as error:
                LOG.warning("%s reply %d of %s refused: %s", agent, attempt, target.name, error)
                self.redispatched.append(f"{agent} {target.name}: {error}")
        raise JudgeRunError(f"{agent} gave no usable {target.name} in two tries")

    def _note(self, run: JudgeRun, result: dict[str, Any]) -> None:
        self.runs.append(run)
        self.models.update(_models(result))
