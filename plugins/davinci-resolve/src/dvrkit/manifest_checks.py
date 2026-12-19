"""The checks a JSON Schema cannot make on an assembly manifest: references, ranges and files."""

from __future__ import annotations

import errno
import hashlib
import logging
import stat
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Literal, cast

from dvrkit.manifest_timeline import Placement, ShotTiming, place
from dvrkit.report import and_more, clipped, quoted
from dvrkit.validate import require_text

logger = logging.getLogger("dvrkit.manifest_checks")

Level = Literal["warn", "fail"]
Obj = Mapping[str, object]

HASH_PREFIX = 12
# Only these statuses promise a file on disk; a planned, missing or refused entry has none yet.
_PRESENT_STATUSES = ("ok", "stale")


@dataclass(frozen=True)
class Finding:
    """One problem a check found; `path` is a JSON Pointer into the manifest, "" for all of it."""

    level: Level
    code: str
    path: str
    message: str

    def __post_init__(self) -> None:
        if self.level not in ("warn", "fail"):
            raise ValueError(f"level must be 'warn' or 'fail', got {self.level!r}")
        require_text(self.code, "code")
        if not isinstance(self.path, str):
            raise ValueError(f"path must be a text, got {self.path!r}")
        require_text(self.message, "message")
        object.__setattr__(self, "message", clipped(self.message))


def _number_text(value: float) -> str:
    """Seconds and frames as a person writes them: 1.8 and not 1.7999999999999998."""
    if isinstance(value, int):
        return str(value)
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _text(entry: Obj, key: str) -> str | None:
    value = entry.get(key)
    return value if isinstance(value, str) else None


def _number(entry: Obj, key: str) -> float | None:
    value = entry.get(key)
    return None if isinstance(value, bool) or not isinstance(value, int | float) else value


def _texts(entry: Obj, key: str) -> list[str]:
    value = entry.get(key)
    return [each for each in value if isinstance(each, str)] if isinstance(value, list) else []


def _is_insert(shot: Obj) -> bool:
    return "insert_over" in shot


def _objects(value: object) -> list[Obj]:
    # The document has passed the schema, so a section is a list of objects.
    return cast("list[Obj]", value) if isinstance(value, list) else []


def _media_root(document: Obj) -> str | None:
    if "project" not in document:
        return None
    project = document["project"]
    if not isinstance(project, Mapping):
        raise ValueError(f"project must be an object, got {quoted(project)}")
    if "media_root" not in project:
        return None
    root = project["media_root"]
    if not isinstance(root, str) or not root:
        raise ValueError(f"project.media_root must be a non-empty text, got {quoted(root)}")
    return root


def _require_manifest(document: object) -> Obj:
    if not isinstance(document, Mapping):
        raise ValueError(f"document must be a manifest object, got {quoted(document)}")
    return document


def _require_base(base: object) -> Path:
    if not isinstance(base, Path):
        raise ValueError(f"base must be a Path, got {quoted(base)}")
    return base


def media_path(document: Obj, base: Path, file: str) -> Path:
    """Where a manifest file lives: a relative path starts at media_root, else at `base`."""
    _require_manifest(document)
    _require_base(base)
    if not isinstance(file, str) or not file:
        raise ValueError(f"file must be a non-empty text, got {quoted(file)}")
    root = _media_root(document)
    # A relative media_root starts at base, and an absolute one or file replaces what is left of it.
    return (base if root is None else base / root) / file


def _climbs_out(file: str) -> bool:
    """True when a relative path reaches above its starting folder; the walk is lexical."""
    path = PurePath(file)
    if path.is_absolute():
        return False
    depth = 0
    for part in path.parts:
        depth += -1 if part == ".." else 1
        if depth < 0:
            return True
    return False


@dataclass(frozen=True)
class _Range:
    """A pair of keys that must run forward, and the code reported when they do not."""

    start: str
    end: str
    code: str


SOURCE_FRAMES = _Range("source_in_frame", "source_out_frame", "shot_range_inverted")
FOOTAGE_SECONDS = _Range("in_s", "out_s", "footage_range_inverted")
WINDOW_SECONDS = _Range("in_s", "out_s", "window_range_inverted")
CUE_SECONDS = _Range("start_s", "end_s", "cue_range_inverted")


class SemanticChecks:
    """What a schema-valid manifest can still get wrong across its own sections."""

    def __init__(self, document: Obj) -> None:
        root = _require_manifest(document)
        project = root.get("project")
        if not isinstance(project, Mapping):
            raise ValueError("semantic checks need a manifest that passed the schema")
        fps = _number(project, "timeline_fps")
        if fps is None:
            raise ValueError("semantic checks need project.timeline_fps, so the schema comes first")
        self._project: Obj = project
        self._fps = fps
        # A cue seen in whole frames rounds half a frame away; the margin also absorbs float noise.
        self._half_frame = 0.5 / fps
        self._shots = _objects(root.get("shots"))
        self._stems = _objects(root.get("stems"))
        self._cues = _objects(root.get("cues"))
        self._shot_first: dict[str, int] = {}
        self._stem_first: dict[str, int] = {}
        self._placement = place([self._timing(shot) for shot in self._shots])
        self._found: list[Finding] = []

    def run(self) -> list[Finding]:
        self._check_project()
        self._shot_first = self._check_unique_ids("shots", "shot_id", self._shots)
        self._stem_first = self._check_unique_ids("stems", "stem_id", self._stems)
        self._check_unique_ids("cues", "cue_id", self._cues)
        self._check_unique_orders()
        self._check_shots()
        self._check_stems()
        self._check_cues()
        self._check_generated_files()
        self._check_media_root_escapes()
        logger.info(
            "semantic checks over %d shot(s), %d stem(s), %d cue(s) found %d problem(s)",
            len(self._shots),
            len(self._stems),
            len(self._cues),
            len(self._found),
        )
        return self._found

    def _report(self, level: Level, code: str, path: str, message: str) -> None:
        self._found.append(Finding(level, code, path, message))

    def _check_project(self) -> None:
        if not float(self._fps).is_integer():
            self._report(
                "warn",
                "fractional_fps",
                "/project/timeline_fps",
                f"timeline_fps {_number_text(self._fps)} is not a whole number, "
                "and the conform counts whole non-drop rates only",
            )
        disclosure = self._project.get("disclosure")
        if not isinstance(disclosure, Mapping) or disclosure.get("ai_generated") is not False:
            return
        generated = [shot for shot in self._shots if shot.get("origin") == "generated"]
        if generated:
            self._report(
                "warn",
                "disclosure_mismatch",
                "/project/disclosure/ai_generated",
                f"ai_generated is false, but shot {quoted(generated[0].get('shot_id'))} "
                f"has origin generated{and_more(len(generated), 1)}",
            )

    def _check_unique_ids(self, section: str, key: str, entries: list[Obj]) -> dict[str, int]:
        """Reports each repeat of an id and gives back where each id first appears."""
        first: dict[str, int] = {}
        for index, entry in enumerate(entries):
            name = _text(entry, key)
            if name is None:
                continue
            if name in first:
                self._report(
                    "fail",
                    "duplicate_id",
                    f"/{section}/{index}/{key}",
                    f"{key} {quoted(name)} already appears at index {first[name]}",
                )
            else:
                first[name] = index
        return first

    def _check_unique_orders(self) -> None:
        first: dict[float, int] = {}
        for index, shot in enumerate(self._shots):
            order = _number(shot, "order")
            if order is None:
                continue
            if order not in first:
                first[order] = index
                continue
            owner = quoted(self._shots[first[order]].get("shot_id"))
            self._report(
                "fail",
                "duplicate_order",
                f"/shots/{index}/order",
                f"order {_number_text(order)} already belongs to shot {owner} "
                f"at index {first[order]}",
            )

    def _check_shots(self) -> None:
        for index, shot in enumerate(self._shots):
            self._check_continuity(index, shot)
            self._check_take(index, shot)
            self._check_fills(index, shot)
            self._check_insert(index, shot, self._placement)
            self._check_range(shot, f"/shots/{index}", SOURCE_FRAMES)
            if shot.get("origin") == "footage":
                self._check_range(shot, f"/shots/{index}", FOOTAGE_SECONDS)
            else:
                self._check_range(shot, f"/shots/{index}", WINDOW_SECONDS)
                self._check_window_length(index, shot)

    def _check_continuity(self, index: int, shot: Obj) -> None:
        name = _text(shot, "continuity_from")
        if name is None:
            return
        path = f"/shots/{index}/continuity_from"
        if name == _text(shot, "shot_id"):
            self._report(
                "fail", "self_continuity", path, f"shot {quoted(name)} cannot continue from itself"
            )
        elif name not in self._shot_first:
            self._report(
                "fail",
                "unknown_reference",
                path,
                f"continuity_from {quoted(name)} names no shot of this manifest",
            )
        elif _is_insert(self._shots[self._shot_first[name]]):
            self._report(
                "fail",
                "continuity_from_insert",
                path,
                f"continuity_from {quoted(name)} names an insert, and nothing continues from "
                "an insert",
            )
        else:
            earlier = _number(self._shots[self._shot_first[name]], "order")
            order = _number(shot, "order")
            if earlier is not None and order is not None and earlier >= order:
                self._report(
                    "warn",
                    "continuity_order",
                    path,
                    f"continues from shot {quoted(name)} at order {_number_text(earlier)}, "
                    f"which is not before order {_number_text(order)}",
                )

    @staticmethod
    def _timing(shot: Obj) -> ShotTiming:
        # The schema requires all of these on a shot; the defaults only keep a damaged entry typed.
        return ShotTiming(
            shot_id=_text(shot, "shot_id") or "",
            order=_number(shot, "order") or 0,
            planned_s=_number(shot, "planned_s") or 0.0,
            insert_over=_text(shot, "insert_over"),
            at_s=_number(shot, "at_s") or 0.0,
        )

    def _check_insert(self, index: int, shot: Obj, placement: Placement) -> None:
        """An insert covers the shots under it, so its anchor, its join and its end must hold."""
        anchor = _text(shot, "insert_over")
        if anchor is None:
            return
        self._check_anchor(index, shot, anchor)
        self._check_join(index, shot)
        span = placement.spans[index]
        if span is not None and span.end_s > placement.length_s + self._half_frame:
            self._report(
                "fail",
                "insert_beyond_timeline",
                f"/shots/{index}/at_s",
                f"insert runs {_number_text(span.start_s)} s to {_number_text(span.end_s)} s, "
                f"past the {_number_text(placement.length_s)} s where the shots end",
            )

    def _check_anchor(self, index: int, shot: Obj, anchor: str) -> None:
        path = f"/shots/{index}/insert_over"
        if anchor == _text(shot, "shot_id"):
            self._report(
                "fail",
                "self_insert",
                path,
                f"shot {quoted(anchor)} cannot be an insert over itself",
            )
        elif anchor not in self._shot_first:
            self._report(
                "fail",
                "unknown_reference",
                path,
                f"insert_over {quoted(anchor)} names no shot of this manifest",
            )
        elif _is_insert(self._shots[self._shot_first[anchor]]):
            self._report(
                "fail",
                "insert_over_insert",
                path,
                f"insert_over {quoted(anchor)} names an insert; an insert is anchored to a shot "
                "that is not one",
            )

    def _check_join(self, index: int, shot: Obj) -> None:
        """An insert joins by a cut and continues from nothing."""
        transition = _text(shot, "transition_in")
        if transition not in (None, "cut"):
            self._report(
                "fail",
                "insert_transition",
                f"/shots/{index}/transition_in",
                f"an insert joins by a cut, and transition_in is {quoted(transition)}",
            )
        continued = _text(shot, "continuity_from")
        if continued is not None:
            self._report(
                "fail",
                "insert_continuity",
                f"/shots/{index}/continuity_from",
                f"an insert continues from nothing, and continuity_from names {quoted(continued)}",
            )

    def _check_take(self, index: int, shot: Obj) -> None:
        """A shot that plays a window of another shot's take must name a shot that has one."""
        name = _text(shot, "take_from")
        if name is None:
            return
        path = f"/shots/{index}/take_from"
        if name == _text(shot, "shot_id"):
            self._report(
                "fail", "self_take", path, f"shot {quoted(name)} cannot take its window from itself"
            )
        elif name not in self._shot_first:
            self._report(
                "fail",
                "unknown_reference",
                path,
                f"take_from {quoted(name)} names no shot of this manifest",
            )
        else:
            self._check_owner(path, shot, name, self._shots[self._shot_first[name]])

    def _check_fills(self, index: int, shot: Obj) -> None:
        """A fill is a generated shot of the main line that plays after the shot it covers."""
        name = _text(shot, "fills")
        if name is None:
            return
        path = f"/shots/{index}/fills"
        if name == _text(shot, "shot_id"):
            self._report("fail", "self_fill", path, f"shot {quoted(name)} cannot fill after itself")
            return
        if name not in self._shot_first:
            self._report(
                "fail",
                "unknown_reference",
                path,
                f"fills {quoted(name)} names no shot of this manifest",
            )
            return
        parent = self._shots[self._shot_first[name]]
        if parent.get("origin") != "generated" or _is_insert(parent) or _text(parent, "fills"):
            self._report(
                "fail",
                "fills_parent",
                path,
                f"fills {quoted(name)} names a shot that is no generated shot of the main line, "
                "or is a fill itself; only a take that is no fill has a kept picture to run short",
            )
        if shot.get("origin") != "generated" or _is_insert(shot):
            self._report(
                "fail",
                "fills_not_generated",
                path,
                f"a fill is a generated shot of the main line, and shot "
                f"{quoted(_text(shot, 'shot_id'))} is not",
            )
        earlier, order = _number(parent, "order"), _number(shot, "order")
        if earlier is not None and order is not None and earlier >= order:
            self._report(
                "fail",
                "fills_order",
                path,
                f"fills shot {quoted(name)} at order {_number_text(earlier)}, which is not before "
                f"order {_number_text(order)}: a fill plays after the shot it covers",
            )

    def _check_owner(self, path: str, shot: Obj, name: str, owner: Obj) -> None:
        origin = owner.get("origin")
        further = _text(owner, "take_from")
        if origin != "generated":
            self._report(
                "fail",
                "take_from_not_generated",
                path,
                f"take_from {quoted(name)} names a {origin} shot, and only a generated shot "
                "has a take",
            )
        elif further is not None:
            self._report(
                "fail",
                "take_from_reuse",
                path,
                f"take_from {quoted(name)} names a shot that itself takes from "
                f"{quoted(further)}; name the shot that has the take",
            )
        else:
            self._check_same_file(path, shot, name, owner)

    def _check_same_file(self, path: str, shot: Obj, name: str, owner: Obj) -> None:
        """A window is of the file of its take, so a shot that lists another file lost the take."""
        for field in ("sha256", "file"):
            ours, theirs = _text(shot, field), _text(owner, field)
            if ours is None or theirs is None:
                continue
            if ours != theirs:
                self._report(
                    "warn",
                    "take_file_differs",
                    path,
                    f"{field} of the shot is not the {field} of shot {quoted(name)}, "
                    "whose take it shows a window of",
                )
            return

    def _check_window_length(self, index: int, shot: Obj) -> None:
        start, end, planned = (
            _number(shot, "in_s"),
            _number(shot, "out_s"),
            _number(shot, "planned_s"),
        )
        if start is None or end is None or planned is None or end <= start:
            return
        if abs((end - start) - planned) > self._half_frame:
            self._report(
                "warn",
                "window_length_differs",
                f"/shots/{index}/planned_s",
                f"planned_s {_number_text(planned)} is not the {_number_text(end - start)} s "
                f"that in_s {_number_text(start)} to out_s {_number_text(end)} span",
            )

    def _check_range(self, entry: Obj, path: str, kind: _Range) -> None:
        start, end = _number(entry, kind.start), _number(entry, kind.end)
        if start is not None and end is not None and end <= start:
            self._report(
                "fail",
                kind.code,
                f"{path}/{kind.end}",
                f"{kind.end} {_number_text(end)} is not after {kind.start} {_number_text(start)}",
            )

    def _planned_end(self, entry: Obj) -> tuple[str, float] | None:
        """The shot an entry points at and its planned length; None for a shot not in the list."""
        name = _text(entry, "shot_id")
        if name not in self._shot_first:
            return None
        planned = _number(self._shots[self._shot_first[name]], "planned_s")
        return None if planned is None else (name, planned)

    def _last_main_shot(self) -> str | None:
        """The shot that ends the film: the last in order that lies over no other."""
        main = [shot for shot in self._shots if shot.get("insert_over") is None]
        orders = [(_number(shot, "order"), _text(shot, "shot_id")) for shot in main]
        known = [(order, name) for order, name in orders if order is not None]
        return max(known, key=lambda pair: pair[0])[1] if known else None

    def _check_stems(self) -> None:
        scenes = {_text(shot, "scene_id") for shot in self._shots}
        for index, stem in enumerate(self._stems):
            name = _text(stem, "shot_id")
            if name is not None and name not in self._shot_first:
                self._report(
                    "fail",
                    "unknown_reference",
                    f"/stems/{index}/shot_id",
                    f"shot_id {quoted(name)} names no shot of this manifest",
                )
            for number, scene in enumerate(_texts(stem, "bed_for")):
                if scene not in scenes:
                    self._report(
                        "fail",
                        "unknown_reference",
                        f"/stems/{index}/bed_for/{number}",
                        f"bed_for {quoted(scene)} names no scene of this manifest's shots",
                    )
            self._check_stem_end(index, stem)
            self._check_lead(index, stem)

    def _check_stem_end(self, index: int, stem: Obj) -> None:
        """A lead moves the whole stem earlier; a tail lets it end that far past its shot."""
        duration = _number(stem, "duration_s")
        target = self._planned_end(stem)
        if duration is None or target is None:
            return
        name, planned = target
        end = (_number(stem, "offset_s") or 0) - (_number(stem, "lead_s") or 0) + duration
        tail = _number(stem, "tail_s") or 0
        if _text(stem, "kind") == "voice" and name == self._last_main_shot():
            # Nothing follows the last shot, so a tail cannot carry the words: the render cuts them.
            if end > planned + self._half_frame:
                self._report(
                    "fail",
                    "stem_beyond_film",
                    f"/stems/{index}/duration_s",
                    f"voice stem ends at {_number_text(end)} s, past the {_number_text(planned)} s "
                    f"of {quoted(name)}, the last shot, so the film ends mid-line: lengthen the "
                    "shot, start the line earlier or shorten it",
                )
            return
        if end > planned + tail + self._half_frame:
            allowed = f" and its {_number_text(tail)} s tail" if tail else ""
            self._report(
                "warn",
                "stem_beyond_shot",
                f"/stems/{index}/duration_s",
                f"stem ends at {_number_text(end)} s, past the {_number_text(planned)} s "
                f"planned for shot {quoted(name)}{allowed}",
            )

    def _stem_start(self, stem: Obj) -> float | None:
        """Where a stem's place begins on the planned timeline, before its lead; a bed's first run
        starts at the first shot of its scenes. None when that place is unknown."""
        scenes = _texts(stem, "bed_for")
        if scenes:
            starts = [
                span.start_s
                for shot, span in zip(self._shots, self._placement.spans, strict=True)
                if span is not None and not _is_insert(shot) and shot.get("scene_id") in scenes
            ]
            return min(starts, default=None)
        offset = _number(stem, "offset_s") or 0.0
        name = _text(stem, "shot_id")
        if name is None:
            return offset
        if name not in self._shot_first:
            return None
        span = self._placement.spans[self._shot_first[name]]
        return None if span is None else span.start_s + offset

    def _check_lead(self, index: int, stem: Obj) -> None:
        lead = _number(stem, "lead_s")
        start = self._stem_start(stem)
        if not lead or start is None or lead <= start + self._half_frame:
            return
        early = _number_text(lead - start)
        self._report(
            "warn",
            "stem_lead_clamped",
            f"/stems/{index}/lead_s",
            f"a lead of {_number_text(lead)} s would start the stem {early} s before the "
            f"timeline: it starts at frame 0 and its file plays from {early} s",
        )

    def _check_cues(self) -> None:
        for index, cue in enumerate(self._cues):
            path = f"/cues/{index}"
            self._check_cue_references(path, cue)
            self._check_range(cue, path, CUE_SECONDS)
            self._check_cue_end(path, cue)

    def _check_cue_references(self, path: str, cue: Obj) -> None:
        shot = _text(cue, "shot_id")
        if shot is not None and shot not in self._shot_first:
            self._report(
                "fail",
                "unknown_reference",
                f"{path}/shot_id",
                f"shot_id {quoted(shot)} names no shot of this manifest",
            )
        stem = _text(cue, "stem_id")
        if stem is not None and stem not in self._stem_first:
            self._report(
                "fail",
                "unknown_reference",
                f"{path}/stem_id",
                f"stem_id {quoted(stem)} names no stem of this manifest",
            )

    def _check_cue_end(self, path: str, cue: Obj) -> None:
        end = _number(cue, "end_s")
        target = self._planned_end(cue)
        if end is None or target is None:
            return
        name, planned = target
        if end > planned + self._half_frame:
            self._report(
                "warn",
                "cue_beyond_shot",
                f"{path}/end_s",
                f"cue ends at {_number_text(end)} s, past the {_number_text(planned)} s "
                f"planned for shot {quoted(name)}",
            )

    def _check_generated_files(self) -> None:
        """Two generated shots cannot be two takes of one file, or of two files with one hash."""
        seen: dict[tuple[str, str], int] = {}
        for index, shot in enumerate(self._shots):
            # A shot that plays a window of a take shares that take's file on purpose.
            if shot.get("origin") != "generated" or "take_from" in shot:
                continue
            for field in ("file", "sha256"):
                value = _text(shot, field)
                if value is None:
                    continue
                first = seen.setdefault((field, value), index)
                if first != index:
                    owner = quoted(self._shots[first].get("shot_id"))
                    shown = quoted(value) if field == "file" else value[:HASH_PREFIX] + "…"
                    self._report(
                        "warn",
                        "shared_generated_file",
                        f"/shots/{index}/{field}",
                        f"{field} {shown} is also named by generated shot {owner} at index {first}",
                    )

    def _file_fields(self) -> Iterator[tuple[str, str]]:
        for index, shot in enumerate(self._shots):
            file = _text(shot, "file")
            if file is not None:
                yield f"/shots/{index}/file", file
        for index, stem in enumerate(self._stems):
            file = _text(stem, "file")
            if file is not None:
                yield f"/stems/{index}/file", file
            voice = stem.get("voice")
            alignment = _text(voice, "alignment_file") if isinstance(voice, Mapping) else None
            if alignment is not None:
                yield f"/stems/{index}/voice/alignment_file", alignment

    def _check_media_root_escapes(self) -> None:
        for path, file in self._file_fields():
            if _climbs_out(file):
                self._report(
                    "warn",
                    "path_leaves_media_root",
                    path,
                    f"{quoted(file)} leaves the media root through '..'",
                )


def semantic_findings(document: Obj) -> list[Finding]:
    """Every problem across the sections of a manifest that already passed its schema."""
    return SemanticChecks(document).run()


def _digest_of(path: Path) -> str | OSError:
    """The SHA-256 of a file, or why it cannot be had; FileNotFoundError means no such file."""
    if "\x00" in str(path):
        return FileNotFoundError("invalid media path")
    try:
        # Opening a folder or a pipe would fail or hang, so only a regular file is opened.
        if not stat.S_ISREG(path.stat().st_mode):
            return FileNotFoundError(f"{path} is not a file")
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            return FileNotFoundError(f"{path} has no reachable target")
        return error


class FileChecks:
    """Looks at the files that a manifest says it has, and reads each of them once."""

    def __init__(self, document: Obj, base: Path) -> None:
        self._document = _require_manifest(document)
        self._base = _require_base(base)
        self._outcomes: dict[Path, str | OSError] = {}
        self._found: list[Finding] = []

    def run(self) -> list[Finding]:
        for section in ("shots", "stems"):
            for index, entry in enumerate(_objects(self._document.get(section))):
                file = _text(entry, "file")
                if entry.get("status") in _PRESENT_STATUSES and file is not None:
                    self._check_file(f"/{section}/{index}", entry, file)
        logger.info("looked at %d distinct file(s) under %s", len(self._outcomes), self._base)
        return self._found

    def _outcome(self, path: Path) -> str | OSError:
        if path not in self._outcomes:
            self._outcomes[path] = _digest_of(path)
        return self._outcomes[path]

    def _check_file(self, at: str, entry: Obj, file: str) -> None:
        path = media_path(self._document, self._base, file)
        outcome = self._outcome(path)
        if isinstance(outcome, FileNotFoundError):
            looked = clipped(str(path), 100)
            self._fail(
                "file_missing",
                f"{at}/file",
                f"{quoted(file)} is missing or not a regular file, looked for {looked}",
            )
        elif isinstance(outcome, OSError):
            reason = clipped(outcome.strerror or str(outcome), 80)
            self._fail("file_unreadable", f"{at}/file", f"{quoted(file)} cannot be read: {reason}")
        else:
            recorded = _text(entry, "sha256")
            if recorded is not None and recorded != outcome:
                self._fail(
                    "hash_mismatch",
                    f"{at}/sha256",
                    f"{quoted(file)} hashes to {outcome[:HASH_PREFIX]}…, "
                    f"the manifest records {recorded[:HASH_PREFIX]}…",
                )

    def _fail(self, code: str, path: str, message: str) -> None:
        self._found.append(Finding("fail", code, path, message))


def file_findings(document: Obj, base: Path) -> list[Finding]:
    """Missing, unreadable and changed files among those that a manifest marks as present."""
    return FileChecks(document, base).run()
