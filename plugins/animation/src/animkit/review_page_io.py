"""The review page of a film: each plugin writes its own section into review/data/, and the page.

The source lives in contracts/review-page/ and tools/sync_contracts.py copies it into every plugin
that writes a section, so a change goes to the source and never to a copy.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO, Literal, get_args

LOG = logging.getLogger(__name__)

CONTRACT_VERSION = "0.12.0"
SECTIONS = ("drama", "fal", "animation", "resolve")
PAGE_NAME = "index.html"
# In a plugin's copy this is plugins/<plugin>/data/review-page/index.html, built by the sync tool.
BUNDLED_PAGE = Path(__file__).resolve().parents[2] / "data" / "review-page" / PAGE_NAME
_DATA_HEAD = "window.REVIEW_DATA = window.REVIEW_DATA || {};\n"
# The page is always at <film>/review.html; the mark tells a generated file from the user's own.
ROOT_NAME = "review.html"
ROOT_MARK = "<!-- mozg-video review entry: generated, safe to delete -->"
ROOT_ENTRY = (
    "<!doctype html>\n"
    f"{ROOT_MARK}\n"
    '<html lang="en"><head><meta charset="utf-8">'
    '<meta http-equiv="refresh" content="0; url=review/index.html">'
    "<title>Film review</title></head>\n"
    '<body><p><a href="review/index.html">Open the film review</a></p></body></html>\n'
)
REFRESH_DIR = "refresh"
HOOK_LOG = "refresh.log"
_HOOK_LOG_LIMIT = 64_000
# A file up to this size is stamped by its content, a larger one (a render) by size and time.
_STAMP_CONTENT_LIMIT = 2_000_000
# A hook looks at the most recently refreshed films, and at no more folders per level than this.
_HOOK_FILMS = 3
_HOOK_SCAN_WIDTH = 200
_HOOK_PAYLOAD_LIMIT = 4_000_000
# A gate names an approval file too, so it stays a plain name; a merged gate is written G3+G4+G5.
_GATE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,39}")
# A gate message holds at most a whole script with its checks; anything longer is a wrong file.
_MESSAGE_LIMIT = 256_000
# The pattern and bound of the schema's shot ids, so a row never names a shot the page cannot link.
_SHOT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
# A QC note is a line beside the row; the judge's full evidence stays in the journal.
_QC_NOTE_LIMIT = 300

QcSeverity = Literal["fyi", "issue", "blocker"]
QcDisposition = Literal["open", "will_fix", "best_possible", "creative_intent"]
QcSource = Literal["judge", "agent", "user", "check"]
QcDecider = Literal["user", "agent", "none"]
QC_SEVERITIES: tuple[str, ...] = get_args(QcSeverity)
QC_DISPOSITIONS: tuple[str, ...] = get_args(QcDisposition)
QC_SOURCES: tuple[str, ...] = get_args(QcSource)
QC_DECIDERS: tuple[str, ...] = get_args(QcDecider)


class ReviewPageError(Exception):
    """The review folder or the bundled page cannot be used; the message says which and why."""


def require_gate_id(gate: str) -> str:
    if not isinstance(gate, str) or not _GATE_ID.fullmatch(gate):
        raise ValueError(
            "a gate is a plain name of letters, digits, '.', '_', '+' and '-', such as G3, "
            f"G3+G4+G5 or fal-plan, got {gate!r}"
        )
    return gate


@dataclass(frozen=True)
class Gate:
    """The gate a section is written for, what it asks to approve, and the whole gate message,
    which the page shows so that the chat keeps only a short summary."""

    id: str
    asks: str
    message: str | None = None

    def __post_init__(self) -> None:
        require_gate_id(self.id)
        if not isinstance(self.asks, str) or not self.asks.strip():
            raise ValueError(f"what the gate asks needs words, got {self.asks!r}")
        if self.message is not None and (
            not isinstance(self.message, str) or not self.message.strip()
        ):
            raise ValueError("a gate message needs words")

    @classmethod
    def of(cls, gate: str | None, asks: str | None, message: Path | None = None) -> Gate | None:
        """The gate a run names with --gate, --asks and --message; the first two go together."""
        if gate is None and asks is None:
            if message is not None:
                raise ValueError("--message goes with --gate and --asks")
            return None
        if gate is None or not gate.strip() or asks is None or not asks.strip():
            raise ValueError("--gate and --asks go together: the gate and what it asks to approve")
        return cls(gate, asks, None if message is None else _read_message(message))

    def as_dict(self) -> dict[str, object]:
        found: dict[str, object] = {"id": self.id, "asks": " ".join(self.asks.split())}
        if self.message is not None:
            found["message"] = self.message.strip("\n")
        return found


@dataclass(frozen=True)
class QcAttempt:
    """The submission of a step that a finding was made on: the N of `<step>-tN`."""

    step: str
    n: int

    def __post_init__(self) -> None:
        if not isinstance(self.step, str) or not _SHOT_ID.fullmatch(self.step):
            raise ValueError(
                f"a QC attempt names its step by its id (letters, digits, '.', '_', '-'), "
                f"got {self.step!r}"
            )
        if isinstance(self.n, bool) or not isinstance(self.n, int) or self.n < 1:
            raise ValueError(f"a QC attempt counts submissions from 1, got {self.n!r}")


@dataclass(frozen=True)
class QcRow:
    """One QC finding of a shot as the page lists it, with the values of the QC record that the
    ledger and the manifest carry; a new finding is open and nobody has decided it."""

    shot: str
    code: str
    severity: QcSeverity
    source: QcSource
    disposition: QcDisposition = "open"
    decided_by: QcDecider = "none"
    note: str | None = None
    attempt: QcAttempt | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.shot, str) or not _SHOT_ID.fullmatch(self.shot):
            raise ValueError(
                f"a QC row names a shot by its id (letters, digits, '.', '_', '-'), "
                f"got {self.shot!r}"
            )
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError(f"a QC row needs the code that raised it, got {self.code!r}")
        _require_choice("severity", self.severity, QC_SEVERITIES)
        _require_choice("disposition", self.disposition, QC_DISPOSITIONS)
        _require_choice("source", self.source, QC_SOURCES)
        _require_choice("decided_by", self.decided_by, QC_DECIDERS)
        if self.note is not None:
            _require_note(self.note)
        if self.attempt is not None and not isinstance(self.attempt, QcAttempt):
            raise ValueError(f"a QC row's attempt is a QcAttempt, got {self.attempt!r}")

    def as_dict(self) -> dict[str, object]:
        found: dict[str, object] = {
            "shot": self.shot,
            "code": " ".join(self.code.split()),
            "severity": self.severity,
            "disposition": self.disposition,
            "source": self.source,
            "decided_by": self.decided_by,
        }
        if self.attempt is not None:
            found["attempt"] = {"step": self.attempt.step, "n": self.attempt.n}
        if self.note is not None:
            found["note"] = " ".join(self.note.split())
        return found


def with_qc(document: Mapping[str, object], rows: Iterable[QcRow]) -> dict[str, object]:
    """The section document with its QC rows; one that has rows already is refused, not merged."""
    if "qc" in document:
        raise ValueError(
            f"the {document.get('section')!r} section already carries QC rows; "
            "collect them once and add them once"
        )
    found = list(rows)
    for row in found:
        if not isinstance(row, QcRow):
            raise ValueError(f"QC rows are QcRow values, got {type(row).__name__}")
    blockers = sum(1 for row in found if row.severity == "blocker" and row.disposition == "open")
    LOG.info(
        "the %s section carries %d QC rows, %d of them open blockers",
        document.get("section"),
        len(found),
        blockers,
    )
    return {**document, "qc": [row.as_dict() for row in found]}


@dataclass(frozen=True)
class ReviewFolder:
    """The review/ folder of a film: index.html, data/<section>.js, sketches/ and approved/."""

    root: Path

    def __post_init__(self) -> None:
        if not self.root.is_absolute():
            raise ValueError(f"the review folder must be an absolute path, got {str(self.root)!r}")

    @classmethod
    def of_film(cls, film: Path) -> ReviewFolder:
        return cls(film / "review")

    @property
    def page(self) -> Path:
        return self.root / PAGE_NAME

    @property
    def root_entry(self) -> Path:
        return self.root.parent / ROOT_NAME

    def data_file(self, section: str) -> Path:
        _require_section(section)
        return self.root / "data" / f"{section}.js"

    def refresh_file(self, section: str) -> Path:
        _require_section(section)
        return self.root / REFRESH_DIR / f"{section}.json"

    def ensure_root_entry(self) -> Path:
        """Write <film>/review.html, which forwards to review/index.html; a file there that this
        helper did not write is refused, never replaced."""
        target = self.root_entry
        try:
            if target.is_file():
                with target.open("rb") as stream:
                    head = stream.read(512)
                if ROOT_MARK.encode() not in head:
                    raise ReviewPageError(
                        f"{target} exists and is not the generated review entry, so it is left "
                        "alone; move it away, or open review/index.html directly"
                    )
                if target.read_text(encoding="utf-8") == ROOT_ENTRY:
                    return target
            _replace(target, ROOT_ENTRY.encode("utf-8"))
        except OSError as error:
            raise ReviewPageError(f"{target} cannot be written: {error}") from error
        LOG.info("wrote the review entry %s", target)
        return target

    def open_gate(self, section: str) -> Gate | None:
        """The gate the section on disk names, so a refresh keeps an open gate on the page."""
        try:
            text = self.data_file(section).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as error:
            LOG.warning("the %s section cannot be read for its gate: %s", section, error)
            return None
        _, found, body = text.partition(f"window.REVIEW_DATA.{section} = ")
        try:
            gate = json.loads(body.rstrip().removesuffix(";")).get("gate") if found else None
            return None if gate is None else Gate(gate["id"], gate["asks"], gate.get("message"))
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            LOG.warning("the gate of the %s section is unreadable: %s", section, error)
            return None

    def remember(self, section: str, args: Mapping[str, object], files: Iterable[Path]) -> None:
        """Record what the section was built from, so a hook can rebuild it when a file changes."""
        listed = tuple(files)
        record = RefreshRecord(section, dict(args), listed, stamp_of(listed), stamp_of(listed))
        _replace(self.refresh_file(section), record.as_json().encode("utf-8"))

    def recorded(self, section: str) -> RefreshRecord | None:
        """The record of the section with the stamp of its files now; None when none was made."""
        try:
            raw = json.loads(self.refresh_file(section).read_text(encoding="utf-8"))
            files = tuple(Path(each) for each in raw["files"])
            return RefreshRecord(
                section, dict(raw["args"]), files, str(raw["stamp"]), stamp_of(files)
            )
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as error:
            LOG.warning("the refresh record of %s is unreadable: %s", section, error)
            return None

    def settle(self, record: RefreshRecord) -> None:
        """Mark the files as looked at, whether or not the rebuild worked, so a broken input is
        tried once and not again on every tool call."""
        _replace(
            self.refresh_file(record.section),
            replace(record, stamp=record.current).as_json().encode("utf-8"),
        )

    def log_failure(self, message: str) -> None:
        """A line in review/refresh.log; a hook has no one to tell, and the file stays small."""
        target = self.root / HOOK_LOG
        try:
            if target.is_file() and target.stat().st_size > _HOOK_LOG_LIMIT:
                target.unlink()
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as stream:
                stream.write(f"{message}\n")
        except OSError as error:
            LOG.warning("the refresh log %s cannot be written: %s", target, error)

    def link(self, file: Path) -> str:
        """A file as the page links it: relative to review/, with forward slashes."""
        if not file.is_absolute():
            raise ValueError(f"a linked file must be an absolute path, got {str(file)!r}")
        return Path(os.path.relpath(file, self.root)).as_posix()

    def write(
        self, section: str, document: Mapping[str, object], page: Path = BUNDLED_PAGE
    ) -> Path:
        """Write one section, refresh index.html and review.html, and return index.html."""
        _require_section(section)
        if document.get("section") != section:
            raise ValueError(
                f"the document holds the section {document.get('section')!r}, not {section!r}"
            )
        try:
            shell = page.read_bytes()
        except OSError as error:
            raise ReviewPageError(f"the bundled page {page} cannot be read: {error}") from error
        # Before any write, so a foreign review.html leaves the folder as it was.
        self.ensure_root_entry()
        body = json.dumps(document, ensure_ascii=False, indent=1)
        script = f"{_DATA_HEAD}window.REVIEW_DATA.{section} = {body};\n"
        try:
            _replace(self.data_file(section), script.encode("utf-8"))
            if not self.page.is_file() or self.page.read_bytes() != shell:
                _replace(self.page, shell)
                LOG.info("refreshed %s from %s", self.page, page)
        except OSError as error:
            raise ReviewPageError(f"{self.root} cannot be written: {error}") from error
        LOG.info("wrote the %s section of %s", section, self.page)
        return self.page


@dataclass(frozen=True)
class RefreshRecord:
    """What a section was built from: the CLI arguments that rebuild it, the files they read, and
    the stamp of those files at the last look (`current` is their stamp now)."""

    section: str
    args: dict[str, object]
    files: tuple[Path, ...]
    stamp: str
    current: str

    @property
    def stale(self) -> bool:
        return self.stamp != self.current

    def as_json(self) -> str:
        found = {
            "section": self.section,
            "args": self.args,
            "files": [str(each) for each in self.files],
            "stamp": self.stamp,
        }
        return json.dumps(found, indent=1) + "\n"


def stamp_of(files: Iterable[Path]) -> str:
    """A fingerprint of the files: their content when small, size and time when large; a file
    that is not there counts as missing, so its appearance changes the stamp."""
    digest = hashlib.sha256()
    for file in sorted({str(each) for each in files}):
        try:
            info = os.stat(file)
            if info.st_size <= _STAMP_CONTENT_LIMIT:
                with open(file, "rb") as stream:
                    detail = hashlib.sha256(stream.read()).hexdigest()
            else:
                detail = f"{info.st_size}:{info.st_mtime_ns}"
        except OSError:
            detail = "missing"
        digest.update(f"{file}|{detail}\n".encode())
    return digest.hexdigest()


def _children(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            names = [
                entry for entry in entries if entry.is_dir() and not entry.name.startswith(".")
            ]
    except OSError:
        return []
    if len(names) > _HOOK_SCAN_WIDTH:
        return []
    return [Path(entry.path) for entry in names if entry.name != "node_modules"]


def active_films(cwd: Path | None, touched: Iterable[Path]) -> list[Path]:
    """The films a tool call may have changed inputs of: a film folder (one with review/refresh/)
    that holds the edited files or the working folder, or lies one or two levels below it.
    The most recently refreshed come first, and only a few are kept."""
    starts = [each.parent for each in touched if each.is_absolute()]
    if cwd is not None:
        starts.append(cwd)
    candidates: list[Path] = []
    for start in starts:
        candidates.extend([start, *start.parents])
    if cwd is not None:
        for child in _children(cwd):
            candidates.append(child)
            candidates.extend(_children(child))
    ranked: dict[Path, float] = {}
    for film in candidates:
        try:
            ranked[film] = (film / "review" / REFRESH_DIR).stat().st_mtime
        except OSError:
            continue
    return sorted(ranked, key=lambda film: ranked[film], reverse=True)[:_HOOK_FILMS]


Rebuild = Callable[[ReviewFolder, Mapping[str, object]], None]


def refresh_films(section: str, films: Iterable[Path], rebuild: Rebuild) -> int:
    """Rebuild the section of each film whose recorded files changed; returns how many were
    rebuilt. A failure goes to the film's review/refresh.log and never out of here."""
    done = 0
    for film in films:
        folder = ReviewFolder.of_film(film)
        record = folder.recorded(section)
        if record is None or not record.stale:
            continue
        try:
            rebuild(folder, record.args)
            done += 1
            LOG.info("refreshed the %s section of %s", section, film)
        # A hook must never fail the tool call, whatever a plugin's own rebuild raises.
        except Exception as error:
            LOG.warning("the %s section of %s was not refreshed: %s", section, film, error)
            folder.log_failure(f"{section}: {type(error).__name__}: {error}")
        try:
            # A failed rebuild leaves its record stale; this marks the inputs as looked at.
            folder.settle(folder.recorded(section) or record)
        except OSError as error:
            LOG.warning("the refresh record of %s cannot be settled: %s", film, error)
    return done


def hook_payload(stream: BinaryIO) -> tuple[Path | None, list[Path]]:
    """The working folder and the edited files of a PostToolUse payload; (None, []) for input
    that is not one, since a hook has nothing to say about it."""
    try:
        payload = json.loads(stream.read(_HOOK_PAYLOAD_LIMIT))
        cwd = payload.get("cwd")
        given = payload.get("tool_input") or {}
        names = [given.get("file_path"), given.get("notebook_path")]
    except (ValueError, AttributeError, TypeError):
        return None, []
    folder = Path(cwd) if isinstance(cwd, str) and os.path.isabs(cwd) else None
    return folder, [Path(each) for each in names if isinstance(each, str)]


def run_refresh_hook(section: str, rebuild: Rebuild, stream: BinaryIO) -> int:
    """The body of a plugin's refresh hook: always exit 0, print nothing, open nothing."""
    cwd, touched = hook_payload(stream)
    refresh_films(section, active_films(cwd, touched), rebuild)
    return 0


def open_page(page: Path) -> bool:
    """Open the page in the desktop's browser without waiting for it; False when nothing can."""
    opener = shutil.which("open" if sys.platform == "darwin" else "xdg-open")
    if opener is None:
        LOG.warning("no browser opener found, so %s is not opened", page)
        return False
    try:
        subprocess.Popen(
            [opener, str(page)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as error:
        LOG.warning("%s could not open %s: %s", opener, page, error)
        return False
    return True


def _replace(target: Path, data: bytes) -> None:
    # A browser may reload the page at any moment; a rename never shows it half written.
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _read_message(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"the gate message {path} cannot be read: {error}") from error
    if len(text) > _MESSAGE_LIMIT:
        raise ValueError(
            f"the gate message {path} holds {len(text)} characters; the limit is {_MESSAGE_LIMIT}"
        )
    if not text.strip():
        raise ValueError(f"the gate message {path} is empty")
    return text


def _require_choice(field: str, value: object, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ValueError(f"a QC row's {field} is one of {', '.join(choices)}, got {value!r}")


def _require_note(note: object) -> None:
    if not isinstance(note, str) or not note.strip():
        raise ValueError(f"a QC note needs words, or none at all, got {note!r}")
    length = len(" ".join(note.split()))
    if length > _QC_NOTE_LIMIT:
        raise ValueError(
            f"a QC note is one short line of at most {_QC_NOTE_LIMIT} characters, "
            f"got {length}; the rest belongs in the journal"
        )


def _require_section(section: str) -> None:
    if section not in SECTIONS:
        raise ValueError(f"the section must be one of {', '.join(SECTIONS)}, got {section!r}")
