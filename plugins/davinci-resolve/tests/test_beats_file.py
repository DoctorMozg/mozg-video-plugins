"""The beats file of `ffkit beats`, read for the song analysis: a real file, tied to its song."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from dvrkit.song_analysis import BeatGrid, HitMap, SongAnalysisRefused, read_beats_file

# Written by `ffkit beats --tracker numpy` on a synthetic 16 s click track with accented bars.
FFKIT_FILE = Path(__file__).parent / "golden" / "ffkit_beats.json"
Doc = dict[str, Any]


@pytest.fixture
def document() -> Doc:
    loaded: Doc = json.loads(FFKIT_FILE.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture
def song(tmp_path: Path) -> Path:
    path = tmp_path / "song.wav"
    path.write_bytes(b"stand-in song bytes")
    return path


def write_beats(tmp_path: Path, document: Doc, song: Path | None = None) -> Path:
    """The ffkit file with its song tied to `song`, as ffkit does for the song it was given."""
    if song is not None:
        document["song"] = {
            "file": str(song),
            "sha256": hashlib.sha256(song.read_bytes()).hexdigest(),
        }
    path = tmp_path / "beats.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestReadBeatsFile:
    def test_the_beats_and_downbeats_come_back_with_the_tool_that_found_them(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        grid, _ = read_beats_file(write_beats(tmp_path, document, song), song)
        assert isinstance(grid, BeatGrid)
        assert grid.beats_s == tuple(document["beats_s"])
        assert grid.downbeats_s == tuple(document["downbeats_s"])
        assert (grid.model.name, grid.model.version) == ("ffkit beats numpy tracker", "0.21.0")

    def test_the_hits_come_back_with_their_share_and_the_rule_that_ranked_them(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        _, hits = read_beats_file(write_beats(tmp_path, document, song), song)
        assert isinstance(hits, HitMap)
        assert (hits.hits_s, hits.share) == (tuple(document["hits_s"]), 0.25)
        assert hits.rule.name == "ffkit beats"

    def test_a_file_without_hits_gives_none(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        for name in ("hits_s", "hits_share"):
            del document[name]
        del document["method"]["hits"]
        grid, hits = read_beats_file(write_beats(tmp_path, document, song), song)
        assert grid.beats_s
        assert hits is None

    def test_a_file_made_from_another_song_is_refused(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        with pytest.raises(ValueError, match="made from another song"):
            read_beats_file(write_beats(tmp_path, document), song)

    def test_a_voice_map_without_beats_is_refused(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        for name in ("beats_s", "downbeats_s", "hits_s", "hits_share"):
            del document[name]
        document["vocal_source"] = "stem"
        document["vocal_activity"] = [{"from_s": 1.0, "to_s": 2.0}]
        document["method"] = {"vocal_activity": {"name": "a rule", "version": "1"}}
        with pytest.raises(ValueError, match="holds no beats_s"):
            read_beats_file(write_beats(tmp_path, document, song), song)

    def test_a_file_that_breaks_the_contract_names_where(
        self, tmp_path: Path, song: Path, document: Doc
    ) -> None:
        document["beats_s"] = [1.0, 0.5]
        with pytest.raises(SongAnalysisRefused, match="beats_s/1"):
            read_beats_file(write_beats(tmp_path, document, song), song)

    def test_text_that_is_no_json_is_refused_with_the_file_named(
        self, tmp_path: Path, song: Path
    ) -> None:
        path = tmp_path / "beats.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ValueError, match=r"beats\.json is not valid JSON"):
            read_beats_file(path, song)
