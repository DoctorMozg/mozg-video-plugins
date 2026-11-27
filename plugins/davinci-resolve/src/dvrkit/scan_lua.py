"""Lexical checks of Lua scripts that drive Resolve (guard rules G1 to G6, G8 and G14)."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dvrkit.guard_rules import (
    PRESET_CALL,
    RESOLVE_MARKERS,
    RISKY_IMPORT_CALLS,
    TARGET_KEY,
    UPLOAD_KEY,
    RuleBook,
)
from dvrkit.guard_types import ClassOf, Finding, ScanError, ScanResult

LUA_MARKERS = re.compile(RESOLVE_MARKERS.pattern + r"|\bResolve\s*\(")
DYNAMIC_NAMES = frozenset(
    {"loadstring", "load", "loadfile", "dofile", "require", "getfenv", "setfenv"}
    | {"_G", "_ENV", "debug", "package"}
)
# After a value, these tokens end a field or a statement; `and`, `or`, `..` and the like extend it.
VALUE_END_OPS = frozenset({",", ";", "}", ")"})
EXPRESSION_WORDS = frozenset({"and", "or"})

TokenKind = Literal["name", "string", "number", "op"]


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    text: str
    line: int

    def is_op(self, *texts: str) -> bool:
        return self.kind == "op" and self.text in texts


_SPACE = re.compile(r"\s+")
_NAME = re.compile(r"[^\W\d]\w*")
_NUMBER = re.compile(
    r"(?:0[xX][0-9a-fA-F.]+(?:[pP][+-]?\d+)?|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[A-Za-z]*"
)
_OPERATORS = ("...", "..", "==", "~=", "<=", ">=", "::")
_LONG_OPEN = re.compile(r"\[(=*)\[")
_ESCAPE = re.compile(r"\\(?:(\d{1,3})|x([0-9a-fA-F]{2})|u\{([0-9a-fA-F]+)\}|(z\s*)|(.))", re.DOTALL)
_SIMPLE_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
_WORD_PATTERNS: tuple[tuple[TokenKind, re.Pattern[str]], ...] = (
    ("number", _NUMBER),
    ("name", _NAME),
)


def _unescape(match: re.Match[str]) -> str:
    decimal, hexadecimal, unicode, skip, other = match.groups()
    try:
        if decimal is not None:
            return chr(int(decimal))
        if hexadecimal is not None:
            return chr(int(hexadecimal, 16))
        if unicode is not None:
            return chr(int(unicode, 16))
    except (ValueError, OverflowError):
        return ""
    return "" if skip is not None else _SIMPLE_ESCAPES.get(other, other)


def _short_string(source: str, start: int, line: int) -> tuple[str, int]:
    quote, index = source[start], start + 1
    while index < len(source):
        char = source[index]
        if source.startswith("\\z", index):
            # \z swallows the whitespace after it, line breaks included.
            skipped = _SPACE.match(source, index + 2)
            index = skipped.end() if skipped else index + 2
        elif char == "\\":
            index += 3 if source.startswith("\\\r\n", index) else 2
        elif char == quote:
            return _ESCAPE.sub(_unescape, source[start + 1 : index]), index + 1
        elif char == "\n":
            break
        else:
            index += 1
    raise ScanError(f"unterminated string at line {line}")


def _long_bracket(source: str, opening: re.Match[str], line: int) -> tuple[str, int]:
    closing = "]" + opening.group(1) + "]"
    end = source.find(closing, opening.end())
    if end < 0:
        raise ScanError(f"unterminated long bracket opened at line {line}")
    body = source[opening.end() : end]
    # Lua drops a newline that directly follows the opening bracket.
    skipped = 2 if body.startswith("\r\n") else 1 if body.startswith("\n") else 0
    return body[skipped:], end + len(closing)


def _comment_end(source: str, start: int, line: int) -> int:
    opening = _LONG_OPEN.match(source, start + 2)
    if opening:
        return _long_bracket(source, opening, line)[1]
    newline = source.find("\n", start)
    return len(source) if newline < 0 else newline


def _plain_token(source: str, position: int, line: int) -> tuple[Token, int]:
    """A number, a name or an operator; any character that is nothing else is an operator."""
    for kind, pattern in _WORD_PATTERNS:
        match = pattern.match(source, position)
        if match:
            return Token(kind, match.group(), line), match.end()
    text = next((op for op in _OPERATORS if source.startswith(op, position)), source[position])
    return Token("op", text, line), position + len(text)


def tokenize(source: str) -> list[Token]:
    """Split Lua source into names, strings (decoded), numbers and operators; comments vanish."""
    tokens: list[Token] = []
    position, line = 0, 1
    while position < len(source):
        space, long_open = _SPACE.match(source, position), _LONG_OPEN.match(source, position)
        if space:
            end = space.end()
        elif source.startswith("--", position):
            end = _comment_end(source, position, line)
        elif long_open:
            body, end = _long_bracket(source, long_open, line)
            tokens.append(Token("string", body, line))
        elif source[position] in "\"'":
            text, end = _short_string(source, position, line)
            tokens.append(Token("string", text, line))
        else:
            token, end = _plain_token(source, position, line)
            tokens.append(token)
        line += source.count("\n", position, end)
        position = end
    return tokens


class _Stream:
    """The tokens plus the questions the rules ask about their neighbours."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pairs = self._bracket_pairs(tokens)

    @staticmethod
    def _bracket_pairs(tokens: Sequence[Token]) -> dict[int, int]:
        pairs: dict[int, int] = {}
        opened: list[int] = []
        for index, token in enumerate(tokens):
            if token.is_op("["):
                opened.append(index)
            elif token.is_op("]") and opened:
                pairs[opened.pop()] = index
        return pairs

    def at(self, index: int) -> Token | None:
        return self.tokens[index] if 0 <= index < len(self.tokens) else None

    def is_member(self, index: int) -> bool:
        before = self.at(index - 1)
        return before is not None and before.is_op(":", ".")

    def in_brackets(self, index: int) -> bool:
        before, after = self.at(index - 1), self.at(index + 1)
        return before is not None and after is not None and before.is_op("[") and after.is_op("]")

    def value_ends_at(self, index: int) -> bool:
        token = self.at(index)
        if token is None:
            return True
        if token.kind == "op":
            return token.text in VALUE_END_OPS
        return token.kind == "name" and token.text not in EXPRESSION_WORDS

    def assigned_value(self, key_index: int) -> Token | None:
        """The one token assigned to the key (`key = v` or `["key"] = v`), else None."""
        index = key_index + 1
        if self.tokens[key_index].kind == "string":
            closer = self.at(index)
            if closer is None or not closer.is_op("]"):
                return None
            index += 1
        equals, value = self.at(index), self.at(index + 1)
        if equals is None or value is None or not equals.is_op("="):
            return None
        return value if self.value_ends_at(index + 2) else None

    def call_argument(self, name_index: int) -> Token | None:
        """The first argument when it is a string literal: `Name("text"`."""
        opener, argument = self.at(name_index + 1), self.at(name_index + 2)
        if opener is None or argument is None or not opener.is_op("("):
            return None
        return argument if argument.kind == "string" else None


class LuaScanner:
    """Reads Lua as tokens, so comments and strings cannot hide or fake a call."""

    def __init__(
        self,
        classes: ClassOf,
        render_roots: Sequence[Path] = (),
        project_dir: Path | None = None,
    ) -> None:
        self._rules = RuleBook(classes, render_roots, project_dir)

    def scan(self, source: str, *, force: bool = False) -> ScanResult:
        """Scan Resolve scripts only, unless `force` says the text is one (a `fuscript` file)."""
        if not isinstance(source, str):
            raise TypeError(f"source must be str, got {type(source).__name__}")
        if not (force or LUA_MARKERS.search(source)):
            return ScanResult()
        try:
            stream = _Stream(tokenize(source))
        except ScanError as error:
            raise ScanError(f"cannot analyse the Lua script: {error}") from error
        findings: dict[tuple[str, int | None, str], Finding] = {}
        writes: set[str] = set()
        unknown: set[str] = set()
        for index in range(len(stream.tokens)):
            for finding in self._findings(stream, index):
                findings.setdefault((finding.rule, finding.line, finding.message), finding)
            called = self._called_name(stream, index)
            if called:
                self._rules.remember(called, writes, unknown)
        ordered = sorted(findings.values(), key=lambda f: (f.line or 0, f.rule, f.message))
        return ScanResult(
            findings=tuple(ordered),
            writes=tuple(sorted(writes)),
            unknown=tuple(sorted(unknown)),
            relevant=True,
        )

    @staticmethod
    def _called_name(stream: _Stream, index: int) -> str | None:
        token = stream.tokens[index]
        if token.kind == "name" and stream.is_member(index):
            return token.text
        if token.kind == "string" and token.text.isidentifier() and stream.in_brackets(index):
            return token.text
        return None

    def _findings(self, stream: _Stream, index: int) -> Iterator[Finding]:
        token = stream.tokens[index]
        if token.kind == "name":
            yield from self._name(stream, index)
        elif token.kind == "string":
            yield from self._string(stream, index)
        elif token.is_op("["):
            yield from self._computed_call(stream, index)

    def _name(self, stream: _Stream, index: int) -> Iterator[Finding]:
        token = stream.tokens[index]
        name, member = token.text, stream.is_member(index)
        # A bare Fusion() is fuscript's own constructor; only resolve:Fusion() is the banned call.
        if self._rules.is_banned(name) and (member or name != "Fusion"):
            yield self._rules.banned(name, token.line)
        if name in DYNAMIC_NAMES and not member:
            yield Finding("G3", "deny", f"{name} loads or looks up code at run time", token.line)
        if name == UPLOAD_KEY:
            yield from self._upload_key(stream, index)
        elif name == TARGET_KEY:
            yield from self._target_dir(stream, index)
        elif name == PRESET_CALL:
            yield from self._preset(stream, index)
        elif name in RISKY_IMPORT_CALLS:
            yield from self._project_import(stream, index)

    def _string(self, stream: _Stream, index: int) -> Iterator[Finding]:
        token = stream.tokens[index]
        banned = self._rules.banned_string(token.text, token.line)
        if banned:
            yield banned
        if token.text == UPLOAD_KEY:
            yield from self._upload_key(stream, index)
        elif token.text == TARGET_KEY:
            yield from self._target_dir(stream, index)

    def _upload_key(self, stream: _Stream, index: int) -> Iterator[Finding]:
        value = stream.assigned_value(index)
        if value is None or not (value.kind == "name" and value.text == "false"):
            yield self._rules.upload_key(stream.tokens[index].line)

    def _target_dir(self, stream: _Stream, index: int) -> Iterator[Finding]:
        value = stream.assigned_value(index)
        outside = None
        if value is not None and value.kind == "string":
            outside = self._rules.render_target(value.text, stream.tokens[index].line)
        if outside:
            yield outside

    def _preset(self, stream: _Stream, index: int) -> Iterator[Finding]:
        argument = stream.call_argument(index)
        uploads = self._rules.upload_preset(argument.text, argument.line) if argument else None
        if uploads:
            yield uploads

    def _project_import(self, stream: _Stream, index: int) -> Iterator[Finding]:
        argument = stream.call_argument(index)
        callee = stream.tokens[index].text
        risky = (
            self._rules.project_import(callee, argument.text, argument.line) if argument else None
        )
        if risky:
            yield risky

    @staticmethod
    def _computed_call(stream: _Stream, index: int) -> Iterator[Finding]:
        close = stream.pairs.get(index)
        if close is None:
            return
        inner = stream.tokens[index + 1 : close]
        literal = len(inner) == 1 and inner[0].kind in ("string", "number")
        after = stream.at(close + 1)
        # `items[i]:Name()` is an ordinary method call; only `obj[key](...)` hides which call runs.
        if not literal and after is not None and after.is_op("("):
            line = stream.tokens[index].line
            yield Finding("G3", "deny", "a computed key is called, hiding which call runs", line)
