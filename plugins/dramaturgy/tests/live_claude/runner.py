"""One pass of a drama review end to end: dramakit writes the round, `claude -p` runs the plugin's
judge agent on it, the answer, turns and tokens come from the JSON it prints, and the gate reads."""

from __future__ import annotations

import json
import logging
import os
import pwd
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger(__name__)

PLUGIN_DIR = Path(__file__).resolve().parents[2]
DRAMAKIT = PLUGIN_DIR / "bin" / "dramakit"
AGENT = "dramaturgy:drama-judge"
JUDGE_BRIEF = PLUGIN_DIR / "skills" / "drama-review" / "references" / "judge-brief.md"
# Two judges with a rubric took 16 and 20 minutes on 2026-10-25; this leaves room above them.
RUN_TIMEOUT_S = 2400.0
# The nested session starts from these alone, so no variable of the session that runs the tests
# (CLAUDECODE, CLAUDE_CODE_*, ANTHROPIC_*) reaches it.
KEPT_ENVIRONMENT = ("PATH", "LANG", "LC_ALL", "TERM", "USER", "LOGNAME", "TMPDIR")
# The user's instructions, memory and connectors would reach the judge's context otherwise.
SESSION_ENVIRONMENT = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
}
# No settings file, no MCP server and no skill of the user's; Read and Grep only, as in the agent.
ISOLATION_FLAGS = (
    "--restricted",
    "--strict-mcp-config",
    "--tools",
    "Read,Grep",
    "--disable-slash-commands",
    "--no-chrome",
    "--permission-prompts",
    "none",
    "--no-session-persistence",
    "--settings",
    '{"disableClaudeAiConnectors": true}',
)


class JudgeRunError(RuntimeError):
    """The run printed no result that can be read; the message holds what it printed."""


@dataclass(frozen=True)
class JudgeRequest:
    round_folder: Path
    pass_name: str
    rubric: str
    cap_usd: float
    # None runs the session default, as drama-review starts its judges.
    model: str | None = None

    def __post_init__(self) -> None:
        if not self.round_folder.is_absolute():
            raise ValueError(f"the round folder must be absolute, got {self.round_folder}")
        if not self.cap_usd > 0:
            raise ValueError(f"the cap must be above 0 dollars, got {self.cap_usd}")


@dataclass(frozen=True)
class Round:
    """A package and the round folder of one of its passes, with the rule ids the pass judges."""

    package: Path
    folder: Path
    pass_name: str
    rules: tuple[str, ...]


@dataclass(frozen=True)
class Usage:
    """Tokens of a run: fresh input (cache writes included), cache reads, output, and the cost."""

    fresh: int
    cache_read: int
    output: int
    cost_usd: float


@dataclass(frozen=True)
class JudgeRun:
    answer: str
    usage: Usage
    turns: int
    subtype: str
    is_error: bool


def dramakit(*argv: str) -> tuple[int, str]:
    """The exit status and what dramakit printed; 1 is a result, a status above it is refused."""
    done = subprocess.run(
        [str(DRAMAKIT), *argv], capture_output=True, text=True, timeout=120, check=False
    )
    if done.returncode not in (0, 1):
        raise JudgeRunError(
            f"dramakit {' '.join(argv[:2])} exited {done.returncode}: {done.stderr}"
        )
    return done.returncode, done.stdout


def write_round(package: Path, folder: Path, pass_name: str) -> Round:
    """What drama-review writes before a judge starts: the view and the rules file of the pass."""
    plan = json.loads(dramakit("review", "plan", str(package), "--json")[1])
    found = [each["rules"] for each in plan["passes"] if each["name"] == pass_name]
    if not found:
        raise JudgeRunError(f"the plan of {package.name} has no pass {pass_name!r}")
    rules = tuple(found[0])
    dramakit("review", "view", str(package), str(folder))
    dramakit("review", "rules", ",".join(rules), str(folder / f"{pass_name}.rules.md"))
    return Round(package, folder, pass_name, rules)


def gate(found: Round) -> tuple[int, str]:
    """The gate on the saved answer of the pass; 1 means something was withdrawn or unjudged."""
    stem = found.folder / found.pass_name
    return dramakit(
        "review",
        "gate",
        str(found.package),
        ",".join(found.rules),
        f"{stem}.answer.json",
        f"{stem}.accepted.json",
    )


def judge_prompt(round_folder: Path, pass_name: str, rubric: str) -> str:
    """The four lines drama-review gives each judge, with absolute paths."""
    return (
        f"Read {JUDGE_BRIEF} and follow it.\n"
        f"Round folder: {round_folder}\n"
        f"Pass: {pass_name}\n"
        f"Rubric: {rubric}"
    )


def judge_argv(claude: Path, request: JudgeRequest) -> list[str]:
    """The command line of one run. The prompt comes first, so no list-valued flag can take it."""
    prompt = judge_prompt(request.round_folder, request.pass_name, request.rubric)
    argv = [str(claude), "-p", prompt, "--plugin-dir", str(PLUGIN_DIR), "--agent", AGENT]
    argv += ["--output-format", "json", "--max-budget-usd", f"{request.cap_usd:g}"]
    if request.model is not None:
        argv += ["--model", request.model]
    # Read reaches the brief in the plugin and the round folder; nothing else is added.
    return [*argv, *ISOLATION_FLAGS, "--add-dir", str(PLUGIN_DIR), str(request.round_folder)]


def _count(found: Mapping[str, object], key: str) -> int:
    value = found.get(key, 0)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise JudgeRunError(f"the result gives {key} as {value!r}, not a count of tokens")
    return value


def usage_of(result: Mapping[str, object]) -> Usage:
    """The tokens of every model the run used, summed; `usage` stands in where none is listed."""
    cost = result.get("total_cost_usd")
    if not isinstance(cost, (int, float)) or isinstance(cost, bool):
        raise JudgeRunError(f"the result gives no total_cost_usd, it has {cost!r}")
    models = result.get("modelUsage")
    if isinstance(models, dict) and models:
        rows = [row for row in models.values() if isinstance(row, dict)]
        return Usage(
            fresh=sum(
                _count(row, "inputTokens") + _count(row, "cacheCreationInputTokens") for row in rows
            ),
            cache_read=sum(_count(row, "cacheReadInputTokens") for row in rows),
            output=sum(_count(row, "outputTokens") for row in rows),
            cost_usd=float(cost),
        )
    usage = result.get("usage")
    if not isinstance(usage, dict):
        raise JudgeRunError("the result gives neither modelUsage nor usage")
    return Usage(
        fresh=_count(usage, "input_tokens") + _count(usage, "cache_creation_input_tokens"),
        cache_read=_count(usage, "cache_read_input_tokens"),
        output=_count(usage, "output_tokens"),
        cost_usd=float(cost),
    )


def parse_result(printed: str) -> JudgeRun:
    """The one JSON object `--output-format json` prints; anything else is refused with it shown."""
    try:
        result = json.loads(printed)
    except json.JSONDecodeError as error:
        raise JudgeRunError(f"the run printed no JSON: {printed[:300]!r}") from error
    if not isinstance(result, dict) or result.get("type") != "result":
        raise JudgeRunError(f"the run printed no result object: {printed[:300]!r}")
    answer = result.get("result")
    return JudgeRun(
        answer=answer if isinstance(answer, str) else "",
        usage=usage_of(result),
        turns=_count(result, "num_turns"),
        subtype=str(result.get("subtype", "")),
        is_error=result.get("is_error") is True,
    )


def real_home() -> Path:
    """The login home of the user, where `claude` keeps its sign-in."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def session_env(parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    environment = {name: source[name] for name in KEPT_ENVIRONMENT if name in source}
    environment["HOME"] = str(real_home())
    return {**environment, **SESSION_ENVIRONMENT}


def run_judge(request: JudgeRequest, timeout_s: float = RUN_TIMEOUT_S) -> JudgeRun:
    """One paid run of the judge on the round folder; the cap bounds what it may spend."""
    claude = shutil.which("claude")
    if claude is None:
        raise JudgeRunError("claude is not on the PATH of this run")
    argv = judge_argv(Path(claude), request)
    LOG.info("judge %s on %s, cap $%g", request.pass_name, request.round_folder, request.cap_usd)
    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        cwd=request.round_folder,
        env=session_env(),
        check=False,
    )
    try:
        run = parse_result(done.stdout)
    except JudgeRunError as error:
        raise JudgeRunError(
            f"{error}; exit {done.returncode}; stderr: {done.stderr[-500:]}"
        ) from error
    LOG.info("judge %s: %d turns, %s", request.pass_name, run.turns, run.usage)
    return run


def save_run(run: JudgeRun, request: JudgeRequest) -> Path:
    """Writes the answer where the gate reads it and the usage beside it; returns the answer."""
    folder, name = request.round_folder, request.pass_name
    answer = folder / f"{name}.answer.json"
    answer.write_text(run.answer, encoding="utf-8")
    record = {
        "pass": name,
        "model": request.model,
        "cap_usd": request.cap_usd,
        "turns": run.turns,
        "subtype": run.subtype,
        "is_error": run.is_error,
        "usage": vars(run.usage),
    }
    (folder / f"{name}.run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return answer
