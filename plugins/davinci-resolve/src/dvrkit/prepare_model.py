"""The values of a dvr-prepare plan: sources, recipes, actions, items, conflicts and the plan."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from dvrkit.manifest_checks import Finding as ManifestFinding
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import QcFinding
from dvrkit.report import clipped
from dvrkit.validate import require_positive, require_text, require_whole

PREPARE_VERSION = 1
REPORT_NAME = "prepare_report.json"
TOOL = "dvr-prepare"

# A bed is a stem baked again with its dips, beside the plain copy of the stem.
ItemKind = Literal["shot", "stem", "file", "bed"]
Outcome = Literal["prepare", "unchanged", "refused"]
Silence = Literal["add", "leave"]
Container = Literal["mov", "wav"]
VideoMode = Literal["copy", "prores", "h264"]
MadeKind = Literal["loop", "freeze", "title"]
AudioMode = Literal["keep", "pcm", "silence", "none"]
ConflictProblem = Literal["target_exists", "part_leftover", "report_exists"]

ITEM_KINDS: tuple[str, ...] = get_args(ItemKind)
OUTCOMES: tuple[str, ...] = get_args(Outcome)
SILENCES: tuple[str, ...] = get_args(Silence)
CONTAINERS: tuple[str, ...] = get_args(Container)
VIDEO_MODES: tuple[str, ...] = get_args(VideoMode)
MADE_KINDS: tuple[str, ...] = get_args(MadeKind)
AUDIO_MODES: tuple[str, ...] = get_args(AudioMode)

# The action codes; an action's reasons are probe finding codes or dvr-prepare's own.
AUDIO_REWRITE = "audio_rewrite"
SILENCE_ADD = "silence_add"
VIDEO_COPY = "video_copy"
VIDEO_TRANSCODE = "video_transcode"
STILL_CLIP = "still_clip"
HOLD_CLIP = "hold_clip"
TITLE_CARD = "title_card"
DUCK_BED = "duck_bed"

# The window dip of resolve-audio's duck-bed recipe, measured on one reel: UNTESTED on a film.
DUCK_DEPTH_DB = 8.0
DUCK_ATTACK_S = 0.15
DUCK_RELEASE_S = 0.35

# The same shape the manifest schema gives an id, so a shot or stem id is always a safe name.
MAX_KEY_LENGTH = 128
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
MAX_CHANNELS = 2
# A path comes from the file system or a manifest, so what a message shows of it is cut.
PATH_LIMIT = 200


def is_safe_key(key: object) -> bool:
    """True for a text that can be the stem of a target file name."""
    return isinstance(key, str) and len(key) <= MAX_KEY_LENGTH and _KEY.fullmatch(key) is not None


def shown(path: Path | str) -> str:
    """A path as a message shows it: quoted, on one line and cut."""
    return clipped(repr(str(path)), PATH_LIMIT)


def require_member(value: object, allowed: Sequence[str], name: str) -> None:
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {value!r}")


@dataclass(frozen=True)
class Source:
    """A file as it was read when the plan was made."""

    path: Path
    size: int | None = None
    sha256: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError(f"a source path must be absolute, got {self.path!r}")

    def as_dict(self) -> dict[str, object]:
        return {"path": str(self.path), "size": self.size, "sha256": self.sha256}


@dataclass(frozen=True)
class ManifestRef:
    """The manifest a plan was made from, by place and content."""

    path: Path
    sha256: str

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError(f"a manifest path must be absolute, got {self.path!r}")
        require_text(self.sha256, "sha256")

    def as_dict(self) -> dict[str, object]:
        return {"path": str(self.path), "sha256": self.sha256}


@dataclass(frozen=True)
class Action:
    """One thing done to a file and why: the reasons are finding codes."""

    code: str
    reasons: tuple[str, ...]
    detail: str

    def __post_init__(self) -> None:
        require_text(self.code, "code")
        require_text(self.detail, "detail")
        if not self.reasons or not all(
            isinstance(reason, str) and reason for reason in self.reasons
        ):
            raise ValueError(f"an action needs reasons as non-empty texts, got {self.reasons!r}")

    def as_dict(self) -> dict[str, object]:
        return {"code": self.code, "reasons": list(self.reasons), "detail": self.detail}


@dataclass(frozen=True)
class Made:
    """A clip whose picture is made, not taken: a still looped, one frame held, or a title card."""

    kind: MadeKind
    frames: int
    # A freeze holds the last frame before this one, or the file's last when it is shorter.
    until_frame: int | None = None
    text: str | None = None
    size: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        require_member(self.kind, MADE_KINDS, "made kind")
        require_whole(self.frames, "made frames", least=1)
        if (self.kind == "freeze") != (self.until_frame is not None):
            raise ValueError("a freeze, and only a freeze, names the frame it holds")
        if self.until_frame is not None:
            require_whole(self.until_frame, "until_frame", least=1)
        if (self.kind == "title") != (self.text is not None and self.size is not None):
            raise ValueError("a title card, and only a title card, has a text and a size")
        if self.text is not None:
            require_text(self.text, "title text")
        if self.size is not None:
            _require_even_size(self.size)

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "frames": self.frames,
            "until_frame": self.until_frame,
            "text": self.text,
            "size": None if self.size is None else list(self.size),
        }


def _require_even_size(size: object) -> None:
    if not isinstance(size, tuple) or len(size) != 2:
        raise ValueError(f"a size is a pair of whole numbers, got {size!r}")
    for value in size:
        if require_whole(value, "a side of the size", least=2) % 2:
            raise ValueError(f"both sides of a size are even, got {size!r}")


@dataclass(frozen=True)
class Duck:
    """Where a bed dips: windows in frames of the stem's file counted from `start_frame`, the
    frame its stem starts on; timeline frames for a stem laid in one piece."""

    windows: tuple[tuple[int, int], ...]
    start_frame: int
    fps: int
    depth_db: float = DUCK_DEPTH_DB
    attack_s: float = DUCK_ATTACK_S
    release_s: float = DUCK_RELEASE_S

    def __post_init__(self) -> None:
        if not isinstance(self.windows, tuple) or not self.windows:
            raise ValueError(
                f"the windows of a bed are a tuple of one window at least, got {self.windows!r}"
            )
        for window in self.windows:
            if (
                not isinstance(window, tuple)
                or len(window) != 2
                or not all(isinstance(n, int) and not isinstance(n, bool) for n in window)
                or not 0 <= window[0] < window[1]
            ):
                raise ValueError(f"a window runs forward from frame 0, got {window!r}")
        if list(self.windows) != sorted(self.windows):
            raise ValueError("the windows of a bed come in time order")
        require_whole(self.start_frame, "start_frame")
        require_whole(self.fps, "fps", least=1)
        require_positive(self.depth_db, "depth_db")
        require_positive(self.attack_s, "attack_s")
        require_positive(self.release_s, "release_s")

    def seconds(self) -> tuple[tuple[float, float], ...]:
        """The windows in seconds of the stem's own file, which starts at `start_frame`."""
        return tuple(
            ((first - self.start_frame) / self.fps, (last - self.start_frame) / self.fps)
            for first, last in self.windows
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "windows": [list(window) for window in self.windows],
            "start_frame": self.start_frame,
            "fps": self.fps,
            "depth_db": self.depth_db,
            "attack_s": self.attack_s,
            "release_s": self.release_s,
        }


@dataclass(frozen=True)
class Recipe:
    """How a target file is made from its source; the command and the promise follow from it."""

    container: Container
    video: VideoMode | None
    audio: AudioMode
    audio_rate: int
    audio_channels: int
    audio_samples: int | None = None
    fps: Rate | None = None
    hevc_tag: bool = False
    made: Made | None = None
    duck: Duck | None = None

    def __post_init__(self) -> None:
        require_member(self.container, CONTAINERS, "container")
        require_member(self.audio, AUDIO_MODES, "audio")
        require_whole(self.audio_rate, "audio_rate", least=1)
        require_whole(self.audio_channels, "audio_channels")
        if self.container == "wav":
            self._require_wav()
        else:
            self._require_mov()
        self._require_sound()
        if self.made is not None:
            self._require_made(self.made)

    def _require_wav(self) -> None:
        if self.video is not None or self.fps is not None or self.hevc_tag or self.made is not None:
            raise ValueError("a wav recipe has no picture")
        if self.audio != "pcm" or self.audio_samples is not None:
            raise ValueError("a wav recipe converts a sound file to pcm and does not fit it")

    def _require_mov(self) -> None:
        if self.duck is not None:
            raise ValueError("only a wav recipe bakes a bed with dips")
        if self.video is None:
            raise ValueError("a mov recipe needs a video mode")
        require_member(self.video, VIDEO_MODES, "video")
        if (self.video == "copy") == (self.fps is not None):
            raise ValueError("an encoded picture needs fps, and a copied one has none")
        if self.hevc_tag and self.video != "copy":
            raise ValueError("the hvc1 tag belongs to a copied picture")
        if self.video == "h264" and self.made is None:
            raise ValueError("only a made title card is encoded as h264")

    def _require_made(self, made: object) -> None:
        if not isinstance(made, Made):
            raise ValueError(f"made must be a Made, got {type(made).__name__}")
        # The plan asks for an H.264 title card; a still or a held frame is ProRes, as a transcode.
        wanted = "h264" if made.kind == "title" else "prores"
        if self.video != wanted:
            raise ValueError(f"a made {made.kind} is encoded as {wanted}, got {self.video!r}")
        if self.audio not in ("silence", "none"):
            raise ValueError(f"a made clip has no sound of its own, got audio {self.audio!r}")

    def _require_sound(self) -> None:
        if self.audio in ("pcm", "silence"):
            if self.audio_channels not in (1, MAX_CHANNELS):
                raise ValueError(f"written sound has 1 or 2 channels, got {self.audio_channels}")
            if self.container == "mov":
                require_whole(self.audio_samples, "audio_samples", least=1)
        elif self.audio_samples is not None:
            raise ValueError(
                f"audio {self.audio!r} keeps or leaves out the sound, so it has no length"
            )
        if self.audio == "silence" and self.audio_channels != MAX_CHANNELS:
            raise ValueError("synthetic silence is stereo")

    @property
    def frame_rate(self) -> Rate:
        """The constant rate a transcode writes; a copy keeps the rate its file has."""
        if self.fps is None:
            raise ValueError("only an encoded picture has a frame rate of its own")
        return self.fps

    @property
    def made_seconds(self) -> float | None:
        """How long a made clip lasts; None for a clip made from its source's own frames."""
        if self.made is None:
            return None
        fps = self.frame_rate
        return self.made.frames * fps.den / fps.num

    def as_dict(self) -> dict[str, object]:
        found: dict[str, object] = {
            "container": self.container,
            "video": self.video,
            "fps": None if self.fps is None else self.fps.text,
            "hevc_tag": self.hevc_tag,
            "audio": self.audio,
            "audio_rate": self.audio_rate,
            "audio_channels": self.audio_channels,
            "audio_samples": self.audio_samples,
        }
        # Left out when absent, so that a plan saved before made clips still reads the same.
        if self.made is not None:
            found["made"] = self.made.as_dict()
        if self.duck is not None:
            found["duck"] = self.duck.as_dict()
        return found


@dataclass(frozen=True)
class PlanItem:
    """One file of the plan: what it is, what is decided for it and where its copy goes."""

    key: str
    kind: ItemKind
    source: Source
    outcome: Outcome
    actions: tuple[Action, ...] = ()
    recipe: Recipe | None = None
    target: Path | None = None
    estimated_bytes: int = 0
    shares: str | None = None
    reason: str | None = None
    reason_code: str | None = None
    facts: MediaFacts | None = None
    findings: tuple[QcFinding, ...] = ()

    def __post_init__(self) -> None:
        require_text(self.key, "key")
        require_member(self.kind, ITEM_KINDS, "kind")
        require_member(self.outcome, OUTCOMES, "outcome")
        require_whole(self.estimated_bytes, "estimated_bytes")
        if self.outcome == "prepare" and (self.recipe is None or self.target is None):
            raise ValueError(f"item {self.key!r} is to be prepared and needs a recipe and a target")
        if self.outcome != "prepare" and (self.target is not None or self.recipe is not None):
            raise ValueError(f"item {self.key!r} writes nothing, so it has no recipe or target")
        if self.outcome == "refused" and not self.reason:
            raise ValueError(f"item {self.key!r} is refused and needs a reason")
        if self.shares is not None and self.outcome != "prepare":
            raise ValueError(f"item {self.key!r} shares a file but writes none")

    @property
    def writes(self) -> bool:
        """True when this item makes a file; one that shares another's file does not."""
        return self.outcome == "prepare" and self.shares is None

    def as_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "kind": self.kind,
            "source": self.source.as_dict(),
            "outcome": self.outcome,
            "actions": [action.as_dict() for action in self.actions],
            "recipe": None if self.recipe is None else self.recipe.as_dict(),
            "target": None if self.target is None else str(self.target),
            "estimated_bytes": self.estimated_bytes,
            "shares": self.shares,
            "reason": self.reason,
            "reason_code": self.reason_code,
            "facts": None if self.facts is None else self.facts.as_dict(),
            "findings": [finding.as_dict() for finding in self.findings],
        }

    def fingerprint(self) -> dict[str, object]:
        """What a saved plan must still match: the file, the decision and the target."""
        return item_fingerprint(self.as_dict())


@dataclass(frozen=True)
class Skipped:
    """An entry that is not prepared and not an error: a missing shot, a still, a title."""

    key: str
    reason: str

    def __post_init__(self) -> None:
        require_text(self.reason, "reason")

    def as_dict(self) -> dict[str, str]:
        return {"key": self.key, "reason": self.reason}


@dataclass(frozen=True)
class DiskCheck:
    """The bytes the plan writes against the room the target folder has."""

    free_bytes: int | None
    needed_bytes: int
    min_free_bytes: int

    @property
    def ok(self) -> bool:
        if self.needed_bytes == 0:
            return True
        return (
            self.free_bytes is not None
            and self.free_bytes - self.needed_bytes >= self.min_free_bytes
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "free_bytes": self.free_bytes,
            "needed_bytes": self.needed_bytes,
            "min_free_bytes": self.min_free_bytes,
            "ok": self.ok,
        }


@dataclass(frozen=True)
class Conflict:
    """A name in the target folder that stops the run, because dvr-prepare never overwrites."""

    path: Path
    problem: ConflictProblem
    key: str | None = None

    @property
    def message(self) -> str:
        if self.problem == "part_leftover":
            return (
                f"{shown(self.path)} is left over from an interrupted run; remove it by hand, "
                "dvr-prepare deletes only files it has just made"
            )
        return f"{shown(self.path)} already exists; dvr-prepare never overwrites a file"

    def as_dict(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "problem": self.problem,
            "key": self.key,
            "message": self.message,
        }


@dataclass(frozen=True)
class Plan:
    """Everything a run would do: the items, the room they need and what stands in the way."""

    created_at: str
    out: Path
    silence: Silence
    audio_rate: int
    items: tuple[PlanItem, ...]
    skipped: tuple[Skipped, ...]
    disk: DiskCheck
    conflicts: tuple[Conflict, ...] = ()
    manifest: ManifestRef | None = None
    manifest_findings: tuple[ManifestFinding, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.out, Path) or not self.out.is_absolute():
            raise ValueError(f"the target folder must be an absolute path, got {self.out!r}")
        require_member(self.silence, SILENCES, "silence")
        require_whole(self.audio_rate, "audio_rate", least=1)

    @property
    def manifest_failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.manifest_findings)

    @property
    def startable(self) -> bool:
        """True when nothing stands in the way of a run; refused items do not, they are reported."""
        return not self.manifest_failed and not self.conflicts and self.disk.ok

    @property
    def refused(self) -> tuple[PlanItem, ...]:
        return tuple(item for item in self.items if item.outcome == "refused")

    @property
    def ok(self) -> bool:
        return self.startable and not self.refused

    def counts(self) -> dict[str, int]:
        found = dict.fromkeys(OUTCOMES, 0)
        for item in self.items:
            found[item.outcome] += 1
        return {**found, "skipped": len(self.skipped)}

    def as_dict(self) -> dict[str, object]:
        return {
            "tool": TOOL,
            "prepare_version": PREPARE_VERSION,
            "mode": "plan",
            "created_at": self.created_at,
            "ok": self.ok,
            "out": str(self.out),
            "silence": self.silence,
            "audio_rate": self.audio_rate,
            "manifest": None if self.manifest is None else self.manifest.as_dict(),
            "manifest_findings": [
                {"level": f.level, "code": f.code, "path": f.path, "message": f.message}
                for f in self.manifest_findings
            ],
            "counts": self.counts(),
            "items": [item.as_dict() for item in self.items],
            "skipped": [entry.as_dict() for entry in self.skipped],
            "disk": self.disk.as_dict(),
            "conflicts": [conflict.as_dict() for conflict in self.conflicts],
        }

    def fingerprint(self) -> dict[str, object]:
        """The parts of a plan that a later run must find unchanged, as plain JSON values."""
        return fingerprint_of(self.as_dict())


def item_fingerprint(item: Mapping[str, object]) -> dict[str, object]:
    """The parts of one printed item that a saved plan must still match."""
    actions = item.get("actions")
    if isinstance(actions, list):
        actions = [
            {"code": found.get("code"), "reasons": found.get("reasons")}
            if isinstance(found, Mapping)
            else found
            for found in actions
        ]
    return {
        "key": item.get("key"),
        "kind": item.get("kind"),
        "source": item.get("source"),
        "outcome": item.get("outcome"),
        "actions": actions,
        "recipe": item.get("recipe"),
        "target": item.get("target"),
        "shares": item.get("shares"),
        "reason_code": item.get("reason_code"),
    }


def fingerprint_of(document: Mapping[str, object]) -> dict[str, object]:
    """The parts of a printed plan that a later run must find unchanged; a saved one may be odd."""
    items = document.get("items")
    if isinstance(items, list):
        items = [
            item_fingerprint(found) if isinstance(found, Mapping) else found for found in items
        ]
    return {
        "out": document.get("out"),
        "silence": document.get("silence"),
        "audio_rate": document.get("audio_rate"),
        "manifest": document.get("manifest"),
        "items": items,
        "skipped": document.get("skipped"),
    }
