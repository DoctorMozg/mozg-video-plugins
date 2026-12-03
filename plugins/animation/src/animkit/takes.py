"""`animkit takes export`: rendered takes as a generation-ledger export, which dvr-manifest bind
and dramakit takes read beside fal's. Each take is checked against its scene before it is listed."""

from __future__ import annotations

import json
import logging
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from animkit.errors import AnimError
from animkit.graphics import frame_count
from animkit.mediarun import ToolError, run_tool
from animkit.scene import SceneReader
from animkit.scene_model import Scene
from animkit.stage_model import Stage, StageReader
from animkit.take_receipt import SourceFingerprint, TakeReceipt, parse_json, sha256, source_bytes

LOG = logging.getLogger(__name__)

CONTRACT_VERSION = "0.14.0"
PROVIDER = "animation"
ENDPOINT = "animkit/render"
PROBE_TIMEOUT_S = 60.0

Probe = dict[str, object]


@dataclass(frozen=True)
class TakeRecord:
    shot_id: str
    scene: Path
    take: Path


def ffprobe(path: Path) -> Probe:
    """The facts of a take the ledger keeps, read by ffprobe."""
    try:
        output = run_tool(
            ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
             "-of", "json", str(path)],
            PROBE_TIMEOUT_S,
        )  # fmt: skip
    except ToolError as error:
        raise AnimError(f"{path} cannot be probed: {error}") from error
    found = json.loads(output.stdout_text)
    streams = found.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise AnimError(f"{path} has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    probe: Probe = {
        "duration_s": round(float(found.get("format", {}).get("duration", 0)), 3),
        "frames": int(video.get("nb_read_frames", 0)),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": float(Fraction(video.get("r_frame_rate", "0/1"))),
        "has_audio": audio is not None,
        "video_codec": str(video.get("codec_name")),
    }
    if audio is not None:
        probe["audio_codec"] = str(audio.get("codec_name"))
    return probe


def numbered(takes: Sequence[TakeRecord]) -> list[tuple[TakeRecord, int]]:
    """Each take with its attempt: a shot named twice gets 1, 2 and so on in the order given."""
    seen: Counter[str] = Counter()
    found = []
    for record in takes:
        seen[record.shot_id] += 1
        found.append((record, seen[record.shot_id]))
    return found


class TakesExporter:
    def __init__(
        self,
        probe: Callable[[Path], Probe] = ffprobe,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._probe = probe
        self._now = now

    def document(self, takes: Sequence[TakeRecord], ledger_id: str) -> dict[str, object]:
        if not takes:
            raise AnimError("takes export needs at least one --take")
        if not ledger_id.strip():
            raise AnimError("the ledger id must not be empty")
        entries = [self._entry(record, attempt) for record, attempt in numbered(takes)]
        LOG.info("exported %d animated takes as ledger %s", len(entries), ledger_id)
        return {
            "contract_version": CONTRACT_VERSION,
            "ledger_id": ledger_id,
            "created_at": stamp(self._now()),
            "entries": entries,
        }

    def _entry(self, record: TakeRecord, attempt: int) -> dict[str, object]:
        facts = checked(record, self._probe)
        if facts.receipt is None:
            raise AnimError(
                f"shot {record.shot_id}: {record.take} has no render receipt; "
                "render the scene with animkit before exporting a verified take"
            )
        take_sha = facts.take_sha256
        made = stamp(datetime.fromtimestamp(record.take.stat().st_mtime, UTC))
        return {
            "tool_use_id": f"animkit-{record.shot_id}-{take_sha[:12]}",
            "provider": PROVIDER,
            "endpoint": ENDPOINT,
            "input_sha256": facts.receipt.input.sha256,
            "attempt": attempt,
            "state": "verified",
            "usd_reserved": 0,
            "usd_charged": 0,
            "started_at": made,
            "ended_at": made,
            "files": [
                {
                    "path": str(record.take.resolve()),
                    "name": record.take.name,
                    "bytes": record.take.stat().st_size,
                    "sha256": take_sha,
                    "probe": facts.probe,
                }
            ],
            "links": {"shot_id": record.shot_id},
        }


@dataclass(frozen=True)
class CheckedTake:
    record: TakeRecord
    scene: Scene | Stage
    probe: Probe
    frames: int
    take_sha256: str
    receipt: TakeReceipt | None


def _source(path: Path, raw: bytes) -> Scene | Stage:
    """The file a take was rendered from: a 3D stage when it carries stage_version, else a scene."""
    data = parse_json(path, raw)
    if isinstance(data, dict) and "stage_version" in data:
        return StageReader().parse(data, path.parent)
    return SceneReader().parse(data, path.parent)


def checked(record: TakeRecord, probe: Callable[[Path], Probe]) -> CheckedTake:
    """Check the media and any receipt against the same source used to plan the take."""
    if not record.take.is_file():
        raise AnimError(f"shot {record.shot_id}: the take {record.take} is not a file")
    raw = source_bytes(record.scene)
    receipt = TakeReceipt.read(record.take)
    if receipt is not None:
        receipt.input.check_source(record.scene, raw)
    scene = _source(record.scene, raw)
    frames = frame_count(scene.duration_s, scene.fps)
    if receipt is not None:
        receipt.input.check_assets(SourceFingerprint.capture(record.scene, raw, scene))
        if (receipt.frames, receipt.fps) != (frames, str(scene.fps)):
            raise AnimError(
                f"{record.take}: render receipt frame count or rate differs from its source"
            )
    digest = sha256(record.take)
    if receipt is not None and receipt.take_sha256 != digest:
        raise AnimError(f"{record.take}: take bytes changed since its render receipt")
    found_probe = probe(record.take)
    wanted = (scene.size[0], scene.size[1], float(scene.fps), frames)
    found = (found_probe["width"], found_probe["height"], found_probe["fps"], found_probe["frames"])
    if found != wanted:
        raise AnimError(
            f"shot {record.shot_id}: {record.take} is {_shape(found)}, but its scene "
            f"{record.scene} renders {_shape(wanted)}; render the scene again"
        )
    return CheckedTake(record, scene, found_probe, frames, digest, receipt)


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _shape(facts: tuple[object, ...]) -> str:
    width, height, fps, frames = facts
    return f"{width}x{height} at {fps:g} fps, {frames} frames"
