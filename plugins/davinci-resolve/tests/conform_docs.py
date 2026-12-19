"""Manifests, media and a planner wired to fakes, for the tests of `dvr-conform plan`."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions
from dvrkit.conform_run import RunContext, RunSettings, StaleMode
from dvrkit.conform_values import ProjectInfo, Segment
from dvrkit.manifest_checks import Finding
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import ProbeRules
from manifest_docs import Doc, manifest, reuse, shot, stem, write_media
from probe_docs import healthy_audio, healthy_media, healthy_video

Fields = dict[str, Any]

# A title template: a macro with two text slots, as a .setting file holds it.
TITLE_SETTING = """{
\tTools = ordered() {
\t\tSeriesTitleCard = GroupOperator {
\t\t\tInputs = ordered() {
\t\t\t\tInput1 = InstanceInput {
\t\t\t\t\tSourceOp = "TitleText",
\t\t\t\t\tSource = "StyledText",
\t\t\t\t\tName = "Title",
\t\t\t\t},
\t\t\t\tInput2 = InstanceInput {
\t\t\t\t\tSourceOp = "SubText",
\t\t\t\t\tSource = "StyledText",
\t\t\t\t\tName = "Subtitle",
\t\t\t\t}
\t\t\t},
\t\t\tOutputs = {
\t\t\t\tMainOutput1 = InstanceOutput {
\t\t\t\t\tSourceOp = "FinalMerge",
\t\t\t\t}
\t\t\t},
\t\t\tTools = ordered() {
\t\t\t\tFinalMerge = Merge { Inputs = { }, }
\t\t\t},
\t\t}
\t}
}
"""

NOW = 1_800_000_000.0
CREATED_AT = "2027-01-15T08:00:00Z"
FPS = 24
SIZE = (1080, 1920)
ZERO = "0" * 64
NOWHERE = Path("scripted")


def video_facts(
    path: Path,
    frames: int = 97,
    *,
    fps: int = FPS,
    rate: Rate | None = None,
    size: tuple[int, int] = SIZE,
    sound: bool = True,
    codec: str = "pcm_s24le",
) -> MediaFacts:
    """A clean clip of `frames` frames at `fps` (or at `rate`), as long in sound as in picture."""
    clip_rate = Rate(fps, 1) if rate is None else rate
    seconds = frames / clip_rate.value
    video = healthy_video(
        frames=frames,
        frames_claimed=frames,
        duration_s=seconds,
        width=size[0],
        height=size[1],
        r_frame_rate=clip_rate,
        avg_frame_rate=clip_rate,
    )
    audio = healthy_audio(codec=codec, duration_s=seconds) if sound else None
    return healthy_media(
        path=path,
        video=video,
        audio=audio,
        audio_streams=int(sound),
        duration_s=seconds,
        size_bytes=1000,
    )


def sound_facts(
    path: Path, seconds: float = 4.0, *, codec: str = "pcm_s24le", rate: int = 48000
) -> MediaFacts:
    """A sound file of `seconds` seconds and nothing else."""
    audio = healthy_audio(codec=codec, sample_rate=rate, duration_s=seconds)
    return healthy_media(
        path=path,
        kind="audio",
        container="wav",
        duration_s=seconds,
        video=None,
        video_streams=0,
        audio=audio,
        size_bytes=1000,
    )


class ScriptedProber:
    """Answers a probe from a script of facts or errors by path, and notes every ask."""

    def __init__(self) -> None:
        self.script: dict[Path, MediaFacts | Exception] = {}
        self.asked: list[Path] = []

    def probe(self, path: Path) -> MediaFacts:
        self.asked.append(path)
        answer = self.script[path]
        if isinstance(answer, Exception):
            raise answer
        return answer


class CountingHasher:
    """The real SHA-256, with a count of the files it was asked for."""

    def __init__(self) -> None:
        self.asked: list[Path] = []

    def __call__(self, path: Path) -> str:
        self.asked.append(path)
        return sha256_of_file(path)


class RaisingHasher:
    """A hasher that cannot read any file."""

    def __init__(self, error: OSError) -> None:
        self._error = error

    def __call__(self, path: Path) -> str:
        raise self._error


def report_item(kind: str, key: str, **fields: object) -> Doc:
    """One item of a prepare report, prepared unless said otherwise; paths and hashes are given."""
    item: Doc = {
        "key": key,
        "kind": kind,
        "status": "prepared",
        "source_sha256": None,
        "prepared": None,
        "prepared_sha256": None,
        "findings": [],
    }
    item.update(fields)
    return item


def clip_of(frames: int = 97, **changes: Any) -> MediaFacts:  # noqa: ANN401
    """Facts for a clip of `frames` frames that the rig will move to the file it writes."""
    return video_facts(NOWHERE, frames, **changes)


def sound_of(seconds: float = 4.0, **changes: Any) -> MediaFacts:  # noqa: ANN401
    return sound_facts(NOWHERE, seconds, **changes)


def with_picture(clip: MediaFacts, **changes: Any) -> MediaFacts:  # noqa: ANN401
    """The same file with these changes made to what its picture says."""
    assert clip.video is not None
    return replace(clip, video=replace(clip.video, **changes))


def with_sound(clip: MediaFacts, **changes: Any) -> MediaFacts:  # noqa: ANN401
    """The same file with these changes made to what its sound stream says."""
    assert clip.audio is not None
    return replace(clip, audio=replace(clip.audio, **changes))


def missing_shot(shot_id: str, order: int = 1, **fields: Any) -> Doc:  # noqa: ANN401
    """A shot that was never made, so it has no file."""
    return shot(shot_id, order, **{"status": "missing", **fields})


def make_wav(folder: Path, name: str, seconds: float, rate: int = 48000) -> Path:
    """A real sound-only file of a sine tone, for tests that run ffprobe."""
    path = folder / name
    tone = f"sine=frequency=440:sample_rate={rate}:duration={seconds}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", tone, str(path)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"ffmpeg could not make {name}: {done.stderr.strip()}")
    return path


def run_context(fps: int = 24) -> RunContext:
    """A run context for a 1080x1920 project at a whole rate, to drive a stage by itself."""
    project = ProjectInfo(None, fps, 1080, 1920, 48000)
    return RunContext(RunSettings(project, float(fps), "gap", False))


def segment_of(plan: ConformPlan, shot_id: str) -> Segment:
    """The one segment of a shot; the call fails when the shot has none."""
    found = [segment for segment in plan.segments if segment.shot_id == shot_id]
    assert len(found) == 1, f"{shot_id}: expected one segment, got {len(found)}"
    return found[0]


def reasons(plan: ConformPlan) -> dict[str, str | None]:
    """Why each shot of a plan is what it is: a gap's reason, None for a placed shot."""
    return {segment.shot_id: segment.reason for segment in plan.segments}


def finding_codes(plan: ConformPlan, level: str | None = None) -> list[str]:
    return [item.code for item in plan.findings if level is None or item.level == level]


def findings_with(plan: ConformPlan, code: str) -> list[Finding]:
    return [item for item in plan.findings if item.code == code]


def finding_of(plan: ConformPlan, code: str) -> Finding:
    """The one finding with this code; the call fails when there is not exactly one."""
    found = findings_with(plan, code)
    assert len(found) == 1, f"{code}: expected one finding, got {[f.message for f in found]}"
    return found[0]


class Rig:
    """A folder with a manifest and its media, and a planner that probes them from a script."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.prober = ScriptedProber()
        self.hasher = CountingHasher()
        self.planner = ConformPlanner(self.prober, self.hasher, lambda: NOW, ProbeRules())

    def path(self, name: str) -> Path:
        return self.folder / name

    def file(self, name: str, facts: MediaFacts | Exception, data: bytes | None = None) -> str:
        """Writes a file, scripts what its probe says and gives the real hash of its bytes."""
        content = name.encode() if data is None else data
        digest = write_media(self.folder, name, content)
        target = self.path(name)
        self.prober.script[target] = (
            facts if isinstance(facts, Exception) else replace(facts, path=target)
        )
        return digest

    def ok_shot(
        self,
        shot_id: str,
        order: int = 1,
        *,
        frames: int = 97,
        clip: MediaFacts | Exception | None = None,
        **fields: object,
    ) -> Doc:
        """A shot with status ok whose file exists and hashes right; `clip` is its probe."""
        name = f"{shot_id}.mov"
        scripted = video_facts(self.path(name), frames) if clip is None else clip
        digest = self.file(name, scripted)
        return shot(shot_id, order, **{"status": "ok", "file": name, "sha256": digest, **fields})

    def ok_insert(
        self,
        shot_id: str,
        order: int,
        over: str,
        at_s: float = 0,
        *,
        frames: int = 25,
        clip: MediaFacts | Exception | None = None,
        **fields: object,
    ) -> Doc:
        """An insert of 1 s over shot `over`, `at_s` after its start; its file has `frames`."""
        own = {"planned_s": 1, "insert_over": over, "at_s": at_s, **fields}
        return self.ok_shot(shot_id, order, frames=frames, clip=clip, **own)

    def ok_reuse(
        self, shot_id: str, order: int, owner: Doc, window: tuple[float, float], **fields: object
    ) -> Doc:
        """A shot that plays a window of the take of `owner`: the same file, hash and attempt."""
        taken: dict[str, object] = {
            key: owner[key] for key in ("status", "file", "sha256", "attempt") if key in owner
        }
        return reuse(shot_id, order, str(owner["shot_id"]), window, **(taken | fields))

    def ok_stem(
        self,
        stem_id: str,
        *,
        kind: str = "voice",
        seconds: float = 4.0,
        clip: MediaFacts | Exception | None = None,
        **fields: object,
    ) -> Doc:
        """A stem with status ok whose sound file of `seconds` seconds exists and is probed."""
        name = f"{stem_id}.wav"
        scripted = sound_facts(self.path(name), seconds) if clip is None else clip
        digest = self.file(name, scripted)
        found = {"kind": kind, "status": "ok", "file": name, "sha256": digest, **fields}
        return stem(stem_id, **found)

    def prepared(
        self,
        kind: str,
        item: Doc,
        clip: MediaFacts | Exception | None = None,
        **fields: object,
    ) -> Doc:
        """The report item of a shot or stem: its file made over under prepared/."""
        key = str(item["shot_id" if kind == "shot" else "stem_id"])
        name = f"prepared/{key}.mov" if kind == "shot" else f"prepared/{key}.wav"
        target = self.path(name)
        if clip is None:
            clip = video_facts(target) if kind == "shot" else sound_facts(target)
        digest = self.file(name, clip, data=f"prepared {key}".encode())
        made = {
            "source_sha256": item.get("sha256"),
            "prepared": str(target),
            "prepared_sha256": digest,
            **fields,
        }
        return report_item(kind, key, **made)

    def write_manifest(self, document: Doc, name: str = "manifest.json") -> Path:
        target = self.path(name)
        target.write_text(json.dumps(document), encoding="utf-8")
        return target

    def write_report(
        self, items: Iterable[Doc], manifest_path: Path | None = None, name: str = "report.json"
    ) -> Path:
        """Writes a prepare report; `manifest_path` gives the manifest it claims to come from."""
        claim = None
        if manifest_path is not None:
            claim = {"path": str(manifest_path), "sha256": sha256_of_file(manifest_path)}
        document: Doc = {
            "tool": "dvr-prepare",
            "prepare_version": 1,
            "created_at": CREATED_AT,
            "manifest": claim,
            "items": list(items),
        }
        target = self.path(name)
        target.write_text(json.dumps(document), encoding="utf-8")
        return target

    def plan(
        self, document: Doc, *, stale: StaleMode = "gap", shot_markers: bool = False
    ) -> ConformPlan:
        """Writes the manifest and plans it."""
        target = self.write_manifest(document)
        return self.planner.plan(target, PlanOptions(None, stale, shot_markers))

    def plan_with_report(
        self,
        document: Doc,
        items: Iterable[Doc],
        *,
        stale: StaleMode = "gap",
        shot_markers: bool = False,
    ) -> ConformPlan:
        """Plans a manifest with a prepare report of these items made from that very manifest."""
        target = self.write_manifest(document)
        report = self.write_report(items, target)
        return self.planner.plan(target, PlanOptions(report, stale, shot_markers))


def film(
    rig: Rig,
    stems: Sequence[Doc] = (),
    cues: Sequence[Doc] = (),
    *,
    shots: Sequence[Doc] | None = None,
    stale: StaleMode = "gap",
    shot_markers: bool = False,
    **project: Any,  # noqa: ANN401
) -> ConformPlan:
    """Two shots of 4 s (192 frames at 24 fps) unless others are given, with stems and cues."""
    pictures = [rig.ok_shot("a", 1), rig.ok_shot("b", 2)] if shots is None else list(shots)
    document = manifest(pictures, stems, cues, **project)
    return rig.plan(document, stale=stale, shot_markers=shot_markers)
