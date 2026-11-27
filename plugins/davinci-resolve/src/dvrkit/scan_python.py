"""Static checks of Python that drives Resolve (guard rules G1 to G6, G8 and G14)."""

from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.guard_rules import (
    PRESET_CALL,
    RISKY_IMPORT_CALLS,
    TARGET_KEY,
    UPLOAD_KEY,
    RuleBook,
    is_resolve_script,
)
from dvrkit.guard_types import ClassOf, Finding, ScanError, ScanResult

DYNAMIC_BUILTINS = frozenset({"exec", "eval", "compile", "__import__"})
ATTRIBUTE_BUILTINS = frozenset({"getattr", "setattr"})
# A reference to one of these that is not a plain call is an alias the guard cannot follow.
ALIASABLE_NAMES = DYNAMIC_BUILTINS | ATTRIBUTE_BUILTINS | {"__builtins__"}
DYNAMIC_MODULES = frozenset({"importlib", "runpy", "builtins"})
DYNAMIC_CALLABLES = frozenset({"methodcaller", "attrgetter"})
DYNAMIC_ATTRIBUTES = frozenset({"__getattribute__", "__getattr__"})
OFF_VALUES = (False, 0, "0", "false", "False")


def _text(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_off(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value in OFF_VALUES


@dataclass(frozen=True)
class _Index:
    """Facts that need a view of the whole tree: who is called, and which upload keys are off."""

    callees: frozenset[int]
    upload_off: frozenset[int]


def _index(tree: ast.AST) -> _Index:
    callees: set[int] = set()
    upload_off: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            callees.add(id(node.func))
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if key is not None and _text(key) == UPLOAD_KEY and _is_off(value):
                    upload_off.add(id(key))
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            upload_off.update(_off_subscripts(node))
    return _Index(frozenset(callees), frozenset(upload_off))


def _assigned_targets(node: ast.Assign | ast.AnnAssign) -> list[ast.expr]:
    return list(node.targets) if isinstance(node, ast.Assign) else [node.target]


def _off_subscripts(node: ast.Assign | ast.AnnAssign) -> Iterator[int]:
    if node.value is None or not _is_off(node.value):
        return
    for target in _assigned_targets(node):
        if isinstance(target, ast.Subscript) and _text(target.slice) == UPLOAD_KEY:
            yield id(target.slice)


def _is_attribute_builtin(node: ast.Call) -> bool:
    """True for getattr or setattr with a literal attribute name, the only form the guard allows."""
    func = node.func
    if not (isinstance(func, ast.Name) and func.id in ATTRIBUTE_BUILTINS):
        return False
    head = node.args[:2]
    return (
        len(head) == 2
        and not any(isinstance(arg, ast.Starred) for arg in head)
        and bool(_text(head[1]))
    )


class PythonScanner:
    """Walks one source text and reports rule violations; the decision step combines them."""

    def __init__(
        self,
        classes: ClassOf,
        render_roots: Sequence[Path] = (),
        project_dir: Path | None = None,
    ) -> None:
        self._rules = RuleBook(classes, render_roots, project_dir)

    def scan(self, source: str, *, force: bool = False) -> ScanResult:
        """Scan Resolve scripts only, unless `force` says the text is one (MCP run_script)."""
        if not isinstance(source, str):
            raise TypeError(f"source must be str, got {type(source).__name__}")
        if not (force or is_resolve_script(source)):
            return ScanResult()
        tree = self._parse(source)
        index = _index(tree)
        findings: dict[tuple[str, int | None, str], Finding] = {}
        writes: set[str] = set()
        unknown: set[str] = set()
        for node in ast.walk(tree):
            for finding in self._findings(node, index):
                findings.setdefault((finding.rule, finding.line, finding.message), finding)
            for name in self._called_names(node):
                self._rules.remember(name, writes, unknown)
        # ast.walk goes level by level; the agent reads the findings top to bottom.
        ordered = sorted(findings.values(), key=lambda f: (f.line or 0, f.rule, f.message))
        return ScanResult(
            findings=tuple(ordered),
            writes=tuple(sorted(writes)),
            unknown=tuple(sorted(unknown)),
            relevant=True,
        )

    @staticmethod
    def _parse(source: str) -> ast.Module:
        try:
            return ast.parse(source)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
            raise ScanError(f"cannot analyse the script: {error}") from error

    @staticmethod
    def _called_names(node: ast.AST) -> Iterator[str]:
        if isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.Call) and _is_attribute_builtin(node):
            literal = _text(node.args[1]) if len(node.args) >= 2 else None
            if literal:
                yield literal

    def _findings(self, node: ast.AST, index: _Index) -> Iterator[Finding]:
        line = getattr(node, "lineno", None)
        if isinstance(node, ast.Attribute):
            yield from self._attribute(node, line)
        elif isinstance(node, ast.Name):
            yield from self._name(node, index, line)
        elif isinstance(node, ast.Call):
            yield from self._call(node, line)
        elif isinstance(node, ast.Constant):
            yield from self._constant(node, index, line)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                yield from self._target_dir(_text(key), value, line)
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            yield from self._subscript_assignment(node, line)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield from self._module(alias.name, line)
        elif isinstance(node, ast.ImportFrom):
            yield from self._import_from(node, line)

    def _attribute(self, node: ast.Attribute, line: int | None) -> Iterator[Finding]:
        if node.attr in DYNAMIC_ATTRIBUTES:
            yield Finding("G3", "deny", f"{node.attr} looks up methods by name at run time", line)
        if self._rules.is_banned(node.attr):
            yield self._rules.banned(node.attr, line)

    @staticmethod
    def _name(node: ast.Name, index: _Index, line: int | None) -> Iterator[Finding]:
        if node.id in ALIASABLE_NAMES and id(node) not in index.callees:
            yield Finding(
                "G3", "deny", f"{node.id} is passed around or aliased; call it directly", line
            )

    def _constant(self, node: ast.Constant, index: _Index, line: int | None) -> Iterator[Finding]:
        text = _text(node)
        if not text:
            return
        banned = self._rules.banned_string(text, line)
        if banned:
            yield banned
        if text == UPLOAD_KEY and id(node) not in index.upload_off:
            yield self._rules.upload_key(line)

    def _call(self, node: ast.Call, line: int | None) -> Iterator[Finding]:
        func = node.func
        callee = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if isinstance(func, ast.Name) and func.id in DYNAMIC_BUILTINS:
            yield Finding("G3", "deny", f"{func.id} hides which Resolve call runs", line)
        if (
            isinstance(func, ast.Name)
            and func.id in ATTRIBUTE_BUILTINS
            and not _is_attribute_builtin(node)
        ):
            yield Finding("G3", "deny", f"{func.id} needs a literal attribute name", line)
        if callee in DYNAMIC_CALLABLES:
            yield Finding(
                "G3", "deny", f"{callee} dispatches by name at run time; call it directly", line
            )
        for keyword in node.keywords:
            yield from self._keyword(keyword, line)
        first = _text(node.args[0]) if node.args else None
        if first is not None and callee == PRESET_CALL:
            preset = self._rules.upload_preset(first, line)
            if preset:
                yield preset
        if first is not None and callee in RISKY_IMPORT_CALLS:
            risky = self._rules.project_import(callee, first, line)
            if risky:
                yield risky

    def _keyword(self, keyword: ast.keyword, line: int | None) -> Iterator[Finding]:
        if keyword.arg == UPLOAD_KEY and not _is_off(keyword.value):
            yield self._rules.upload_key(line)
        yield from self._target_dir(keyword.arg, keyword.value, line)

    def _target_dir(self, key: str | None, value: ast.expr, line: int | None) -> Iterator[Finding]:
        path = _text(value) if key == TARGET_KEY else None
        outside = self._rules.render_target(path, line) if path is not None else None
        if outside:
            yield outside

    def _subscript_assignment(
        self, node: ast.Assign | ast.AnnAssign, line: int | None
    ) -> Iterator[Finding]:
        if node.value is None:
            return
        for target in _assigned_targets(node):
            if isinstance(target, ast.Subscript):
                yield from self._target_dir(_text(target.slice), node.value, line)

    @staticmethod
    def _module(module: str, line: int | None) -> Iterator[Finding]:
        if module.split(".")[0] in DYNAMIC_MODULES:
            yield Finding(
                "G3", "deny", f"{module} loads code at run time, which the guard cannot read", line
            )

    def _import_from(self, node: ast.ImportFrom, line: int | None) -> Iterator[Finding]:
        if node.module:
            yield from self._module(node.module, line)
        for alias in node.names:
            if alias.name in DYNAMIC_CALLABLES:
                yield Finding("G3", "deny", f"{alias.name} dispatches by name at run time", line)
