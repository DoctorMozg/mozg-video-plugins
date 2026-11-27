"""The dramakit commands fenced in the skills: found, made runnable and replayed in a folder."""

from __future__ import annotations

import contextlib
import glob
import io
import re
import shlex
import shutil
import signal
import sys
import traceback
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import TextIO

from fixtures_package import CONTRACTS_DIR
from shipped_docs import run_shipped
from skill_docs import SKILLS_DIR

EXAMPLES = CONTRACTS_DIR / "production-package" / "examples"

# A command that hangs must not hang the suite.
TIMEOUT_S = 60
# The program's own words: 0 nothing failed, 1 a check failed, 2 and above could not run.
RAN = frozenset({0, 1})
COULD_NOT_RUN = 2

FILM = "HarbourMorning"
TASK = "2026_10_30_drama_review_harbour_morning"
PACKAGE_HOME = f"{FILM}/drama"
PACKAGE = f"{PACKAGE_HOME}/package.json"
ROUND = f".mz/task/{TASK}/r1"

# What a placeholder stands for in a command; their meanings are in tools/skill_rules.json.
EXAMPLE_VALUES: Mapping[str, str] = {
    "package": PACKAGE,
    "film": FILM,
    "task": TASK,
    "round": ROUND,
    "pass": "general",
    "stage": "story",
    "rule ids": "SCR-009,SCR-010",
    "all rules": "SCR-009,SCR-010",
    "profile": "seedance-2.5@1",
    "structure_template": "one-act@1",
    "file": "transcript.json",
    "n": "1",
    "series": "LastFerry",
    "episode": "3",
    "day": "9",
    "words": "Start it as drafted.",
    "draft": "draft.json",
}

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w-]*)\s*$")
_PLACEHOLDER = re.compile(r"<([A-Za-z_][A-Za-z0-9_. ]*)>")
# What the program prints starts like a command: `dramakit: ...`, `dramakit health: ...`.
_OUTPUT = re.compile(r"^dramakit(?: [\w-]+)*:")
_OPERATOR = re.compile(r"\|\||&&|[|;&]")
_PACKAGE_FOLDER = re.compile(r"([A-Z]\w*/drama)/")
_SHELL_FENCES = frozenset({"bash", "sh", "shell", "zsh", "console"})


@dataclass(frozen=True)
class Fence:
    """A fenced block of a skill document: its name, language and numbered lines."""

    name: str
    line: int
    language: str
    body: tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class Command:
    """One dramakit command of a fence, as written up to the pipe or `;` that ends it."""

    where: str
    written: str

    @property
    def skill(self) -> str:
        return self.where.split("/", 1)[0]


@dataclass(frozen=True)
class MakeDir:
    """A `mkdir -p` of a fence, for a later command of the same fence to write into."""

    where: str
    folders: tuple[str, ...]


Step = Command | MakeDir


@dataclass(frozen=True)
class Invocation:
    """What the shell would hand to dramakit: its arguments and where its output goes."""

    arguments: tuple[str, ...]
    redirect: tuple[str, bool] | None = None


@dataclass(frozen=True)
class Ran:
    """What one run of the program left: its exit status and what it wrote to each stream."""

    status: int
    out: str
    err: str


@dataclass(frozen=True)
class Outcome:
    """What a replayed command did: its exit status and the last line it said on stderr."""

    command: Command
    status: int
    said: str = ""
    crashed: bool = False

    @property
    def ran(self) -> bool:
        return self.status in RAN and not self.crashed


def fences(path: Path, name: str) -> Iterator[Fence]:
    """The fenced blocks of a markdown file; one that is never closed raises."""
    opened: tuple[str, str, int, list[tuple[int, str]]] | None = None
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        match = _FENCE.match(text)
        if opened is None:
            if match:
                opened = (match.group(1), match.group(2), number, [])
        elif match and not match.group(2) and match.group(1).startswith(opened[0]):
            yield Fence(name, opened[2], opened[1], tuple(opened[3]))
            opened = None
        else:
            opened[3].append((number, text))
    if opened is not None:
        raise ValueError(f"{name}: the fence opened at line {opened[2]} is never closed")


def skill_fences() -> list[Fence]:
    return [
        fence
        for path in sorted(SKILLS_DIR.rglob("*.md"))
        for fence in fences(path, str(path.relative_to(SKILLS_DIR)))
    ]


def commands_of(fence: Fence) -> list[Step]:
    """The dramakit commands of a fence, with the `mkdir -p` lines that make their folders.

    A shell fence holds commands on every line. Any other fence holds those that follow a
    `$ ` prompt and the bare lines that start with `dramakit` and read as a command, not as
    output or as a flow with an arrow.
    """
    steps: list[Step] = []
    for number, text in fence.body:
        line = text.strip()
        prompted = line.startswith("$ ")
        line = line[2:].strip() if prompted else line
        if not (fence.language in _SHELL_FENCES or prompted or line.startswith("dramakit ")):
            continue
        where = f"{fence.name}:{number}"
        for follows, statement in _statements(line):
            step = _step(statement, follows, where)
            if step is not None:
                steps.append(step)
    return steps


def _statements(line: str) -> Iterator[tuple[str, str]]:
    """The statements of a shell line, each with the operator that came before it."""
    follows, start = "", 0
    for operator in _OPERATOR.finditer(_unquoted(line)):
        yield follows, line[start : operator.start()].strip()
        follows, start = operator.group(0), operator.end()
    yield follows, line[start:].strip()


def _unquoted(text: str) -> str:
    """The text with what lies between quotes blanked, so that an operator there is not found."""
    quote = ""
    kept: list[str] = []
    for char in text:
        if quote:
            kept.append(" ")
            quote = "" if char == quote else quote
        else:
            quote = char if char in "'\"" else ""
            kept.append(" " if quote else char)
    return "".join(kept)


def _step(statement: str, follows: str, where: str) -> Step | None:
    if statement.startswith("mkdir -p "):
        return MakeDir(where, tuple(shlex.split(statement)[2:]))
    if not statement.startswith("dramakit ") or _OUTPUT.match(statement) or " -> " in statement:
        return None
    if follows == "|":
        raise ValueError(f"{where}: a dramakit command fed by a pipe cannot be replayed")
    return Command(where, " ".join(statement.split()))


def placeholders_of(written: str) -> list[str]:
    return _PLACEHOLDER.findall(written)


def substituted(written: str) -> str:
    """The text with each placeholder replaced by its example value; an unknown one raises."""
    unknown = [name for name in placeholders_of(written) if name not in EXAMPLE_VALUES]
    if unknown:
        raise ValueError(f"no example value for the placeholder <{unknown[0]}>")
    return _PLACEHOLDER.sub(lambda match: EXAMPLE_VALUES[match.group(1)], written)


def invocation_of(written: str, folder: Path) -> Invocation:
    """What the shell would pass on: quotes taken off, globs expanded in the folder and an output
    redirect told apart. An input redirect, which a replay cannot give, raises.
    """
    tokens = shlex.split(substituted(written))[1:]
    if "<" in tokens or "<<" in tokens:
        raise ValueError("an input redirect cannot be replayed")
    redirect = None
    for operator in (">>", ">"):
        if operator in tokens:
            index = tokens.index(operator)
            if index + 1 == len(tokens):
                raise ValueError(f"the redirect {operator} names no file")
            redirect = (tokens[index + 1], operator == ">>")
            tokens = tokens[:index]
            break
    expanded: list[str] = []
    for token in tokens:
        found = sorted(glob.glob(token, root_dir=folder)) if "*" in token else []
        expanded.extend(found or [token])
    return Invocation(tuple(expanded), redirect)


def prepare_folder(folder: Path, named: Iterable[str]) -> None:
    """Sets up what the skills take as given: the example where the package of each film is kept,
    its script beside it and the run folder with its first review round.
    """
    for home in sorted({PACKAGE_HOME, *named}):
        target = folder / home
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy(EXAMPLES / "harbour-morning.json", target / "package.json")
        shutil.copy(EXAMPLES / "harbour-morning.fountain", target / "harbour-morning.fountain")
    (folder / ROUND).mkdir(parents=True, exist_ok=True)


class _OutOfTime(BaseException):
    """Raised by the alarm; not an Exception, so no handler in dramakit takes it for its own."""


def run_dramakit(arguments: Sequence[str], folder: Path) -> Ran:
    """Runs dramakit in this process as a shell in the folder would: no input, both streams caught,
    stopped after TIMEOUT_S. Only the dramakit program is ever run here.
    """
    out, err = io.StringIO(), io.StringIO()
    try:
        with (
            contextlib.chdir(folder),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            _no_input(),
            _time_limit(TIMEOUT_S),
        ):
            status = run_shipped(arguments, out, err)
    except SystemExit as stop:
        # argparse ends a usage error and --help this way.
        status = _exit_status(stop.code)
    except _OutOfTime:
        return Ran(COULD_NOT_RUN, out.getvalue(), f"did not end within {TIMEOUT_S} s")
    except Exception:
        # What the interpreter does with an error nothing caught: the traceback, then exit 1.
        err.write(traceback.format_exc())
        status = 1
    return Ran(status, out.getvalue(), err.getvalue())


def _exit_status(code: str | int | None) -> int:
    """The status the interpreter gives for a SystemExit code."""
    if code is None:
        return 0
    return code if isinstance(code, int) else 1


@contextlib.contextmanager
def _no_input() -> Iterator[None]:
    """An empty stdin, as `< /dev/null` gives a command."""
    kept = sys.stdin
    sys.stdin = io.StringIO()
    try:
        yield
    finally:
        sys.stdin = kept


@contextlib.contextmanager
def _time_limit(seconds: float) -> Iterator[None]:
    """Raises _OutOfTime in the run once `seconds` pass; the alarm works in the main thread only."""

    def expire(signum: int, frame: FrameType | None) -> None:
        raise _OutOfTime

    kept = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, kept)


def replay_fence(steps: Sequence[Step], folder: Path) -> list[Outcome]:
    """Runs the steps of one fence in order, in a folder of its own, and notes each outcome."""
    commands = [step for step in steps if isinstance(step, Command)]
    named = [home for each in commands for home in _PACKAGE_FOLDER.findall(each.written)]
    prepare_folder(folder, named)
    outcomes: list[Outcome] = []
    for step in steps:
        if isinstance(step, MakeDir):
            _make_folders(step, folder)
        else:
            outcomes.append(_replay_command(step, folder))
    return outcomes


def _make_folders(step: MakeDir, folder: Path) -> None:
    for target in step.folders:
        try:
            (folder / substituted(target)).mkdir(parents=True, exist_ok=True)
        except ValueError as error:
            raise ValueError(f"{step.where}: {error}") from error


def _replay_command(command: Command, folder: Path) -> Outcome:
    try:
        invocation = invocation_of(command.written, folder)
        sink = _opened(invocation.redirect, folder)
    except (ValueError, OSError) as error:
        return Outcome(command, COULD_NOT_RUN, str(error))
    with sink:
        ran = run_dramakit(invocation.arguments, folder)
        sink.write(ran.out)
    said = ran.err.strip().splitlines()[-1:] or [""]
    crashed = "Traceback (most recent call last)" in ran.err
    return Outcome(command, ran.status, said[0], crashed)


def _opened(redirect: tuple[str, bool] | None, folder: Path) -> TextIO:
    """Where the output goes. The shell opens the file before it starts the command, so a
    folder that is not there stops the command from running at all.
    """
    if redirect is None:
        return io.StringIO()
    name, append = redirect
    return (folder / name).open("a" if append else "w", encoding="utf-8")


def unaccounted(outcomes: Iterable[Outcome], skipped: Mapping[str, str]) -> list[str]:
    """The commands that neither ran nor are skipped on purpose, each with what happened."""
    return [
        f"{each.command.where}: {each.command.written} -> exit {each.status}: {each.said}"
        for each in outcomes
        if not each.ran and each.command.written not in skipped
    ]


def replay_all(parent: Path) -> list[Outcome]:
    """Replays every fence that holds a dramakit command, one after another: each runs from its own
    folder, and the working folder belongs to the whole process.
    """
    plan = [commands_of(fence) for fence in skill_fences()]
    todo = [steps for steps in plan if any(isinstance(step, Command) for step in steps)]
    return [
        outcome
        for number, steps in enumerate(todo)
        for outcome in replay_fence(steps, parent / f"fence-{number:03d}")
    ]
