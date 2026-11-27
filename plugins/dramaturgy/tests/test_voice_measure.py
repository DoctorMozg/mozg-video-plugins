"""measured_duration_s written from the voiced files of a folder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dramakit.errors import DramaError
from dramakit.media_probe import UnreadableMedia
from dramakit.voice_measure import measure_voices

LINES = [{"id": "L1", "text": "a"}, {"id": "L2", "text": "b"}]
LENGTHS = {"L1.wav": 9.3141, "L2.mp3": 4.0}


def fake_probe(path: Path) -> float:
    if path.name not in LENGTHS:
        raise UnreadableMedia("cannot be read by ffprobe: no audio")
    return LENGTHS[path.name]


@pytest.fixture
def package(tmp_path: Path) -> Path:
    path = tmp_path / "package.json"
    path.write_text(json.dumps({"package_id": "x", "narration": LINES}, indent=2) + "\n")
    return path


@pytest.fixture
def voices(tmp_path: Path) -> Path:
    folder = tmp_path / "voice"
    folder.mkdir()
    return folder


def stored(path: Path) -> list[dict[str, object]]:
    document: dict[str, list[dict[str, object]]] = json.loads(path.read_text())
    return document["narration"]


class TestMeasureVoices:
    def test_each_line_gets_the_length_of_its_file_rounded_to_milliseconds(
        self, package: Path, voices: Path
    ) -> None:
        (voices / "L1.wav").touch()
        (voices / "L2.mp3").touch()

        report = measure_voices(package, voices, fake_probe)

        assert dict(report.measured) == {"L1": 9.314, "L2": 4.0}
        assert [line["measured_duration_s"] for line in stored(package)] == [9.314, 4.0]

    def test_a_line_with_no_file_is_listed_and_the_others_are_written(
        self, package: Path, voices: Path
    ) -> None:
        (voices / "L1.wav").touch()
        (voices / "L2-raw.mp3").touch()

        report = measure_voices(package, voices, fake_probe)

        assert report.missing == ("L2",)
        assert [line.get("measured_duration_s") for line in stored(package)] == [9.314, None]

    def test_an_unreadable_file_refuses_the_run_and_leaves_the_package_alone(
        self, package: Path, voices: Path
    ) -> None:
        before = package.read_text()
        (voices / "L1.wav").touch()
        (voices / "L2.wav").touch()

        with pytest.raises(DramaError, match="L2\\.wav has no length to record"):
            measure_voices(package, voices, fake_probe)

        assert package.read_text() == before

    def test_two_files_for_one_line_are_refused(self, package: Path, voices: Path) -> None:
        (voices / "L1.wav").touch()
        (voices / "L1.mp3").touch()

        with pytest.raises(DramaError, match="more than one voiced file"):
            measure_voices(package, voices, fake_probe)
