"""A series episode through the real dvr-prepare and dvr-conform: titles with AAC sound, as an
ffmpeg title card is written, are converted by prepare like a shot's file, so the plan is ready."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

import pytest
from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_plan import ConformPlanner, PlanOptions
from dvrkit.conform_values import SERIES_INTRO, SERIES_OUTRO
from dvrkit.prepare_apply import Applier
from dvrkit.prepare_ffmpeg import FfmpegConverter
from dvrkit.prepare_io import Sha256Hasher
from dvrkit.prepare_model import REPORT_NAME
from dvrkit.prepare_plan import Planner, PlanSettings
from dvrkit.prepare_select import select_manifest
from dvrkit.probe import MediaProber
from dvrkit.probe_rules import ProbeRules
from manifest_docs import Doc, manifest, shot
from media_files import ClipSpec, make_clip, requires_ffmpeg

pytestmark = requires_ffmpeg

NOW = 1_800_000_000.0


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def aac_clip(folder: Path, name: str) -> Path:
    """A second of 24 fps H.264 with AAC, the way a title card comes out of ffmpeg."""
    return make_clip(folder, ClipSpec(name=name, frames=24, audio_codec="aac"))


def series_clip(path: Path) -> Doc:
    return {"file": path.name, "sha256": sha256(path), "length_s": 1.0}


@pytest.fixture
def episode(tmp_path: Path) -> Path:
    """The path of a manifest whose one shot, intro and outro are all AAC clips."""
    take = aac_clip(tmp_path, "a.mp4")
    block: Doc = {
        "series_id": "harbour",
        "episode": 1,
        "intro": series_clip(aac_clip(tmp_path, "intro.mp4")),
        "outro": series_clip(aac_clip(tmp_path, "outro.mp4")),
    }
    entry = shot("a", 1, status="ok", file=take.name, sha256=sha256(take), planned_s=1)
    document = manifest([entry], series=block)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def conform(manifest_path: Path, report: Path | None) -> list[tuple[str, str]]:
    planner = ConformPlanner(MediaProber(), sha256_of_file, lambda: NOW, ProbeRules())
    plan = planner.plan(manifest_path, PlanOptions(report))
    return [(each.code, each.path) for each in plan.findings if each.level == "fail"]


def prepare(manifest_path: Path) -> Path:
    out = manifest_path.parent / "prepared"
    plan = Planner(MediaProber(), Sha256Hasher()).plan(
        select_manifest(manifest_path), PlanSettings(out)
    )
    Applier(MediaProber(), Sha256Hasher(), FfmpegConverter()).apply(plan)
    return out / REPORT_NAME


class TestAnEpisodeWhoseTitlesCarryAac:
    def test_without_prepare_the_plan_is_blocked_by_the_titles(self, episode: Path) -> None:
        assert conform(episode, None) == [
            ("aac_audio", "/shots/0"),
            ("aac_audio", "/project/series/intro"),
            ("aac_audio", "/project/series/outro"),
        ]

    def test_prepare_selects_the_titles_beside_the_shots(self, episode: Path) -> None:
        selection = select_manifest(episode)

        assert [(each.kind, each.key) for each in selection.candidates] == [
            ("shot", "a"),
            ("shot", SERIES_INTRO),
            ("shot", SERIES_OUTRO),
        ]

    def test_after_prepare_the_plan_has_no_blocker(self, episode: Path) -> None:
        report = prepare(episode)

        assert conform(episode, report) == []
        written = cast("Doc", json.loads(report.read_text(encoding="utf-8")))
        statuses = {each["key"]: each["status"] for each in cast("list[Doc]", written["items"])}
        assert statuses == {"a": "prepared", SERIES_INTRO: "prepared", SERIES_OUTRO: "prepared"}
