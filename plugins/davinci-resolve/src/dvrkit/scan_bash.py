"""Bash guard scanner: rules G10-G12, plus the Python and Lua programs a command would run."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dvrkit.guard_types import Finding, ScanError
from dvrkit.shell_commands import (
    Invocation,
    basename,
    fuscript_run,
    invocation,
    python_run,
    shell_run,
)
from dvrkit.shell_output import echo_text, printf_text
from dvrkit.shell_parse import SimpleCommand, Word, is_assignment, parse_shell, unquote

Language = Literal["python", "lua"]
ProcessLookup = Callable[[int], str | None]
Stages = dict[int, list[SimpleCommand]]

MAX_SHELL_DEPTH = 4

_KILLERS = frozenset({"kill", "pkill", "killall", "skill"})
_RESOLVE_PROGRAMS = frozenset({"resolve", "fuscript"})
_DESKTOP_LAUNCHERS = frozenset({"gtk-launch", "xdg-open", "dex", "gio"})
# pkill and killall match their pattern against the process name or, with -f, the command line.
_PROCESS_NAMES = (
    "resolve",
    "fuscript",
    "/opt/resolve/bin/resolve",
    "/opt/resolve/libs/Fusion/fuscript",
)
_MENTION = re.compile(r"(?<![A-Za-z0-9_])(?:resolve|fuscript)(?![A-Za-z0-9_])", re.IGNORECASE)
_LICENSE_FLAG = re.compile(r"--?(?:activate|deactivate|fastmode)(?:=.*)?", re.IGNORECASE)
_KILL_VALUE_OPTIONS = frozenset({"-s", "-n", "-q", "--signal"})
_DECLARATIONS = frozenset({"export", "declare", "typeset", "readonly", "local"})
_HEREDOCS = frozenset({"<<", "<<-", "<<<"})
_WRITES = frozenset({">", ">>", ">|", "&>", "&>>"})
_APPENDS = frozenset({">>", "&>>"})
_ESCAPING_SHELLS = frozenset({"zsh", "sh", "dash", "ksh"})


@dataclass(frozen=True)
class ScriptRef:
    """A program the command would run: inline `text`, a file `path` or a Python `module`."""

    language: Language
    line: int
    text: str | None = None
    path: str | None = None
    module: str | None = None
    base: str | None = None


@dataclass(frozen=True)
class BashScan:
    findings: tuple[Finding, ...] = ()
    scripts: tuple[ScriptRef, ...] = ()

    @property
    def relevant(self) -> bool:
        return bool(self.findings or self.scripts)


def proc_command_line(pid: int) -> str | None:
    """The command line of a running process, or None if it is gone or unreadable."""
    try:
        raw = Path("/proc", str(pid), "cmdline").read_bytes()
    except OSError:
        return None
    return raw.replace(b"\0", b" ").decode(errors="replace").strip() or None


def mentions_resolve(text: str) -> bool:
    """True when the text names Resolve or fuscript, also through quotes or `[r]esolve`."""
    return bool(_MENTION.search(re.sub(r"[\[\]\\'\"]", "", text)))


def matches_process(pattern: str) -> bool:
    """True when a pkill or killall pattern, read as a regex, would hit Resolve or fuscript."""
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error:
        return mentions_resolve(pattern)
    return any(compiled.search(name) for name in _PROCESS_NAMES)


def is_resolve_command_line(command_line: str) -> bool:
    return basename(command_line.split(" ", 1)[0]).lower() in _RESOLVE_PROGRAMS


def _inner_text(word: Word) -> str:
    """The text an inner shell receives; unknown expansions stay in it for that shell to read."""
    return unquote(word.raw) if word.dynamic else word.text


class BashScanner:
    """Reads one Bash command and reports kill, launch and license-flag rules plus its programs."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        shell: str = "bash",
        process_command: ProcessLookup = proc_command_line,
    ) -> None:
        self._env = dict(env) if env is not None else {"HOME": str(Path.home())}
        self._escapes = basename(shell) in _ESCAPING_SHELLS
        self._process_command = process_command

    def scan(self, command: str, *, cwd: str | None = None) -> BashScan:
        if not isinstance(command, str):
            raise TypeError(f"command must be str, got {type(command).__name__}")
        walk = _Walk(self._env, self._escapes, self._process_command, cwd)
        walk.run(command, line=None, depth=0, feeds_resolve=False)
        return walk.result()


class _Walk:
    """One scan. Commands are visited in order, so a write or `cd` is seen before its use."""

    def __init__(
        self,
        env: Mapping[str, str],
        escapes: bool,
        process_command: ProcessLookup,
        cwd: str | None,
    ) -> None:
        self.env, self.escapes, self.process_command = env, escapes, process_command
        self.cwd = cwd or ""
        self.findings: list[Finding] = []
        self.scripts: list[ScriptRef] = []
        self.written: dict[str, str] = {}
        self.partial: set[str] = set()
        self.anonymous: list[str] = []
        self.tainted: set[str] = set()

    def result(self) -> BashScan:
        unique = {(f.rule, f.line, f.message): f for f in self.findings}
        ordered = sorted(unique.values(), key=lambda f: (f.line or 0, f.rule, f.message))
        return BashScan(tuple(ordered), tuple(dict.fromkeys(self.scripts)))

    def run(self, text: str, *, line: int | None, depth: int, feeds_resolve: bool) -> None:
        stages: Stages = defaultdict(list)
        for command in parse_shell(text, self.env).commands:
            self._visit(command, line or command.line, depth, feeds_resolve, stages)

    def _visit(
        self, command: SimpleCommand, line: int, depth: int, feeds_resolve: bool, stages: Stages
    ) -> None:
        earlier = stages[command.pipeline]
        self._taint(command)
        inv = invocation(command)
        if inv is not None:
            feeds = feeds_resolve or (inv.piped_args and self._mentions_in(earlier))
            self._dispatch(inv, line, depth, feeds, earlier)
            self._remember_writes(command, inv, earlier)
        earlier.append(command)

    def _dispatch(
        self,
        inv: Invocation,
        line: int,
        depth: int,
        feeds_resolve: bool,
        earlier: list[SimpleCommand],
    ) -> None:
        program = inv.program
        if program in _KILLERS:
            self._kill(inv, line, feeds_resolve)
        elif program in _RESOLVE_PROGRAMS:
            self._launch(inv, line)
            if program == "fuscript":
                self._fuscript(inv, line, earlier)
        elif program in _DESKTOP_LAUNCHERS:
            self._desktop_launch(inv, line)
        elif program == "cd":
            self._cd(inv)
        elif program == "read":
            self._read(inv, earlier)
        elif program == "eval":
            self._eval(inv, line, depth, feeds_resolve)
        elif program in (".", "source"):
            self._source(inv, line, depth, feeds_resolve)
        elif inv.interpreter == "python":
            self._python(inv, line, earlier)
        elif inv.interpreter == "shell":
            self._shell(inv, line, depth, feeds_resolve, earlier)

    # --- G10, G11, G12 -------------------------------------------------------------------------

    def _kill(self, inv: Invocation, line: int, feeds_resolve: bool) -> None:
        if feeds_resolve or self._aimed_at_resolve(inv):
            message = (
                f"{inv.program} is aimed at DaVinci Resolve or fuscript; "
                "killing it loses unsaved work, so ask the user to close it"
            )
            self.findings.append(Finding("G10", "deny", message, line))

    def _aimed_at_resolve(self, inv: Invocation) -> bool:
        # Only `kill` has options whose value is a signal; pkill and killall take every name.
        value_options = _KILL_VALUE_OPTIONS if inv.program == "kill" else frozenset[str]()
        skip_value = False
        for word in inv.args:
            if skip_value:
                skip_value = False
            elif word.text in value_options:
                skip_value = True
            elif word.text.startswith("-") and not word.dynamic:
                continue
            elif self._hits_process(inv.program, word):
                return True
        return False

    def _hits_process(self, program: str, word: Word) -> bool:
        """A word whose value is unknown counts if it comes from a command that names Resolve."""
        if word.dynamic:
            return self._names_resolve(word)
        if program == "kill":
            return word.text.isdigit() and self._is_resolve_pid(int(word.text))
        return matches_process(word.text)

    def _is_resolve_pid(self, pid: int) -> bool:
        command_line = self.process_command(pid)
        return command_line is not None and is_resolve_command_line(command_line)

    def _launch(self, inv: Invocation, line: int) -> None:
        if inv.program == "resolve":
            message = (
                "this starts DaVinci Resolve; allow it only after a crash "
                "(dvr-doctor recover is the sanctioned way)"
            )
            self.findings.append(Finding("G11", "ask", message, line))
        for word in inv.args:
            if _LICENSE_FLAG.fullmatch(word.text):
                message = (
                    f"{inv.program} {word.text} changes the license state; ask the user to do it"
                )
                self.findings.append(Finding("G12", "deny", message, line))

    def _desktop_launch(self, inv: Invocation, line: int) -> None:
        if any(mentions_resolve(word.raw) for word in inv.args):
            message = "this starts DaVinci Resolve through its launcher; ask the user to open it"
            self.findings.append(Finding("G11", "ask", message, line))

    # --- what feeds a kill ---------------------------------------------------------------------

    def _taint(self, command: SimpleCommand) -> None:
        """Remember variables filled from commands that name Resolve (`PID=$(pidof resolve)`)."""
        words = list(command.words)
        if len(words) > 3 and words[0].text == "for" and words[2].text == "in":
            if any(self._names_resolve(word) for word in words[3:]):
                self.tainted.add(words[1].text)
            return
        if words and words[0].text in _DECLARATIONS:
            words = words[1:]
        if not words or not all(is_assignment(word) for word in words):
            return
        for word in words:
            name = word.text.split("=", 1)[0].rstrip("+")
            if self._names_resolve(word):
                self.tainted.add(name)
            else:
                self.tainted.discard(name)

    def _read(self, inv: Invocation, earlier: list[SimpleCommand]) -> None:
        """`pgrep resolve | while read pid` and `read pid <<< $(pgrep resolve)` fill `$pid`."""
        fed = [r.target for r in inv.command.redirects if r.operator in ("<", "<<<")]
        if self._mentions_in(earlier) or any(self._names_resolve(word) for word in fed):
            self.tainted.update(w.text for w in inv.args if not w.text.startswith("-"))

    def _names_resolve(self, word: Word) -> bool:
        if mentions_resolve(word.raw):
            return True
        return any(
            re.search(r"\$\{?" + re.escape(name) + r"(?![A-Za-z0-9_])", word.raw)
            for name in self.tainted
        )

    def _mentions_in(self, commands: list[SimpleCommand]) -> bool:
        return any(self._names_resolve(word) for command in commands for word in command.words)

    # --- working directory and files written by the command itself -----------------------------

    def _cd(self, inv: Invocation) -> None:
        # `-` alone means the previous directory; longer dashed words are options (`-P`, `--`).
        targets = [w for w in inv.args if w.dynamic or w.text == "-" or not w.text.startswith("-")]
        if not targets:
            self.cwd = self.env.get("HOME", "")
        elif targets[0].dynamic or targets[0].text == "-":
            self.cwd = ""
        else:
            self.cwd = self._resolve(targets[0].text)

    def _resolve(self, path: str) -> str:
        if os.path.isabs(path) or not self.cwd:
            return os.path.normpath(path)
        return os.path.normpath(os.path.join(self.cwd, path))

    def _remember_writes(
        self, command: SimpleCommand, inv: Invocation, earlier: list[SimpleCommand]
    ) -> None:
        text = self._produced(command, inv, earlier)
        if text is None:
            return
        for redirect in command.redirects:
            if redirect.operator in _WRITES and redirect.fd in (None, "1"):
                self._write(redirect.target, text, append=redirect.operator in _APPENDS)
        if inv.program == "tee":
            append = any(word.text in ("-a", "--append") for word in inv.args)
            for word in inv.args:
                if not word.text.startswith("-"):
                    self._write(word, text, append=append)

    def _produced(
        self, command: SimpleCommand, inv: Invocation, earlier: list[SimpleCommand]
    ) -> str | None:
        """What a command prints, when that is known without running it."""
        if inv.program == "echo":
            return echo_text(inv.args, interpret_escapes=self.escapes)
        if inv.program == "printf":
            return printf_text(inv.args)
        if inv.program in ("cat", "tee"):
            operands = [word for word in inv.args if not word.text.startswith("-")]
            if inv.program == "cat" and operands:
                return None
            texts, files = self._stdin(command, earlier)
            return None if files else "".join(texts)
        return None

    def _write(self, target: Word, text: str, *, append: bool) -> None:
        if target.dynamic:
            self.anonymous.append(text)
            return
        key = self._resolve(target.text)
        if key.startswith("/dev/"):
            return
        if append and key in self.written:
            self.written[key] += text
        elif append:
            self.written[key] = text
            self.partial.add(key)
        else:
            self.written[key] = text
            self.partial.discard(key)

    def _written_for(self, path: str) -> tuple[list[str], bool]:
        """Texts this command wrote to `path` (or to a file of that name), and if they are all."""
        key = self._resolve(path)
        if key in self.written:
            return [self.written[key]], key not in self.partial
        return [t for known, t in self.written.items() if basename(known) == basename(key)], False

    # --- stdin and the programs a command runs -------------------------------------------------

    def _stdin(
        self, command: SimpleCommand, earlier: list[SimpleCommand]
    ) -> tuple[list[str], list[Word]]:
        """Texts and files that feed stdin: here-documents, `< file`, or the pipe."""
        texts = [
            r.body for r in command.redirects if r.operator in _HEREDOCS and r.body is not None
        ]
        files = [r.target for r in command.redirects if r.operator == "<"]
        if texts or files:
            return texts, files
        for stage in reversed(earlier):
            inv = invocation(stage)
            if inv is None or inv.program == "tee":
                continue
            return self._emitted(stage, inv)
        return [], []

    def _emitted(self, stage: SimpleCommand, inv: Invocation) -> tuple[list[str], list[Word]]:
        """What an earlier pipeline stage hands on: echo, printf and cat are known."""
        if inv.program in ("echo", "printf"):
            text = self._produced(stage, inv, [])
            return ([] if text is None else [text]), []
        if inv.program == "cat":
            operands = [word for word in inv.args if not word.text.startswith("-")]
            bodies = [r.body for r in stage.redirects if r.operator in _HEREDOCS and r.body]
            return bodies, operands
        return [], []

    def _add(
        self,
        language: Language,
        line: int,
        *,
        text: str | None = None,
        path: str | None = None,
        module: str | None = None,
    ) -> None:
        # Inline code and modules import from the folder the shell was in; a file knows its own.
        base = None if path is not None else (self.cwd or None)
        self.scripts.append(ScriptRef(language, line, text, path, module, base))

    def _script_file(self, word: Word, language: Language, line: int) -> None:
        if word.dynamic:
            for text in (*self.written.values(), *self.anonymous):
                self._add(language, line, text=text)
            return
        texts, complete = self._written_for(word.text)
        for text in texts:
            self._add(language, line, text=text)
        if not complete:
            self._add(language, line, path=self._resolve(word.text))

    def _from_stdin(
        self, inv: Invocation, language: Language, line: int, earlier: list[SimpleCommand]
    ) -> None:
        texts, files = self._stdin(inv.command, earlier)
        for text in texts:
            self._add(language, line, text=text)
        for word in files:
            self._script_file(word, language, line)

    def _python(self, inv: Invocation, line: int, earlier: list[SimpleCommand]) -> None:
        run = python_run(inv)
        if run.code is not None and not run.code.dynamic:
            self._add("python", line, text=run.code.text)
        if run.module is not None and not run.module.dynamic:
            self._add("python", line, module=run.module.text)
        if run.script is not None:
            self._script_file(run.script, "python", line)
        if run.stdin:
            self._from_stdin(inv, "python", line, earlier)

    def _fuscript(self, inv: Invocation, line: int, earlier: list[SimpleCommand]) -> None:
        run = fuscript_run(inv)
        default: Language = "python" if run.language.startswith("py") else "lua"
        for word in run.code:
            if not word.dynamic:
                self._add(default, line, text=word.text)
        for word in run.files:
            language: Language = default
            if word.text.endswith(".py"):
                language = "python"
            elif word.text.endswith(".lua"):
                language = "lua"
            self._script_file(word, language, line)
        if run.stdin:
            self._from_stdin(inv, default, line, earlier)

    # --- nested shell text ---------------------------------------------------------------------

    def _shell(
        self,
        inv: Invocation,
        line: int,
        depth: int,
        feeds_resolve: bool,
        earlier: list[SimpleCommand],
    ) -> None:
        run = shell_run(inv)
        if run.command is not None:
            self._nested(_inner_text(run.command), line, depth, feeds_resolve)
        elif run.script is not None:
            if not run.script.dynamic:
                for text in self._written_for(run.script.text)[0]:
                    self._nested(text, line, depth, feeds_resolve)
        elif run.stdin:
            for text in self._stdin(inv.command, earlier)[0]:
                self._nested(text, line, depth, feeds_resolve)

    def _eval(self, inv: Invocation, line: int, depth: int, feeds_resolve: bool) -> None:
        if inv.args:
            text = " ".join(_inner_text(word) for word in inv.args)
            self._nested(text, line, depth, feeds_resolve)

    def _source(self, inv: Invocation, line: int, depth: int, feeds_resolve: bool) -> None:
        if inv.args and not inv.args[0].dynamic:
            for text in self._written_for(inv.args[0].text)[0]:
                self._nested(text, line, depth, feeds_resolve)

    def _nested(self, text: str, line: int, depth: int, feeds_resolve: bool) -> None:
        if depth >= MAX_SHELL_DEPTH:
            raise ScanError("shell commands are nested too deeply to read")
        self.run(text, line=line, depth=depth + 1, feeds_resolve=feeds_resolve)
