"""What a parsed command runs: wrappers peeled off, interpreter arguments split apart."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from dvrkit.shell_parse import SimpleCommand, Word, is_assignment

Interpreter = Literal["python", "shell", "fuscript"]

MAX_WRAPPERS = 8
SCRIPT_SUFFIXES = (".lua", ".py")

_KEYWORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"})
_PYTHON_NAME = re.compile(r"(?:python|pypy|ipython)[0-9.]*|ResolvePython")
_SHELL_NAMES = frozenset({"bash", "sh", "zsh", "dash", "ksh", "ash"})
_PYTHON_LONG_VALUES = frozenset({"--check-hash-based-pycs"})
_SHELL_VALUES = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})


@dataclass(frozen=True)
class _Wrapper:
    """A command that runs another one; `values` are its options that take a word."""

    values: frozenset[str] = frozenset()
    positionals: int = 0
    stdin_args: bool = False


_WRAPPERS: dict[str, _Wrapper] = {
    "sudo": _Wrapper(
        frozenset(
            {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-r", "-t"}
            | {"--user", "--group", "--host", "--prompt", "--close-from", "--chdir"}
            | {"--chroot", "--command-timeout", "--role", "--type"}
        )
    ),
    "doas": _Wrapper(frozenset({"-u", "-C"})),
    "env": _Wrapper(frozenset({"-u", "-C", "--unset", "--chdir"})),
    "nohup": _Wrapper(),
    "setsid": _Wrapper(),
    "exec": _Wrapper(frozenset({"-a"})),
    "command": _Wrapper(),
    "builtin": _Wrapper(),
    "time": _Wrapper(frozenset({"-f", "-o", "--format", "--output"})),
    "timeout": _Wrapper(frozenset({"-s", "-k", "--signal", "--kill-after"}), positionals=1),
    "nice": _Wrapper(frozenset({"-n", "--adjustment"})),
    "ionice": _Wrapper(frozenset({"-c", "-n", "--class", "--classdata"})),
    "stdbuf": _Wrapper(frozenset({"-i", "-o", "-e", "--input", "--output", "--error"})),
    "unbuffer": _Wrapper(),
    "flock": _Wrapper(frozenset({"-w", "-E", "--timeout", "--conflict-exit-code"}), positionals=1),
    "xargs": _Wrapper(
        frozenset({"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s"})
        | frozenset({"--arg-file", "--delimiter", "--eof", "--replace", "--max-lines"})
        | frozenset({"--max-args", "--max-procs", "--max-chars"}),
        stdin_args=True,
    ),
}

_UV_VALUES = frozenset(
    {"--with", "--with-editable", "--with-requirements", "--env-file", "--extra", "--group"}
    | {"--only-group", "--package", "--python", "-p", "--project", "--directory", "--index"}
    | {"--default-index", "--index-url", "-i", "--extra-index-url", "--find-links", "-f"}
    | {"--config-file", "--cache-dir", "--color", "--refresh-package", "--reinstall-package"}
    | {"--upgrade-package", "-P", "--exclude-newer", "--resolution", "--prerelease"}
    | {"--keyring-provider", "--index-strategy", "--link-mode", "--config-setting", "-C"}
    | {"--no-binary-package", "--no-build-package"}
)
_CONDA_VALUES = frozenset({"-n", "--name", "-p", "--prefix", "--cwd"})

# Tools that start another program after a subcommand: name -> (subcommand, option values).
_RUNNERS: dict[str, tuple[str, frozenset[str]]] = {
    "uv": ("run", _UV_VALUES),
    "poetry": ("run", frozenset()),
    "pipenv": ("run", frozenset()),
    "pdm": ("run", frozenset()),
    "hatch": ("run", frozenset()),
    "rye": ("run", frozenset()),
    "pyenv": ("exec", frozenset()),
    "conda": ("run", _CONDA_VALUES),
    "mamba": ("run", _CONDA_VALUES),
    "micromamba": ("run", _CONDA_VALUES),
}


@dataclass(frozen=True)
class Invocation:
    """The program a command runs once assignments, keywords and wrappers are peeled off."""

    program: str
    executable: Word
    args: tuple[Word, ...]
    command: SimpleCommand
    wrappers: tuple[str, ...] = ()
    piped_args: bool = False

    @property
    def interpreter(self) -> Interpreter | None:
        """Which interpreter family this program belongs to; `x.py` counts as Python."""
        if self.executable.dynamic:
            return None
        if _PYTHON_NAME.fullmatch(self.program) or self.program.endswith(".py"):
            return "python"
        if self.program in _SHELL_NAMES:
            return "shell"
        return "fuscript" if self.program == "fuscript" else None


@dataclass(frozen=True)
class PythonRun:
    """What a Python command runs: inline `code`, a `module`, a `script` file, or stdin."""

    code: Word | None = None
    module: Word | None = None
    script: Word | None = None
    stdin: bool = False


@dataclass(frozen=True)
class ShellRun:
    """What a shell command runs: a `command` string, a `script` file, or stdin."""

    command: Word | None = None
    script: Word | None = None
    stdin: bool = False


@dataclass(frozen=True)
class FuscriptRun:
    """What `fuscript` runs; its options are unverified, so every script-like word counts."""

    language: str = "lua"
    code: tuple[Word, ...] = ()
    files: tuple[Word, ...] = ()
    stdin: bool = False


def basename(text: str) -> str:
    return text.rsplit("/", 1)[-1]


def invocation(command: SimpleCommand) -> Invocation | None:
    """Peel off assignments, keywords and wrappers; None if nothing is executed."""
    rest = _bare(command.words)
    wrappers: list[str] = []
    piped = False
    while rest and len(wrappers) < MAX_WRAPPERS:
        head = rest[0]
        name = "" if head.dynamic else basename(head.text)
        if name == "command" and _is_lookup(rest[1:]):
            return None
        peeled = _peel(name, rest)
        if peeled is None:
            break
        rest, stdin_args = peeled
        rest = _bare(rest)
        wrappers.append(name)
        piped = piped or stdin_args
    if not rest:
        return None
    head = rest[0]
    program = "" if head.dynamic else basename(head.text)
    return Invocation(program, head, tuple(rest[1:]), command, tuple(wrappers), piped)


def _bare(words: Sequence[Word]) -> list[Word]:
    """Drop leading assignments and shell keywords (`do`, `then`, `!`, ...)."""
    rest = list(words)
    while rest and (is_assignment(rest[0]) or (not rest[0].dynamic and rest[0].text in _KEYWORDS)):
        rest.pop(0)
    return rest


def _is_lookup(args: Sequence[Word]) -> bool:
    """`command -v name` only looks a program up."""
    flags = [arg.text for arg in args if arg.text.startswith("-") and arg.text != "--"]
    return any(flag in ("-v", "-V") for flag in flags)


def _peel(name: str, rest: list[Word]) -> tuple[list[Word], bool] | None:
    """The words after a wrapper (and its options), or None if `name` is not a wrapper."""
    wrapper = _WRAPPERS.get(name)
    if wrapper is not None:
        index = 1 + _skip_options(rest[1:], wrapper.values)
        return rest[index + wrapper.positionals :], wrapper.stdin_args
    runner = _RUNNERS.get(name)
    if runner is not None and len(rest) > 1 and rest[1].text == runner[0]:
        return rest[2 + _skip_options(rest[2:], runner[1]) :], False
    return None


def _skip_options(args: Sequence[Word], values: Collection[str]) -> int:
    """Number of leading words that are options, their values, or `--`."""
    index = 0
    while index < len(args):
        text = args[index].text
        if text == "--":
            return index + 1
        if len(text) < 2 or not text.startswith("-"):
            return index
        index += 2 if text in values else 1
    return index


def python_run(inv: Invocation) -> PythonRun:
    """Split `python [options] [-c code | -m module | script | -] [args]`."""
    if inv.program.endswith(".py"):
        return PythonRun(script=inv.executable)
    args, index = inv.args, 0
    while index < len(args):
        text = args[index].text
        if text == "--":
            index += 1
            break
        if len(text) < 2 or not text.startswith("-"):
            break
        if text.startswith("--"):
            index += 2 if text in _PYTHON_LONG_VALUES else 1
            continue
        flag, value, used = _python_cluster(args, index)
        if flag == "c":
            return PythonRun(code=value)
        if flag == "m":
            return PythonRun(module=value)
        index += used
    script = args[index] if index < len(args) else None
    if script is None or script.text == "-":
        return PythonRun(stdin=True)
    return PythonRun(script=script)


def _python_cluster(args: Sequence[Word], index: int) -> tuple[str, Word | None, int]:
    """Read a short-option cluster like `-uBc`: (flag that took a value, its value, words used)."""
    text = args[index].text
    for position, flag in enumerate(text[1:], start=1):
        if flag not in "cmWX":
            continue
        attached = text[position + 1 :]
        if attached:
            return flag, Word(attached, attached), 1
        following = args[index + 1] if index + 1 < len(args) else None
        return flag, following, 2
    return "", None, 1


def shell_run(inv: Invocation) -> ShellRun:
    """Split `sh [options] [-c command | script] [args]`."""
    args, index, wants_command, reads_stdin = inv.args, 0, False, False
    while index < len(args):
        text = args[index].text
        if text == "--":
            index += 1
            break
        if len(text) < 2 or text[0] not in "-+":
            break
        if text.startswith("--"):
            index += 2 if text in _SHELL_VALUES else 1
            continue
        wants_command = wants_command or (text[0] == "-" and "c" in text[1:])
        reads_stdin = reads_stdin or (text[0] == "-" and "s" in text[1:])
        index += 2 if text in _SHELL_VALUES else 1
    word = args[index] if index < len(args) else None
    if wants_command:
        return ShellRun(command=word)
    if word is None or reads_stdin:
        return ShellRun(stdin=True)
    return ShellRun(script=word)


def fuscript_run(inv: Invocation) -> FuscriptRun:
    """Collect what `fuscript` could run: inline code, the first file and later script files."""
    args, language = inv.args, "lua"
    code: list[Word] = []
    files: list[Word] = []
    index = 0
    while index < len(args):
        word = args[index]
        if word.text == "-l" and index + 1 < len(args):
            language = args[index + 1].text.lower()
            index += 2
        elif word.text in ("-x", "-e", "-c") and index + 1 < len(args):
            code.append(args[index + 1])
            index += 2
        else:
            is_file = not word.text.startswith("-") and (
                not files or word.text.endswith(SCRIPT_SUFFIXES)
            )
            if is_file:
                files.append(word)
            index += 1
    return FuscriptRun(language, tuple(code), tuple(files), stdin=not code and not files)
