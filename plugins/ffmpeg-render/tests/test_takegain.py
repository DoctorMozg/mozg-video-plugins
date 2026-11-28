"""The take-gain side file."""

from __future__ import annotations

from pathlib import Path

import pytest
from ffkit.errors import ManifestError
from ffkit.takegain import load_take_gains


class TestLoadTakeGains:
    def write(self, tmp_path: Path, text: str) -> Path:
        path = tmp_path / "take_gain.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_it_reads_a_gain_in_db_for_each_shot_id(self, tmp_path: Path) -> None:
        found = load_take_gains(self.write(tmp_path, '{"s1": -9, "s2": 2.5}'))
        assert found == {"s1": -9.0, "s2": 2.5}

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("[1]", "must hold a JSON object"),
            ("{not json", "cannot be read"),
            ('{"s1": "loud"}', "the gain of shot s1 must be a number of dB"),
            ('{"s1": true}', "the gain of shot s1 must be a number of dB"),
            ('{"s1": {"target_lufs": -23}}', "the gain of shot s1 must be a number of dB"),
        ],
    )
    def test_anything_but_a_number_per_shot_is_refused(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        with pytest.raises(ManifestError, match=message):
            load_take_gains(self.write(tmp_path, text))

    def test_a_missing_file_is_a_manifest_error(self, tmp_path: Path) -> None:
        with pytest.raises(ManifestError, match="cannot be read"):
            load_take_gains(tmp_path / "none.json")
