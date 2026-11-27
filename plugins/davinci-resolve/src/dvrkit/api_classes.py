"""Classify Resolve scripting methods as read, write, navigate or banned, from the stubs."""

from __future__ import annotations

import ast
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast, get_args

from dvrkit.cli_io import read_capped_text
from dvrkit.paths import DATA_DIR
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict

# The guard loads this module on every call, so argparse and hashlib, which only the generator
# needs, are imported where the generator uses them.
if TYPE_CHECKING:
    import argparse

ApiClass = Literal["read", "write", "navigate", "banned"]
API_CLASSES: tuple[str, ...] = get_args(ApiClass)

DEFAULT_STUBS = Path("/opt/resolve/Developer/Scripting/DaVinciResolveScript.pyi")
DEFAULT_TABLE = DATA_DIR / "api_classes.json"

# Navigation and housekeeping calls that change no project; read mode lets exactly these through.
NAVIGATE_NAMES = frozenset(
    {
        "OpenPage",
        "GotoRootFolder",
        "GotoParentFolder",
        "SetCurrentTimeline",
        "SetCurrentFolder",
        "SetCurrentTimecode",
        "SetCurrentStillAlbum",
        "RevealInStorage",
        "RefreshFolders",
        "RefreshLUTList",
        "SaveProject",
        "StopRendering",
    }
)

# The crashes were measured on Resolve Studio 21.1.1.10. Fusion is banned because its calls
# cannot be classified.
BANNED_REASONS: Mapping[str, str] = {
    "Quit": "closes Resolve and can lose unsaved work",
    "CloseProject": "closes the project someone may be editing",
    "ArchiveProject": "crashed Resolve (SIGSEGV) on a closed project",
    "RenderWithQuickExport": "crashed Resolve (SIGABRT, reproduced)",
    "DisableBackgroundTasksForCurrentResolveSession": "has no undo short of restarting Resolve",
    "Fusion": "hands out a Fusion object whose calls this guard cannot classify",
}
BANNED_NAMES = frozenset(BANNED_REASONS)
BANNED_PREFIXES = ("Delete",)
DELETE_REASON = "deleting is the user's job here"
READ_PREFIXES = ("Get", "Is")
WRITE_PREFIXES = (
    "Add",
    "Analyze",
    "Append",
    "Apply",
    "Assign",
    "Auto",
    "Clear",
    "Convert",
    "Copy",
    "Create",
    "Detect",
    "Duplicate",
    "Encrypt",
    "Export",
    "Finalize",
    "Flatten",
    "Grab",
    "Import",
    "Insert",
    "Link",
    "Load",
    "Move",
    "Normalize",
    "Perform",
    "Remove",
    "Replace",
    "Reset",
    "Restore",
    "Save",
    "Select",
    "Set",
    "Smart",
    "Stabilize",
    "Start",
    "Stop",
    "Transcribe",
    "Unlink",
    "Update",
)


@dataclass(frozen=True)
class Override:
    api_class: ApiClass
    reason: str


# Names no prefix rule covers; a new Resolve build with another such name fails the coverage test.
HAND_DECISIONS: Mapping[str, Override] = {
    "GenerateSpeech": Override("write", "creates a media pool item through the Speech Generator"),
    "MonitorGrowingFile": Override("write", "changes how a clip is tracked; no read-only use"),
    "OpenFolder": Override("navigate", "opens a project library folder and changes no project"),
    "RegenerateMagicMask": Override("write", "recomputes the mask of a clip"),
    "RelinkClips": Override("write", "points clips at another folder, with no undo"),
    "RenameFusionCompByName": Override("write", "renames a Fusion composition"),
    "RenameVersionByName": Override("write", "renames a colour version"),
    "ValidateDCTL": Override("read", "checks DCTL source text and changes nothing"),
}


class UnclassifiedNamesError(ValueError):
    """The stubs hold method names that no rule and no hand decision classifies."""

    def __init__(self, names: Sequence[str]) -> None:
        self.names = tuple(sorted(names))
        super().__init__(
            "unclassified Resolve method names: "
            + ", ".join(self.names)
            + "; add a prefix rule or a HAND_DECISIONS entry with a reason"
        )


def _check_name(name: object) -> str:
    if not isinstance(name, str) or not name:
        raise ValueError(f"method name must be a non-empty string, got {name!r}")
    return name


def _has_prefix(name: str, prefixes: Sequence[str]) -> bool:
    # A lowercase letter after the prefix means another word ("IsolateVoice" is not "Is" + a word).
    return any(
        name.startswith(prefix) and not name[len(prefix) :][:1].islower() for prefix in prefixes
    )


def classify_by_rule(name: str) -> ApiClass | None:
    """Apply the prefix and exact-name rules; None means a person has to decide."""
    _check_name(name)
    if name in BANNED_NAMES or _has_prefix(name, BANNED_PREFIXES):
        return "banned"
    if name in NAVIGATE_NAMES:
        return "navigate"
    if _has_prefix(name, READ_PREFIXES):
        return "read"
    if _has_prefix(name, WRITE_PREFIXES):
        return "write"
    return None


def classify(name: str) -> ApiClass | None:
    hand = HAND_DECISIONS.get(_check_name(name))
    return hand.api_class if hand else classify_by_rule(name)


def banned_reason(name: str) -> str:
    """Why a banned name is off limits; only Delete* names are banned without a listed reason."""
    return BANNED_REASONS.get(_check_name(name), DELETE_REASON)


def parse_stub(text: str) -> dict[str, frozenset[str]]:
    """Map each stub class that declares methods to its public method names."""
    if not isinstance(text, str):
        raise TypeError(f"stub text must be str, got {type(text).__name__}")
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        raise ValueError(f"stub text is not valid Python: {error}") from error
    found: dict[str, frozenset[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        methods = frozenset(
            member.name
            for member in node.body
            if isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef)
            and not member.name.startswith("_")
        )
        if methods:
            found[node.name] = methods
    return found


def _text_field(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"api class table needs a non-empty text field {key!r}")
    return value


def _class_value(value: object, where: str) -> ApiClass:
    if value not in API_CLASSES:
        raise ValueError(f"{where}: {value!r} is not one of {', '.join(API_CLASSES)}")
    return cast(ApiClass, value)


@dataclass(frozen=True)
class ApiClassTable:
    resolve_version: str
    stub_sha256: str
    names: Mapping[str, ApiClass]
    overrides: Mapping[str, Override]

    def class_of(self, name: str) -> ApiClass | None:
        return self.names.get(_check_name(name))

    def lookup(self, name: str) -> ApiClass | None:
        """The table first; the rules cover names that a newer Resolve build added."""
        return self.class_of(name) or classify(name)

    def to_json(self) -> str:
        payload = {
            "resolve_version": self.resolve_version,
            "stub_sha256": self.stub_sha256,
            "names": dict(sorted(self.names.items())),
            "overrides": {
                name: {"class": o.api_class, "reason": o.reason}
                for name, o in sorted(self.overrides.items())
            },
        }
        return json.dumps(payload, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> ApiClassTable:
        try:
            data = loads_strict(text)
        except ValueError as error:
            raise ValueError(f"api class table is not valid JSON: {clipped(str(error))}") from error
        if not isinstance(data, dict):
            raise ValueError("api class table must be a JSON object")
        raw_names, raw_overrides = data.get("names"), data.get("overrides")
        if not isinstance(raw_names, dict) or not isinstance(raw_overrides, dict):
            raise ValueError("api class table needs 'names' and 'overrides' objects")
        names = {_check_name(k): _class_value(v, f"names.{k}") for k, v in raw_names.items()}
        overrides: dict[str, Override] = {}
        for name, entry in raw_overrides.items():
            if not isinstance(entry, dict) or not isinstance(entry.get("reason"), str):
                raise ValueError(f"overrides.{name} needs a class and a reason")
            api_class = _class_value(entry.get("class"), f"overrides.{name}")
            if names.get(name) != api_class:
                raise ValueError(f"overrides.{name} disagrees with names.{name}")
            overrides[name] = Override(api_class, entry["reason"])
        return cls(
            _text_field(data, "resolve_version"), _text_field(data, "stub_sha256"), names, overrides
        )

    @classmethod
    def load(cls, path: Path = DEFAULT_TABLE) -> ApiClassTable:
        try:
            return cls.from_json(read_capped_text(path))
        except OSError as error:
            raise ValueError(f"cannot read api class table {path}: {error}") from error


def build_table(stub_text: str, resolve_version: str) -> ApiClassTable:
    """Classify every method name in the stubs, or fail naming the ones nobody classified."""
    if not resolve_version:
        raise ValueError("resolve_version must not be empty")
    all_names = sorted({name for methods in parse_stub(stub_text).values() for name in methods})
    classes = {name: classify(name) for name in all_names}
    missing = [name for name, api_class in classes.items() if api_class is None]
    if missing:
        raise UnclassifiedNamesError(missing)
    import hashlib

    return ApiClassTable(
        resolve_version=resolve_version,
        stub_sha256=hashlib.sha256(stub_text.encode("utf-8")).hexdigest(),
        names={name: api_class for name, api_class in classes.items() if api_class},
        overrides={name: HAND_DECISIONS[name] for name in all_names if name in HAND_DECISIONS},
    )


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    import argparse

    parser = argparse.ArgumentParser(description="Regenerate data/api_classes.json from the stubs.")
    parser.add_argument("--stubs", type=Path, default=DEFAULT_STUBS)
    parser.add_argument("--out", type=Path, default=DEFAULT_TABLE)
    parser.add_argument("--resolve-version", help="build label; defaults to the one in --out")
    parser.add_argument("--check", action="store_true", help="compare only, write nothing")
    return parser.parse_args(argv)


def _known_version(args: argparse.Namespace) -> str:
    if args.resolve_version:
        return str(args.resolve_version)
    try:
        return ApiClassTable.load(args.out).resolve_version
    except ValueError as error:
        raise ValueError(f"pass --resolve-version ({error})") from error


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    try:
        stub_text = args.stubs.read_text(encoding="utf-8")
        table = build_table(stub_text, _known_version(args))
        rendered = table.to_json()
        if args.check:
            current = args.out.read_text(encoding="utf-8") if args.out.is_file() else ""
            if current != rendered:
                print(
                    f"api class table drift: {args.out} differs from {args.stubs}", file=sys.stderr
                )
                return 1
            return 0
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    except (OSError, ValueError) as error:
        print(f"gen_api_classes: {error}", file=sys.stderr)
        return 2
    print(f"wrote {args.out} ({len(table.names)} names, {len(table.overrides)} hand decisions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
