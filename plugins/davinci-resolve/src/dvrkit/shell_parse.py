"""A small shell parser: words, redirections, heredocs and pipelines of one command line."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from dvrkit.guard_types import ScanError

MAX_TEXT = 500_000
MAX_DEPTH = 8

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(\+?)=")
_SPECIAL_PARAMS = frozenset("0123456789@*#?$!-")
_REDIRECTS = ("&>>", "&>", "<<<", "<<-", "<<", "<&", "<>", "<", ">>", ">&", ">|", ">")
_SEPARATORS = ("&&", "||", ";;", ";&", "|&", "|", ";", "&", "(", ")")
_PIPES = frozenset({"|", "|&"})
_OPERATOR_CHARS = frozenset("|&;()<>")
_DECLARATIONS = frozenset({"export", "declare", "typeset", "readonly", "local"})
_ANSI_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "f": "\f",
    "v": "\v",
}
_ANSI_NUMERIC = re.compile(
    r"x([0-9a-fA-F]{1,2})|u([0-9a-fA-F]{1,4})|U([0-9a-fA-F]{1,8})|([0-7]{1,3})"
)


@dataclass(frozen=True)
class Word:
    """One shell word. `dynamic` means a variable, glob or substitution leaves `text` unfinished."""

    text: str
    raw: str
    dynamic: bool = False


@dataclass(frozen=True)
class Redirect:
    """`operator` is as written (">", "<<", "<<<"); `body` holds a heredoc or here-string text."""

    operator: str
    target: Word
    fd: str | None = None
    body: str | None = None


@dataclass(frozen=True)
class SimpleCommand:
    """A command with its redirections; stages of one pipeline share `pipeline`."""

    words: tuple[Word, ...]
    redirects: tuple[Redirect, ...]
    pipeline: int
    stage: int
    line: int
    depth: int = 0


@dataclass(frozen=True)
class ParsedShell:
    """Commands in source order, then those found inside `$( )`, backticks and `<( )`."""

    commands: tuple[SimpleCommand, ...]


@dataclass
class _Redirect:
    operator: str
    fd: str | None
    target: Word | None = None
    body: str | None = None


@dataclass
class _Draft:
    pipeline: int
    stage: int
    line: int
    depth: int
    words: list[Word] = field(default_factory=list)
    redirects: list[_Redirect] = field(default_factory=list)

    def freeze(self) -> SimpleCommand:
        frozen: list[Redirect] = []
        for redirect in self.redirects:
            if redirect.target is None:
                raise ScanError(f"redirection {redirect.operator} has no target")
            frozen.append(Redirect(redirect.operator, redirect.target, redirect.fd, redirect.body))
        return SimpleCommand(
            tuple(self.words), tuple(frozen), self.pipeline, self.stage, self.line, self.depth
        )


class _Ids:
    def __init__(self) -> None:
        self._last = 0

    def new_pipeline(self) -> int:
        self._last += 1
        return self._last


def is_assignment(word: Word) -> bool:
    return bool(_ASSIGNMENT.match(word.text))


def parse_shell(text: str, env: Mapping[str, str] | None = None) -> ParsedShell:
    """Split a command line into simple commands; `env` supplies values for `$NAME`."""
    if not isinstance(text, str):
        raise TypeError(f"command must be str, got {type(text).__name__}")
    if len(text) > MAX_TEXT:
        raise ScanError(f"command is longer than the {MAX_TEXT} characters the guard reads")
    try:
        commands = _Reader(text, env or {}, 0, _Ids()).run()
    except RecursionError as error:
        raise ScanError("command is nested too deeply to read") from error
    return ParsedShell(tuple(commands))


def unquote(raw: str) -> str:
    """One level of quoting removed, expansions kept as written: what an inner `sh -c` is handed."""
    if not isinstance(raw, str):
        raise TypeError(f"raw must be str, got {type(raw).__name__}")
    try:
        return _Reader(raw, {}, 0, _Ids()).unquoted()
    except RecursionError as error:
        raise ScanError("command is nested too deeply to read") from error


class _Reader:
    def __init__(
        self, text: str, env: Mapping[str, str], depth: int, ids: _Ids, line: int = 1
    ) -> None:
        if depth > MAX_DEPTH:
            raise ScanError("command substitutions are nested too deeply")
        self.text, self.pos, self.line = text, 0, line
        self.env = dict(env)
        self.depth, self.ids = depth, ids
        self.drafts: list[_Draft] = []
        self.nested: list[SimpleCommand] = []
        self.current = _Draft(ids.new_pipeline(), 0, line, depth)
        self.heredocs: list[tuple[_Redirect, str, bool]] = []
        self.waiting: _Redirect | None = None
        self.fd: str | None = None

    def run(self) -> list[SimpleCommand]:
        while self.pos < len(self.text):
            self._step()
        self._end_command(piped=False)
        return [draft.freeze() for draft in self.drafts] + self.nested

    def _step(self) -> None:
        char = self.text[self.pos]
        if char in " \t\r":
            self.pos += 1
        elif char == "\n":
            self._newline()
        elif char == "\\" and self.text.startswith("\n", self.pos + 1):
            self.pos += 2
            self.line += 1
        elif char == "#":
            newline = self.text.find("\n", self.pos)
            self.pos = len(self.text) if newline < 0 else newline
        elif not (self._redirect() or self._separator()):
            self._word()

    def _end_command(self, *, piped: bool) -> None:
        if self.waiting is not None:
            raise ScanError(f"redirection {self.waiting.operator} has no target")
        draft = self.current
        if draft.words or draft.redirects:
            self.drafts.append(draft)
            self._learn(draft)
        pipeline = draft.pipeline if piped else self.ids.new_pipeline()
        self.current = _Draft(pipeline, draft.stage + 1 if piped else 0, self.line, self.depth)

    def _newline(self) -> None:
        self.pos += 1
        self.line += 1
        self._read_heredocs()
        # A line break right after `|` continues the pipeline.
        if self.current.words or self.current.redirects or self.current.stage == 0:
            self._end_command(piped=False)

    def _redirect(self) -> bool:
        if self.text.startswith(("<(", ">("), self.pos):
            return False
        for operator in _REDIRECTS:
            if self.text.startswith(operator, self.pos):
                if self.waiting is not None:
                    raise ScanError(f"redirection {self.waiting.operator} has no target")
                self.pos += len(operator)
                self.waiting = _Redirect(operator, self.fd)
                self.current.redirects.append(self.waiting)
                self.fd = None
                return True
        return False

    def _separator(self) -> bool:
        for operator in _SEPARATORS:
            if self.text.startswith(operator, self.pos):
                self.pos += len(operator)
                self._end_command(piped=operator in _PIPES)
                return True
        return False

    def _word(self) -> None:
        word = self._read_word()
        if self.waiting is not None:
            self._bind(word)
        elif word.raw.isdigit() and self.text.startswith(("<", ">"), self.pos):
            self.fd = word.raw
        else:
            if not self.current.words:
                self.current.line = self.line
            self.current.words.append(word)

    def _bind(self, word: Word) -> None:
        redirect, self.waiting = self.waiting, None
        if redirect is None:
            return
        redirect.target = word
        if redirect.operator in ("<<", "<<-"):
            self.heredocs.append((redirect, word.text, redirect.operator == "<<-"))
        elif redirect.operator == "<<<":
            redirect.body = word.text + "\n"

    def _read_heredocs(self) -> None:
        for redirect, delimiter, strip_tabs in self.heredocs:
            lines: list[str] = []
            while self.pos < len(self.text):
                end = self.text.find("\n", self.pos)
                end = len(self.text) if end < 0 else end
                line = self.text[self.pos : end].removesuffix("\r")
                self.pos = min(end + 1, len(self.text))
                self.line += 1
                line = line.lstrip("\t") if strip_tabs else line
                if line == delimiter:
                    break
                lines.append(line)
            redirect.body = "".join(f"{line}\n" for line in lines)
        self.heredocs.clear()

    def _read_word(self) -> Word:
        start, parts, dynamic = self.pos, [], False
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char in " \t\r\n" or (char in _OPERATOR_CHARS and not self._substitution_starts()):
                break
            piece, unfinished = self._piece(start)
            parts.append(piece)
            dynamic = dynamic or unfinished
        if self.pos == start:
            raise ScanError(f"cannot read the command at {self.text[start : start + 20]!r}")
        return Word("".join(parts), self.text[start : self.pos], dynamic)

    def _substitution_starts(self) -> bool:
        return self.text[self.pos] in "<>" and self.text.startswith("(", self.pos + 1)

    def _piece(self, word_start: int) -> tuple[str, bool]:
        """Read one escape, quote, expansion or plain character at the cursor."""
        char = self.text[self.pos]
        if char == "\\":
            return self._escape()
        if char == "'":
            return self._single_quoted(), False
        if char == '"':
            return self._double_quoted()
        if char == "`":
            return self._backticks()
        if char == "$":
            return self._dollar(in_double=False)
        if char in "<>":
            return self._nest_until_paren(self.pos + 2), True
        if char == "~" and self.pos == word_start:
            return self._tilde()
        self.pos += 1
        return char, char in "*?["

    def _escape(self) -> tuple[str, bool]:
        following = self.text[self.pos + 1 : self.pos + 2]
        self.pos += 2
        if following == "\n":
            self.line += 1
            return "", False
        return following, False

    def _single_quoted(self) -> str:
        end = self.text.find("'", self.pos + 1)
        if end < 0:
            raise ScanError("unterminated single quote")
        quoted = self.text[self.pos + 1 : end]
        self.line += quoted.count("\n")
        self.pos = end + 1
        return quoted

    def _double_quoted(self) -> tuple[str, bool]:
        parts: list[str] = []
        dynamic = False
        self.pos += 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == '"':
                self.pos += 1
                return "".join(parts), dynamic
            if char == "\\" and self.text[self.pos + 1 : self.pos + 2] in (
                '"',
                "$",
                "`",
                "\\",
                "\n",
            ):
                following = self.text[self.pos + 1]
                self.line += following == "\n"
                parts.append("" if following == "\n" else following)
                self.pos += 2
            elif char == "$":
                piece, unfinished = self._dollar(in_double=True)
                parts.append(piece)
                dynamic = dynamic or unfinished
            elif char == "`":
                piece, unfinished = self._backticks()
                parts.append(piece)
                dynamic = dynamic or unfinished
            else:
                self.line += char == "\n"
                parts.append(char)
                self.pos += 1
        raise ScanError("unterminated double quote")

    def _dollar(self, *, in_double: bool) -> tuple[str, bool]:
        text, pos = self.text, self.pos
        if text.startswith("$((", pos):
            self.pos = self._closing_paren(pos + 2) + 1
            return "", True
        if text.startswith("$(", pos):
            return self._nest_until_paren(pos + 2), True
        if text.startswith("${", pos):
            end = text.find("}", pos + 2)
            if end < 0:
                raise ScanError("unterminated ${ expansion")
            self.pos = end + 1
            return self._variable(text[pos + 2 : end])
        if not in_double and text.startswith("$'", pos):
            return self._ansi_quoted(), False
        if not in_double and text.startswith('$"', pos):
            self.pos += 1
            return self._double_quoted()
        name = _NAME.match(text, pos + 1)
        if name:
            self.pos = name.end()
            return self._variable(name.group())
        if text[pos + 1 : pos + 2] in _SPECIAL_PARAMS and pos + 1 < len(text):
            self.pos += 2
            return "", True
        self.pos += 1
        return "$", False

    def _variable(self, name: str) -> tuple[str, bool]:
        if _NAME.fullmatch(name) and name in self.env:
            return self.env[name], False
        return "", True

    def _tilde(self) -> tuple[str, bool]:
        self.pos += 1
        following = self.text[self.pos : self.pos + 1]
        if following in ("", "/", " ", "\t", "\n"):
            home = self.env.get("HOME")
            return (home, False) if home else ("~", True)
        return "~", True

    def _ansi_quoted(self) -> str:
        parts: list[str] = []
        self.pos += 2
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "'":
                self.pos += 1
                return "".join(parts)
            if char == "\\":
                self.pos += 1
                parts.append(self._ansi_escape())
            else:
                parts.append(char)
                self.pos += 1
        raise ScanError("unterminated $'...' string")

    def _ansi_escape(self) -> str:
        numeric = _ANSI_NUMERIC.match(self.text, self.pos)
        if numeric:
            self.pos = numeric.end()
            digits = next(group for group in numeric.groups() if group is not None)
            base = 8 if numeric.group(4) is not None else 16
            try:
                return chr(int(digits, base))
            except (ValueError, OverflowError):
                return ""
        following = self.text[self.pos : self.pos + 1]
        self.pos += 1
        return _ANSI_ESCAPES.get(following, following)

    def _backticks(self) -> tuple[str, bool]:
        index = self.pos + 1
        while index < len(self.text) and self.text[index] != "`":
            index += 2 if self.text[index] == "\\" else 1
        if index >= len(self.text):
            raise ScanError("unterminated backtick substitution")
        inner = self.text[self.pos + 1 : index].replace("\\`", "`").replace("\\\\", "\\")
        self.pos = index + 1
        self._nest(inner)
        return "", True

    def _nest_until_paren(self, body_start: int) -> str:
        end = self._closing_paren(body_start)
        inner = self.text[body_start:end]
        self.pos = end + 1
        self._nest(inner)
        return ""

    def _nest(self, inner: str) -> None:
        child = _Reader(inner, self.env, self.depth + 1, self.ids, self.line)
        self.nested.extend(child.run())
        self.line += inner.count("\n")

    def _closing_paren(self, start: int) -> int:
        """Index of the `)` that closes a substitution whose body starts at `start`."""
        depth, index = 1, start
        while index < len(self.text):
            char = self.text[index]
            if char == "\\":
                index += 2
            elif char in "'\"":
                index = self._after_quote(index)
            else:
                depth += (char == "(") - (char == ")")
                if depth == 0:
                    return index
                index += 1
        raise ScanError("unterminated command substitution")

    def _after_quote(self, index: int) -> int:
        quote = self.text[index]
        cursor = index + 1
        while cursor < len(self.text):
            char = self.text[cursor]
            if char == "\\" and quote == '"':
                cursor += 2
            elif char == quote:
                return cursor + 1
            elif quote == '"' and self.text.startswith("$(", cursor):
                cursor = self._closing_paren(cursor + 2) + 1
            else:
                cursor += 1
        raise ScanError("unterminated quote inside a substitution")

    def unquoted(self) -> str:
        """The whole text with one level of quoting removed and expansions left as written."""
        parts: list[str] = []
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "\\":
                following = self.text[self.pos + 1 : self.pos + 2]
                parts.append("" if following == "\n" else following)
                self.pos += 2
            elif char == "'":
                parts.append(self._single_quoted())
            elif char == '"':
                parts.append(self._quoted_keeping_expansions())
            elif self.text.startswith('$"', self.pos):
                self.pos += 1
                parts.append(self._quoted_keeping_expansions())
            elif char in "$`":
                parts.append(self._expansion_source())
            else:
                parts.append(char)
                self.pos += 1
        return "".join(parts)

    def _quoted_keeping_expansions(self) -> str:
        parts: list[str] = []
        self.pos += 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == '"':
                self.pos += 1
                return "".join(parts)
            following = self.text[self.pos + 1 : self.pos + 2]
            if char == "\\" and following in ('"', "$", "`", "\\", "\n"):
                parts.append("" if following == "\n" else following)
                self.pos += 2
            elif char in "$`":
                parts.append(self._expansion_source())
            else:
                parts.append(char)
                self.pos += 1
        raise ScanError("unterminated double quote")

    def _expansion_source(self) -> str:
        """The expansion at the cursor exactly as written, to be expanded by an inner shell."""
        text, start = self.text, self.pos
        if text.startswith("$(", start):
            self.pos = self._closing_paren(start + 2) + 1
        elif text.startswith("${", start):
            end = text.find("}", start + 2)
            if end < 0:
                raise ScanError("unterminated ${ expansion")
            self.pos = end + 1
        elif text.startswith("`", start):
            end = start + 1
            while end < len(text) and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            if end >= len(text):
                raise ScanError("unterminated backtick substitution")
            self.pos = end + 1
        elif text.startswith("$'", start):
            return self._ansi_quoted()
        else:
            name = _NAME.match(text, start + 1)
            special = text[start + 1 : start + 2] in _SPECIAL_PARAMS and start + 1 < len(text)
            self.pos = name.end() if name else start + (2 if special else 1)
        return text[start : self.pos]

    def _learn(self, draft: _Draft) -> None:
        """Remember literal `NAME=value` lines so a later `$NAME` can be read."""
        words = draft.words
        declared = bool(words) and words[0].text in _DECLARATIONS
        assignments = words[1:] if declared else words
        if not declared and not all(is_assignment(word) for word in assignments):
            return  # a prefix assignment (`NAME=x cmd`) lasts for that one command only
        for word in assignments:
            match = _ASSIGNMENT.match(word.text)
            if match is None:
                continue
            name = match.group(1)
            if word.dynamic:
                self.env.pop(name, None)
            elif match.group(2):
                self.env[name] = self.env.get(name, "") + word.text[match.end() :]
            else:
                self.env[name] = word.text[match.end() :]
