#!/usr/bin/env python3
"""Copy each contract schema into the plugins that consume it, the review page into those that
write a section of it, the vendored modules (ffmpeg runner, media probe, weights fetcher with
its pins, page renderer) and vendored trees (three.js) into those that use them; --check reports
drift."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CONSUMERS = Path("contracts/consumers.json")
SCHEMA_FILE = "schema.json"
COPY_DIR = Path("data/contracts")
DATA_DIR = Path("data")
# consumers.json lists under this key each plugin that writes a section; it gets page and helper.
# The review-page schema only checks a section, so every plugin that takes it is a writer too.
PAGE_WRITERS = "review-page writers"
PAGE_CONTRACT = "review-page"
PAGE_DIR = Path("contracts/review-page")
PAGE_SHELL = "shell.html"
PAGE_PARTS = (("/*@review.css*/", "review.css"), ("/*@review.js*/", "review.js"))
PAGE_COPY = Path("data/review-page/index.html")
HELPER = "review_page_io.py"
# The helper's copies share a package with modules of the plugin's own; a file without this line
# is one of those and is never replaced.
HELPER_MARK = "The source lives in contracts/review-page/"


@dataclass(frozen=True)
class Vendored:
    """Modules vendored like the helper: one source, one identical copy per listed plugin."""

    label: str
    users_key: str
    source_dir: Path
    names: tuple[str, ...]
    # Plain files copied to plugins/<plugin>/data/ beside the modules; they carry no mark.
    data_names: tuple[str, ...] = ()

    @property
    def mark(self) -> str:
        return f"The source lives in {self.source_dir.as_posix()}/"


# Their relative imports reach modules every using plugin keeps beside the copy.
VENDORED = (
    Vendored("ffmpeg runner", "mediarun users", Path("contracts/mediarun"), ("mediarun.py",)),
    Vendored(
        "media probe",
        "mediaprobe users",
        Path("contracts/mediaprobe"),
        ("media_probe.py", "video_probe.py"),
    ),
    Vendored(
        "weights",
        "weights users",
        Path("contracts/weights"),
        ("weights.py",),
        ("weights.json",),
    ),
    Vendored(
        "page renderer",
        "pagerender users",
        Path("contracts/pagerender"),
        ("cdp.py", "graphics.py"),
        ("ffkit-page.js", "ffkit-motion.js"),
    ),
)


@dataclass(frozen=True)
class VendoredTree:
    """Files published by someone else, which cannot carry a mark: every file under the source
    folder is copied byte for byte to the same path under each user's target folder."""

    label: str
    users_key: str
    source_dir: Path
    target_dir: Path


TREES = (
    VendoredTree("three.js", "three users", Path("contracts/three"), Path("data/vendor")),
    VendoredTree(
        "three-mesh-bvh", "bvh users", Path("contracts/three-mesh-bvh"), Path("data/vendor")
    ),
)


class SyncError(Exception):
    """The contract layout or consumers.json is wrong; the message says what to fix."""


@dataclass(frozen=True)
class Copy:
    label: str
    plugin: str
    content: bytes
    target: Path


class ContractSync:
    """Keeps plugins/<plugin>/data/contracts/<name>.schema.json equal to the contract source."""

    def __init__(self, root: Path) -> None:
        if not root.is_dir():
            raise ValueError(f"suite root is not a directory: {root}")
        self._root = root

    def copies(self) -> list[Copy]:
        consumers = self._load_consumers()
        writers = consumers.pop(PAGE_WRITERS, [])
        vendored_users = {group.users_key: consumers.pop(group.users_key, []) for group in VENDORED}
        tree_users = {tree.users_key: consumers.pop(tree.users_key, []) for tree in TREES}
        self._check_writers(writers, consumers.get(PAGE_CONTRACT, []))
        unlisted = sorted(set(self._contract_names()) - set(consumers))
        if unlisted:
            raise SyncError(f"{CONSUMERS} does not list contract {', '.join(unlisted)}")
        found: list[Copy] = []
        for contract, plugins in consumers.items():
            source = self._root / "contracts" / contract / SCHEMA_FILE
            if not source.is_file():
                raise SyncError(f"{CONSUMERS} lists {contract}, but {source} does not exist")
            for plugin in plugins:
                self._require_plugin(plugin, f"contract {contract}")
                target = self._target(plugin, contract)
                found.append(Copy(contract, plugin, source.read_bytes(), target))
        return (
            found
            + self._page_copies(writers)
            + self._vendored_copies(vendored_users)
            + self._tree_copies(tree_users)
        )

    def drift(self) -> list[str]:
        """Return one line per missing, edited or unexpected copy; empty means in sync."""
        copies = self.copies()
        problems = [
            f"{self.shown(copy.target)} is {state} (run tools/sync_contracts.py)"
            for copy in copies
            if (state := self._state(copy)) != "current"
        ]
        expected = {copy.target for copy in copies}
        for stale in self._existing_copies() - expected:
            problems.append(f"{self.shown(stale)} is not listed in {CONSUMERS}; remove it by hand")
        return sorted(problems)

    def apply(self) -> list[Path]:
        """Write every missing or different copy and return the paths written."""
        written: list[Path] = []
        for copy in self.copies():
            if self._state(copy) == "current":
                continue
            self._refuse_foreign(copy)
            copy.target.parent.mkdir(parents=True, exist_ok=True)
            copy.target.write_bytes(copy.content)
            written.append(copy.target)
        return sorted(written)

    def shown(self, path: Path) -> str:
        return str(path.relative_to(self._root))

    def _require_plugin(self, plugin: str, lister: str) -> None:
        if not (self._root / "plugins" / plugin).is_dir():
            raise SyncError(f"{CONSUMERS}: {lister} lists unknown plugin {plugin}")

    def _check_writers(self, writers: list[str], schema_takers: list[str]) -> None:
        for plugin in writers:
            self._require_plugin(plugin, f'"{PAGE_WRITERS}"')
        strays = [plugin for plugin in schema_takers if plugin not in writers]
        if strays:
            raise SyncError(
                f"{CONSUMERS}: {', '.join(strays)} takes the {PAGE_CONTRACT} schema but is not "
                f'among "{PAGE_WRITERS}"; the schema only checks a section, so list it there or '
                "drop it"
            )

    def _target(self, plugin: str, contract: str) -> Path:
        return self._root / "plugins" / plugin / COPY_DIR / f"{contract}.schema.json"

    @staticmethod
    def _state(copy: Copy) -> str:
        if not copy.target.is_file():
            return "missing"
        return "current" if copy.target.read_bytes() == copy.content else "different"

    def _contract_names(self) -> list[str]:
        return [path.parent.name for path in (self._root / "contracts").glob(f"*/{SCHEMA_FILE}")]

    def _existing_copies(self) -> set[Path]:
        plugins = self._root / "plugins"
        return (
            set(plugins.glob(f"*/{COPY_DIR}/*.schema.json"))
            | set(plugins.glob(f"*/{PAGE_COPY.parent}/*"))
            | set(plugins.glob(f"*/src/*/{HELPER}"))
            | self._vendored_modules(plugins)
            | {
                path
                for name in self._vendored_data()
                for path in plugins.glob(f"*/{DATA_DIR}/{name}")
            }
            | self._tree_files(plugins)
        )

    def _tree_files(self, plugins: Path) -> set[Path]:
        """Files under the entries a tree's source holds at its top, in any plugin; the rest of
        the target folder (another vendored library) is not the tree's."""
        found: set[Path] = set()
        for tree in TREES:
            source = self._root / tree.source_dir
            for entry in sorted(source.iterdir()) if source.is_dir() else ():
                for copy in plugins.glob(f"*/{tree.target_dir.as_posix()}/{entry.name}"):
                    found |= {copy} if copy.is_file() else set(self._files_under(copy))
        return found

    @staticmethod
    def _files_under(folder: Path) -> list[Path]:
        return sorted(path for path in folder.rglob("*") if path.is_file())

    def _tree_copies(self, users: dict[str, list[str]]) -> list[Copy]:
        found: list[Copy] = []
        for tree in TREES:
            plugins = users[tree.users_key]
            for plugin in plugins:
                self._require_plugin(plugin, f'"{tree.users_key}"')
            source = self._root / tree.source_dir
            if plugins and not source.is_dir():
                raise SyncError(f'{CONSUMERS} lists "{tree.users_key}", but {source} is missing')
            for path in self._files_under(source) if plugins else ():
                relative = path.relative_to(source)
                content = path.read_bytes()
                found += [
                    Copy(
                        tree.label,
                        plugin,
                        content,
                        self._root / "plugins" / plugin / tree.target_dir / relative,
                    )
                    for plugin in plugins
                ]
        return found

    def _refuse_foreign(self, copy: Copy) -> None:
        marks = {HELPER: (HELPER_MARK, PAGE_DIR)}
        for group in VENDORED:
            marks.update({name: (group.mark, group.source_dir) for name in group.names})
        if copy.target.name not in marks or not copy.target.is_file():
            return
        mark, source_dir = marks[copy.target.name]
        if mark not in copy.target.read_text(encoding="utf-8", errors="replace"):
            raise SyncError(
                f"{self.shown(copy.target)} is a module of the plugin, not a copy of "
                f"{source_dir / copy.target.name}; rename one of them"
            )

    @staticmethod
    def _vendored_modules(plugins: Path) -> set[Path]:
        """Copies of vendored modules; a same-name file without the mark is the plugin's own."""
        return {
            path
            for group in VENDORED
            for name in group.names
            for path in plugins.glob(f"*/src/*/{name}")
            if group.mark in path.read_text(encoding="utf-8", errors="replace")
        }

    @staticmethod
    def _vendored_data() -> set[str]:
        return {name for group in VENDORED for name in group.data_names}

    def _vendored_copies(self, users: dict[str, list[str]]) -> list[Copy]:
        found: list[Copy] = []
        for group in VENDORED:
            plugins = users[group.users_key]
            for plugin in plugins:
                self._require_plugin(plugin, f'"{group.users_key}"')
            for name in group.names if plugins else ():
                text = self._vendored_source(group, name).encode("utf-8")
                found += [
                    Copy(group.label, plugin, text, self._package(plugin) / name)
                    for plugin in plugins
                ]
            for name in group.data_names if plugins else ():
                path = self._root / group.source_dir / name
                try:
                    content = path.read_bytes()
                except OSError as error:
                    raise SyncError(f"{group.source_dir / name} cannot be read: {error}") from error
                found += [
                    Copy(
                        group.label,
                        plugin,
                        content,
                        self._root / "plugins" / plugin / DATA_DIR / name,
                    )
                    for plugin in plugins
                ]
        return found

    def _vendored_source(self, group: Vendored, name: str) -> str:
        path = self._root / group.source_dir / name
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            raise SyncError(f"{group.source_dir / name} cannot be read: {error}") from error
        if group.mark not in text:
            raise SyncError(
                f"{group.source_dir / name} must say where its source lives: {group.mark}"
            )
        return text

    def _page_copies(self, plugins: list[str]) -> list[Copy]:
        if not plugins:
            return []
        page = self.built_page()
        helper_text = self._page_file(HELPER)
        if HELPER_MARK not in helper_text:
            raise SyncError(f"{PAGE_DIR / HELPER} must say where its source lives: {HELPER_MARK}")
        helper = helper_text.encode("utf-8")
        found: list[Copy] = []
        for plugin in plugins:
            page_copy = self._root / "plugins" / plugin / PAGE_COPY
            found.append(Copy("review page", plugin, page, page_copy))
            found.append(Copy("review page", plugin, helper, self._package(plugin) / HELPER))
        return found

    def built_page(self) -> bytes:
        """The frame with the stylesheet and the script written into it, so it opens from disk."""
        page = self._page_file(PAGE_SHELL)
        for marker, name in PAGE_PARTS:
            part = self._page_file(name)
            if "</script" in part.lower() or "</style" in part.lower():
                raise SyncError(f"{PAGE_DIR / name} closes its own tag, so it cannot be inlined")
            if page.count(marker) != 1:
                raise SyncError(f"{PAGE_DIR / PAGE_SHELL} must hold {marker} exactly once")
            page = page.replace(marker, part.rstrip("\n"))
        return page.encode("utf-8")

    def _page_file(self, name: str) -> str:
        path = self._root / PAGE_DIR / name
        try:
            return path.read_text(encoding="utf-8")
        except OSError as error:
            raise SyncError(f"{PAGE_DIR / name} cannot be read: {error}") from error

    def _package(self, plugin: str) -> Path:
        source = self._root / "plugins" / plugin / "src"
        packages = sorted(path.parent for path in source.glob("*/__init__.py"))
        if len(packages) != 1:
            raise SyncError(
                f"plugin {plugin} takes a vendored module, so plugins/{plugin}/src "
                f"must hold exactly one package; it holds {len(packages)}"
            )
        return packages[0]

    def _load_consumers(self) -> dict[str, list[str]]:
        path = self._root / CONSUMERS
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise SyncError(f"{CONSUMERS} is missing") from error
        except (OSError, ValueError) as error:
            raise SyncError(f"{CONSUMERS} cannot be read: {error}") from error
        if not isinstance(data, dict):
            raise SyncError(f"{CONSUMERS} must hold a JSON object of contract name to plugin list")
        for contract, plugins in data.items():
            if not isinstance(plugins, list) or not plugins:
                raise SyncError(f"{CONSUMERS}: {contract} needs a non-empty list of plugin names")
            if not all(isinstance(name, str) and name for name in plugins):
                raise SyncError(f"{CONSUMERS}: {contract} lists a plugin name that is not text")
            if len(set(plugins)) != len(plugins):
                raise SyncError(f"{CONSUMERS}: {contract} lists a plugin twice")
        return data


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report drift and write nothing")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    try:
        sync = ContractSync(args.root)
        if not args.check:
            for path in sync.apply():
                print(f"copied {sync.shown(path)}")
        problems = sync.drift()
    except (SyncError, ValueError, OSError) as error:
        print(f"sync_contracts: {error}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"contract drift: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
