"""Checkpointed comparisons against the incumbent of a stage reference match."""

from __future__ import annotations

import fcntl
import json
import logging
import math
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast

from PIL import Image, ImageDraw

from animkit.errors import AnimError
from animkit.stage_compare import StageComparer, flatten, read_picture
from animkit.stage_judge import StageJudgeRecorder, StageSheetMaker, StageVerdict
from animkit.stage_model import StageReader
from animkit.take_receipt import SourceFingerprint, parse_json, sha256, source_bytes

LOG = logging.getLogger(__name__)
VERSION = 1
STATE = "round.json"
COMPARE = "compare.png"
JUDGE = "judge"
StageName = Literal["candidate", "incumbent"]
StillName = Literal["reference", "candidate", "incumbent"]
STAGES: tuple[StageName, ...] = ("candidate", "incumbent")
_THUMBNAIL = (320, 320)


class SourceRecord(TypedDict):
    path: str
    sha256: str
    assets: dict[str, str]


class RoundState(TypedDict):
    round_version: int
    at: float
    reference: SourceRecord
    candidate: SourceRecord
    incumbent: SourceRecord
    stills: dict[str, str]
    best: str
    comparison: NotRequired[dict[str, object]]
    verdict: NotRequired[dict[str, object]]
    answer: NotRequired[dict[str, object]]


@dataclass(frozen=True)
class RoundBrief:
    reference: Path
    candidate: Path
    incumbent: Path
    at: float


def _stage_source(path: Path, at: float) -> SourceRecord:
    raw = source_bytes(path)
    stage = StageReader().parse(parse_json(path, raw), path.parent)
    if not 0 <= at <= stage.duration_s:
        raise AnimError(f"--at {at:g} is outside {path}'s 0 to {stage.duration_s:g} s")
    snapshot = SourceFingerprint.capture(path, raw, stage)
    return {"path": str(path), "sha256": snapshot.sha256, "assets": snapshot.assets}


def _check_stage(record: SourceRecord, at: float) -> None:
    path = Path(record["path"])
    current = _stage_source(path, at)
    previous = SourceFingerprint(record["sha256"], record["assets"])
    if current["sha256"] != previous.sha256:
        raise AnimError(f"stage source changed since the round was prepared: {path}")
    previous.check_assets(SourceFingerprint(current["sha256"], current["assets"]))


def _check_reference(record: SourceRecord) -> None:
    if sha256(Path(record["path"])) != record["sha256"]:
        raise AnimError(f"reference changed since the round was prepared: {record['path']}")


def _read_state(folder: Path) -> RoundState:
    path = folder / STATE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("round_version") != VERSION:
            raise ValueError("unsupported round version")
        at = data["at"]
        if type(at) not in (int, float) or not math.isfinite(at) or at < 0:
            raise ValueError("invalid round time")
        for key in ("reference", *STAGES):
            source = data[key]
            if (
                not isinstance(source, dict)
                or not isinstance(source.get("path"), str)
                or not Path(source["path"]).is_absolute()
                or not isinstance(source.get("sha256"), str)
                or not isinstance(source.get("assets"), dict)
            ):
                raise ValueError(f"invalid {key} identity")
        if not isinstance(data.get("stills"), dict) or not isinstance(data.get("best"), str):
            raise ValueError("invalid still checkpoints or incumbent")
    except (OSError, ValueError, KeyError) as error:
        raise AnimError(f"cannot read stage round {path}: {error}") from error
    return cast(RoundState, data)


def _write_state(folder: Path, state: RoundState) -> None:
    with tempfile.TemporaryDirectory(prefix=".state-", dir=folder) as temp:
        draft = Path(temp) / STATE
        draft.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        draft.replace(folder / STATE)


@contextmanager
def _locked(folder: Path, *, initialize: bool = False) -> Iterator[None]:
    if not initialize and not (folder / STATE).is_file():
        raise AnimError(f"{folder} has no stage round checkpoint")
    try:
        with (folder / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise AnimError(f"another process is working on round {folder}") from None
            yield
    except OSError as error:
        raise AnimError(f"stage round {folder}: {error}") from error


def _write_png(picture: Image.Image, path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix=".still-", dir=path.parent) as temp:
        draft = Path(temp) / "still.png"
        picture.save(draft)
        os.link(draft, path)


class StageRounds:
    def __init__(self, comparer: StageComparer | None = None) -> None:
        self._comparer = comparer or StageComparer()

    def prepare(self, brief: RoundBrief, folder: Path) -> Path:
        if os.path.lexists(folder):
            raise AnimError(
                f"{folder} already exists; use stage round resume for an existing round"
            )
        if not math.isfinite(brief.at) or brief.at < 0:
            raise AnimError("--at must be finite and nonnegative")
        reference = brief.reference.absolute()
        candidate = _stage_source(brief.candidate.absolute(), brief.at)
        incumbent = _stage_source(brief.incumbent.absolute(), brief.at)
        reference_record: SourceRecord = {
            "path": str(reference),
            "sha256": sha256(reference),
            "assets": {},
        }
        read_picture(reference).close()
        state: RoundState = {
            "round_version": VERSION,
            "at": brief.at,
            "reference": reference_record,
            "candidate": candidate,
            "incumbent": incumbent,
            "stills": {},
            "best": incumbent["path"],
        }
        try:
            folder.mkdir(parents=True)
        except OSError as error:
            raise AnimError(f"cannot create stage round {folder}: {error}") from error
        LOG.info("preparing stage round %s at %.3f s", folder, brief.at)
        with _locked(folder, initialize=True):
            _write_state(folder, state)
            return self._resume(folder.absolute(), state)

    def resume(self, folder: Path) -> Path:
        with _locked(folder):
            return self._resume(folder.absolute(), _read_state(folder))

    def _resume(self, folder: Path, state: RoundState) -> Path:
        _check_reference(state["reference"])
        for key in STAGES:
            _check_stage(state[key], state["at"])
        reference = self._still(folder, state, "reference")
        candidate = self._still(folder, state, "candidate")
        incumbent = self._still(folder, state, "incumbent")
        comparison = folder / COMPARE
        if "comparison" not in state or not comparison.is_file():
            with tempfile.TemporaryDirectory(prefix=".compare-", dir=folder) as temp:
                draft = Path(temp) / COMPARE
                metrics = self._comparer.run(reference, candidate, state["at"], draft)
                if not comparison.is_file():
                    os.link(draft, comparison)
            state["comparison"] = metrics.as_json()
            _write_state(folder, state)
        judge = folder / JUDGE
        if not judge.exists():
            with tempfile.TemporaryDirectory(prefix=".judge-", dir=folder) as temp:
                draft_judge = Path(temp) / JUDGE
                StageSheetMaker(self._comparer).make(
                    reference, candidate, incumbent, state["at"], draft_judge, published=judge
                )
                draft_judge.rename(judge)
        for name in ("sheet.md", "sheet.json", "plate-1.png", "plate-2.png"):
            if not (judge / name).is_file():
                raise AnimError(f"judge sheet is incomplete: {judge / name}")
        return judge / "sheet.md"

    def _still(self, folder: Path, state: RoundState, key: StillName) -> Path:
        path = folder / f"{key}.png"
        saved = state["stills"].get(key)
        if saved is not None:
            if not path.is_file() or sha256(path) != saved:
                raise AnimError(f"checkpointed still is missing or changed: {path}")
            LOG.info("reusing stage round still %s", path)
            return path
        record = state[key]
        if not os.path.lexists(path):
            source = Path(record["path"])
            if key == "reference":
                with read_picture(source) as picture:
                    _check_reference(record)
                    _write_png(picture, path)
            else:
                with self._comparer.scene_frame(source, state["at"]) as picture:
                    _check_stage(record, state["at"])
                    _write_png(picture, path)
        else:
            # A prior process can publish the still just before checkpointing its checksum.
            read_picture(path).close()
        state["stills"][key] = sha256(path)
        _write_state(folder, state)
        return path

    def record(self, folder: Path, answer: str) -> tuple[StageVerdict, Path]:
        with _locked(folder):
            state = _read_state(folder)
            if "verdict" in state:
                raise AnimError(f"{folder / STATE} already holds a verdict")
            if not (folder / JUDGE / "sheet.json").is_file():
                raise AnimError(f"{folder} has no complete judge sheet; run stage round resume")
            self._resume(folder.absolute(), state)
            verdict, recorded = StageJudgeRecorder().validate(folder / JUDGE, answer)
            selected: StageName = "candidate" if verdict.winner == "a" else "incumbent"
            state["best"] = state[selected]["path"]
            state["answer"] = recorded
            state["verdict"] = verdict.as_json()
            _write_state(folder, state)
        LOG.info("stage round %s chose %s (%s)", folder, state["best"], verdict.winner)
        return verdict, Path(state["best"])


def orientations(path: Path, prop: str, at: float, out: Path) -> Path:
    if os.path.lexists(out):
        raise AnimError(f"{out} already exists; choose a new PNG name")
    if out.suffix.lower() != ".png":
        raise AnimError(f"the orientation sheet must be a .png, got {out.name}")
    stage = StageReader().read(path)
    selected = next((item for item in stage.objects if item.id == prop), None)
    if selected is None:
        raise AnimError(f"{path} has no prop named {prop}")
    if not 0 <= at <= stage.duration_s:
        raise AnimError(f"--at {at:g} is outside the stage's 0 to {stage.duration_s:g} s")
    comparer = StageComparer()
    pitch, _, roll = selected.rotate
    keys = tuple(replace(key, yaw=None) for key in selected.keys)
    panels = []
    for yaw in (0, 90, 180, 270):
        turned = replace(selected, rotate=(pitch, float(yaw), roll), faces=None, keys=keys)
        take = replace(
            stage, objects=tuple(turned if item is selected else item for item in stage.objects)
        )
        with comparer.draw_stage(take, at) as picture:
            picture.thumbnail(_THUMBNAIL, Image.Resampling.LANCZOS)
            thumbnail = flatten(picture)
        panels.append((yaw, thumbnail))
    width, height = panels[0][1].size
    page = Image.new("RGB", (4 * width + 50, height + 72), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    draw.text((10, 8), f"{prop} · {at:g} s · local yaw", fill=(240, 240, 240))
    for index, (yaw, panel) in enumerate(panels):
        x = 10 + index * (width + 10)
        page.paste(panel, (x, 30))
        draw.text((x, height + 44), f"{yaw}°", fill=(240, 240, 240))
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        _write_png(page, out)
    except OSError as error:
        raise AnimError(f"cannot publish orientation sheet {out}: {error}") from error
    LOG.info("wrote four orientations for %s to %s", prop, out)
    return out
