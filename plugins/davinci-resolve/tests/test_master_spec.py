"""The rows a master file is judged by: read like the platform rows, dated on their own."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from dvrkit.master_spec import DEFAULT_MASTER_PATH, MasterSpec
from dvrkit.platform_specs import PlatformSpecs
from dvrkit.spec_reading import PlatformSpecsError


def shipped() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(DEFAULT_MASTER_PATH.read_text(encoding="utf-8"))
    return document


def write(folder: Path, document: dict[str, Any]) -> Path:
    path = folder / "master-spec.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestShippedRows:
    def test_they_state_a_quicktime_intraframe_picture_and_pcm_sound(self) -> None:
        preset = MasterSpec.load().preset
        assert preset.container_formats() == ("mov",)
        assert preset.video_codecs() == ("prores", "dnxhd")
        assert preset.audio_codecs() == ("pcm_s24le", "pcm_s16le")

    def test_they_state_nothing_a_master_leaves_to_the_project(self) -> None:
        preset = MasterSpec.load().preset
        asked = ("keyframe_gap_s", "closed_gop", "size", "fps_range", "loudness_target_lufs")
        assert preset.absent(asked) == asked

    def test_their_source_ids_do_not_reuse_a_platform_source(self) -> None:
        platform_ids = {source.source_id for source in PlatformSpecs.load().sources()}
        master_ids = {row.source_id for row in MasterSpec.load().preset.rows}
        assert master_ids.isdisjoint(platform_ids)


class TestAge:
    def test_a_row_is_stale_only_after_the_limit(self) -> None:
        spec = MasterSpec.load()
        edge = spec.verified_on + timedelta(days=spec.max_age_days)
        assert spec.stale_rows(edge) == ()
        assert len(spec.stale_rows(edge + timedelta(days=1))) == len(spec.preset.rows)


class TestRefusals:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"schema_version": 2}, "schema_version"),
            ({"max_age_days": 0}, "max_age_days"),
            ({"rows": []}, "needs at least one row"),
            ({"verified_on": "2026-01-01"}, "is after verified_on"),
            ({"extra": 1}, "unexpected"),
        ],
    )
    def test_a_file_that_breaks_the_schema_is_refused_by_name(
        self, tmp_path: Path, change: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(PlatformSpecsError, match=message):
            MasterSpec.load(write(tmp_path, {**shipped(), **change}))

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(PlatformSpecsError, match="cannot read the master spec"):
            MasterSpec.load(tmp_path / "gone.json")
