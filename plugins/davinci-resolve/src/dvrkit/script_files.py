"""Turns the programs a command would run into texts for the scanners, local imports included."""

from __future__ import annotations

import ast
import logging
import os
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from dvrkit.guard_rules import is_resolve_script
from dvrkit.guard_types import ScanError
from dvrkit.scan_bash import Language, ScriptRef

logger = logging.getLogger(__name__)

# None: absent or unreadable, so the program cannot run either. ScanError: too big to judge.
TextReader = Callable[[Path], str | None]

MAX_SCRIPT_BYTES = 1_000_000
MAX_IMPORT_DEPTH = 2
# What a source is called when the code sits inside the command (`python -c`, a heredoc, a pipe).
INLINE = "the inline code"
# Resolve's own module and installed packages are not the agent's code; following them would
# put DaVinciResolveScript.py under every scan.
_FOREIGN_FOLDERS = frozenset({"site-packages", "dist-packages"})
_FOREIGN_ROOT = Path("/opt/resolve")
_RESOLVE_MODULE = "DaVinciResolveScript.py"


@dataclass(frozen=True)
class Source:
    """One text for a scanner; `force` scans it even if it has no Resolve marker of its own."""

    language: Language
    text: str
    origin: str
    force: bool = False


@dataclass(frozen=True)
class _Import:
    module: str
    level: int
    names: tuple[str, ...]


@dataclass
class _Node:
    origin: str
    text: str
    search: tuple[Path, ...]
    folder: Path | None = None
    path: Path | None = None
    trusted: bool = False
    imported: tuple[_Import, ...] = ()
    mentions: bool = False
    links: list[Path] = field(default_factory=list)


def read_text_file(path: Path) -> str | None:
    """The text of a regular file; None if it is absent or unreadable, ScanError if too large."""
    try:
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            raw = handle.read(MAX_SCRIPT_BYTES + 1)
    except OSError as error:
        logger.warning("cannot read %s (%s); it is not scanned", path, error)
        return None
    if len(raw) > MAX_SCRIPT_BYTES:
        raise ScanError(f"{path} is larger than {MAX_SCRIPT_BYTES} bytes, too big for the guard")
    return raw.decode("utf-8", errors="replace")


class ScriptLoader:
    """Reads script files for the scanners; trusted code is followed but never scanned."""

    def __init__(
        self,
        read: TextReader = read_text_file,
        *,
        cwd: Path | None = None,
        roots: Sequence[Path] = (),
        trusted: Sequence[Path] = (),
        max_depth: int = MAX_IMPORT_DEPTH,
    ) -> None:
        if max_depth < 0:
            raise ValueError(f"max_depth must not be negative, got {max_depth}")
        self._read = read
        self._cwd = cwd if cwd is not None else Path.cwd()
        self._roots = tuple(roots)
        self._trusted = tuple(trusted)
        self._max_depth = max_depth
        # One loader per hook call: a file named twice must give the same text both times.
        self._cache: dict[Path, str | None] = {}

    def sources(self, refs: Iterable[ScriptRef]) -> list[Source]:
        """Every text to scan for these programs: Lua as is, Python with the imports that matter."""
        found: dict[tuple[str, str, str], Source] = {}
        for ref in refs:
            loaded = self._lua(ref) if ref.language == "lua" else self._python(ref)
            for source in loaded:
                found.setdefault((source.language, source.origin, source.text), source)
        return list(found.values())

    # --- Lua: no import following, the scanner decides what is a Resolve script ----------------

    def _lua(self, ref: ScriptRef) -> list[Source]:
        if ref.text is not None:
            return [Source("lua", ref.text, INLINE)]
        if ref.path is None:
            return []
        path = self._absolute(ref.path)
        text = self._text(path)
        return [] if text is None else [Source("lua", text, str(path))]

    # --- Python: a file is scanned if it, or something it imports, mentions Resolve ------------

    def _python(self, ref: ScriptRef) -> list[Source]:
        roots = self._roots_of(ref)
        nodes: list[_Node] = list(roots)
        by_path = {node.path: node for node in roots if node.path is not None}
        frontier = roots
        for _ in range(self._max_depth):
            frontier = self._expand(frontier, nodes, by_path)
        return [
            Source("python", node.text, node.origin, force=True)
            for node in nodes
            if not node.trusted and _reaches_resolve(node, by_path)
        ]

    def _expand(
        self, frontier: list[_Node], nodes: list[_Node], by_path: dict[Path, _Node]
    ) -> list[_Node]:
        """Load the local imports of one level of files; returns the files that are new."""
        following: list[_Node] = []
        for node in frontier:
            for path in self._local_imports(node):
                node.links.append(path)
                text = None if path in by_path else self._text(path)
                if text is None:
                    continue
                child = self._file_node(path, text)
                by_path[path] = child
                nodes.append(child)
                following.append(child)
        return following

    def _roots_of(self, ref: ScriptRef) -> list[_Node]:
        base = Path(ref.base) if ref.base else self._cwd
        if ref.text is not None:
            return [self._node(INLINE, ref.text, None, self._search(base))]
        if ref.path is not None:
            path = self._absolute(ref.path)
            text = self._text(path)
            return [] if text is None else [self._file_node(path, text)]
        if ref.module is not None:
            files = self._module_files(self._search(base), ref.module, (), main=True)
            return [self._file_node(path, self._text(path) or "") for path in files]
        return []

    def _file_node(self, path: Path, text: str) -> _Node:
        return self._node(str(path), text, path, self._search(path.parent))

    def _node(self, origin: str, text: str, path: Path | None, search: tuple[Path, ...]) -> _Node:
        return _Node(
            origin=origin,
            text=text,
            search=search,
            folder=path.parent if path else None,
            path=path,
            trusted=path is not None and self._is_trusted(path),
            imported=_imports_in(text),
            mentions=is_resolve_script(text),
        )

    def _search(self, first: Path) -> tuple[Path, ...]:
        return tuple(dict.fromkeys((first, self._cwd, *self._roots, *self._trusted)))

    def _local_imports(self, node: _Node) -> list[Path]:
        found: dict[Path, None] = {}
        for imported in node.imported:
            for path in self._import_files(node, imported):
                found[path] = None
        return list(found)

    def _import_files(self, node: _Node, imported: _Import) -> list[Path]:
        if not imported.level:
            return self._module_files(node.search, imported.module, imported.names)
        if node.folder is None:
            return []
        anchor = node.folder
        for _ in range(imported.level - 1):
            anchor = anchor.parent
        return self._module_files((anchor,), imported.module, imported.names)

    def _module_files(
        self, roots: Sequence[Path], module: str, names: Sequence[str], *, main: bool = False
    ) -> list[Path]:
        parts = module.split(".") if module else []
        for root in roots:
            found = self._below(root, parts, names, main=main)
            if found:
                return found
        return []

    def _below(
        self, root: Path, parts: Sequence[str], names: Sequence[str], *, main: bool
    ) -> list[Path]:
        """Files an import runs below `root`: package inits on the way, then the module itself."""
        found: list[Path] = []
        folder: Path | None = root
        for part in parts:
            if folder is None:
                break
            package = folder / part
            if self._exists(package / "__init__.py"):
                found.append(package / "__init__.py")
                folder = package
            elif self._exists(folder / f"{part}.py"):
                found.append(folder / f"{part}.py")
                folder = None
            else:
                folder = package  # may still be a namespace package
        if folder is None:
            return found
        if main and self._exists(folder / "__main__.py"):
            found.append(folder / "__main__.py")
        for name in names:
            for candidate in (folder / f"{name}.py", folder / name / "__init__.py"):
                if self._exists(candidate):
                    found.append(candidate)
        return found

    def _absolute(self, raw: str) -> Path:
        path = Path(raw)
        return Path(os.path.normpath(path if path.is_absolute() else self._cwd / path))

    def _is_trusted(self, path: Path) -> bool:
        return any(root == path or root in path.parents for root in self._trusted)

    def _exists(self, path: Path) -> bool:
        # Import lookups never read foreign files: that would cost a read of every installed module.
        return not _is_foreign(path) and self._text(path) is not None

    def _text(self, path: Path) -> str | None:
        if path not in self._cache:
            self._cache[path] = self._read(path)
        return self._cache[path]


def _imports_in(text: str) -> tuple[_Import, ...]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        logger.debug("imports are not followed in a text that does not parse: %s", error)
        return ()
    return tuple(found for statement in ast.walk(tree) for found in _imports_of(statement))


def _imports_of(statement: ast.AST) -> Iterator[_Import]:
    if isinstance(statement, ast.Import):
        for alias in statement.names:
            yield _Import(alias.name, 0, ())
    elif isinstance(statement, ast.ImportFrom):
        names = tuple(alias.name for alias in statement.names)
        yield _Import(statement.module or "", statement.level, names)


def _is_foreign(path: Path) -> bool:
    return (
        path.name == _RESOLVE_MODULE
        or bool(_FOREIGN_FOLDERS & set(path.parts))
        or _FOREIGN_ROOT in path.parents
    )


def _reaches_resolve(start: _Node, by_path: dict[Path, _Node]) -> bool:
    """True if this file or a file it imports (within the loaded depth) mentions Resolve."""
    seen: set[int] = {id(start)}
    pending = [start]
    while pending:
        node = pending.pop()
        if node.mentions:
            return True
        for path in node.links:
            child = by_path.get(path)
            if child is not None and id(child) not in seen:
                seen.add(id(child))
                pending.append(child)
    return False
