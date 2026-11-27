"""`dvr-verify --platform master` on a ProRes episode master as a series pilot makes it, and the
delivery recipe under its own id."""

from __future__ import annotations

import io
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from dvrkit.master_spec import MasterSpec
from dvrkit.verify_cli import execute, parse_args
from dvrkit.verify_run import Services
from media_files import ClipSpec, make_clip, requires_ffmpeg

SIZE = (768, 1344)
DAY = date(2026, 11, 7)


def run(*argv: str, today: date = DAY) -> tuple[int, dict[str, Any]]:
    out, err = io.StringIO(), io.StringIO()
    status = execute(parse_args(argv), out, err, Services(today=lambda: today))
    return status, json.loads(out.getvalue()) if out.getvalue() else {"error": err.getvalue()}


def levels(document: dict[str, Any]) -> dict[str, str]:
    return {check["id"]: check["level"] for check in document["checks"]}


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("verify_master")
    prores = ClipSpec(
        name="episode.mov",
        frames=48,
        size=SIZE,
        video_codec="prores_ks",
        pix_fmt="yuv422p10le",
        audio_codec="pcm_s24le",
        video_args=("-profile:v", "3"),
    )
    delivery = ClipSpec(name="episode.mp4", frames=48, size=SIZE, gop=24, audio_codec="aac")
    return {c.name: make_clip(folder, c) for c in (prores, delivery)}


@requires_ffmpeg
class TestMasterPreset:
    def test_a_prores_master_at_the_project_size_and_rate_verifies_clean(
        self, clips: dict[str, Path]
    ) -> None:
        status, document = run(
            str(clips["episode.mov"]), "--platform", "master", "--json",
            "--expect", "size=768x1344", "--expect", "fps=24", "--expect", "audio_rate=48000",
        )  # fmt: skip
        assert status == 0, document
        found = levels(document)
        assert found["container"] == found["video"] == found["audio"] == "pass"
        assert found["gop"] == "skip"
        assert {claim["status"] for claim in document["claims"]} == {"verified"}

    def test_a_master_of_another_size_than_the_project_is_contradicted(
        self, clips: dict[str, Path]
    ) -> None:
        status, document = run(
            str(clips["episode.mov"]), "--platform", "master", "--json", "--expect", "size=768x1366"
        )
        assert status == 1
        [claim] = document["claims"]
        assert claim["status"] == "contradicted"

    def test_a_delivery_file_is_not_a_master(self, clips: dict[str, Path]) -> None:
        status, document = run(str(clips["episode.mp4"]), "--platform", "master", "--json")
        assert status == 1
        found = levels(document)
        assert (found["container"], found["video"], found["audio"]) == ("fail", "fail", "fail")

    def test_the_rows_are_dated_on_their_own(self, clips: dict[str, Path]) -> None:
        spec = MasterSpec.load()
        _, document = run(str(clips["episode.mov"]), "--platform", "master", "--json")
        assert document["preset_verified_on"] == spec.verified_on.isoformat()

    def test_old_rows_make_the_master_preset_stale(self, clips: dict[str, Path]) -> None:
        spec = MasterSpec.load()
        late = spec.verified_on + timedelta(days=spec.max_age_days + 30)
        _, document = run(str(clips["episode.mov"]), "--platform", "master", "--json", today=late)
        assert [warning["code"] for warning in document["warnings"]] == ["preset_stale"]


@requires_ffmpeg
class TestDeliveryRecipe:
    def test_the_old_recipe_keeps_judging_a_delivery_file_under_its_own_id(
        self, clips: dict[str, Path]
    ) -> None:
        status, document = run(
            str(clips["episode.mp4"]), "--platform", "delivery", "--json", "--expect", "fps=24"
        )
        found = levels(document)
        assert (found["container"], found["video"]) == ("fail", "fail")
        assert status == 1

    def test_a_prores_master_fails_the_delivery_recipe(self, clips: dict[str, Path]) -> None:
        status, document = run(str(clips["episode.mov"]), "--platform", "delivery", "--json")
        assert status == 1
        assert levels(document)["container"] == "fail"

    def test_an_unknown_id_lists_both_names(self, clips: dict[str, Path]) -> None:
        status, document = run(str(clips["episode.mov"]), "--platform", "tiktoc")
        assert status == 2
        assert "known: " in str(document["error"])
        assert str(document["error"]).rstrip().endswith("delivery, master")
