"""The limit on picture that plays with no cut: read from a dated file, with its source."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dvrkit.pacing import DEFAULT_PATH, PacingError, UncutLimit


def write(folder: Path, **more: object) -> Path:
    document: dict[str, object] = {
        "schema_version": 1,
        "max_uncut_s": 4,
        "source": "a rule of the suite, 2026-11-07",
        "untested": True,
        **more,
    }
    path = folder / "pacing.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestTheShippedLimit:
    def test_it_is_four_seconds_with_a_source_and_marked_untested(self) -> None:
        limit = UncutLimit.load()

        assert (limit.max_s, limit.untested) == (4.0, True)
        assert "2026-11-07" in limit.source
        assert DEFAULT_PATH.name == "pacing.json"


class TestReadingTheFile:
    def test_a_file_gives_its_value_and_source(self, tmp_path: Path) -> None:
        limit = UncutLimit.load(write(tmp_path, max_uncut_s=2.5, source="a house rule"))

        assert (limit.max_s, limit.source) == (2.5, "a house rule")

    @pytest.mark.parametrize(
        ("more", "message"),
        [
            pytest.param({"max_uncut_s": 0}, "max_uncut_s 0 must be a positive number", id="zero"),
            pytest.param({"max_uncut_s": "4"}, "max_uncut_s '4' must be a positive", id="text"),
            pytest.param({"max_uncut_s": True}, "max_uncut_s True must be a positive", id="bool"),
            pytest.param({"source": ""}, "source must say where the limit comes from", id="source"),
            pytest.param({"untested": "yes"}, "untested must be true or false", id="untested"),
            pytest.param({"schema_version": 2}, "schema_version 2 is not supported", id="version"),
            pytest.param({"extra": 1}, "unknown keys ['extra']", id="unknown"),
        ],
    )
    def test_a_faulty_file_is_refused_with_its_fault(
        self, tmp_path: Path, more: dict[str, object], message: str
    ) -> None:
        with pytest.raises(PacingError, match=message.replace("[", r"\[").replace("]", r"\]")):
            UncutLimit.load(write(tmp_path, **more))

    def test_a_missing_file_is_refused_by_name(self, tmp_path: Path) -> None:
        with pytest.raises(PacingError, match="cannot read the pacing file"):
            UncutLimit.load(tmp_path / "none.json")

    def test_a_file_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "pacing.json"
        path.write_text("{", encoding="utf-8")

        with pytest.raises(PacingError, match="is not valid JSON"):
            UncutLimit.load(path)
