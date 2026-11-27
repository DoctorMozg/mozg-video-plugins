"""A song analysis read and held to the song of a package: what it gives brief.song, and when it
is refused."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.package import Song, VocalSpan
from dramakit.song_analysis import SongAnalysisError, read_song_analysis, song_digest
from fixtures_package import SuiteExample

# The example measured a song with this sha256: two sung stretches to 11.4 s, downbeats to 10.02 s,
# and two of the five bars kept as hits.
EXAMPLE_SHA = "5d1c2f0a8e3b47c69a0d2e7f41b8c3d56e9f0a1b2c3d4e5f60718293a4b5c6d7"
SONG = Song(file="media/audio/song.wav", length_s=12.0)
DOWNBEATS = [0.42, 2.82, 5.22, 7.62, 10.02]
HITS = [2.82, 7.62]

WriteAnalysis = Callable[..., Path]


@pytest.fixture
def write_analysis(suite_example: SuiteExample, tmp_path: Path) -> WriteAnalysis:
    """Writes the contract example with these edits, leaving out the members and methods named."""

    def write(
        edits: Mapping[str, object] | None = None,
        without: tuple[str, ...] = (),
        methods: tuple[str, ...] = (),
    ) -> Path:
        path = tmp_path / "analysis.json"
        document = edited(suite_example("song-analysis", "song"), edits or {})
        for name in without:
            del document[name]
        for name in methods:
            del document["method"][name]
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


class TestTheFieldsOfTheSong:
    def test_the_contract_example_gives_every_measure(self, write_analysis: WriteAnalysis) -> None:
        analysis = read_song_analysis(write_analysis())

        assert analysis.brief_fields(SONG, EXAMPLE_SHA) == {
            "vocal_activity": [{"from_s": 1.02, "to_s": 4.6}, {"from_s": 6.2, "to_s": 11.4}],
            "downbeats_s": DOWNBEATS,
            "hits_s": HITS,
        }

    def test_an_analysis_of_the_beats_alone_gives_no_vocal_field(
        self, write_analysis: WriteAnalysis
    ) -> None:
        path = write_analysis(
            without=("vocal_activity", "vocal_source"), methods=("vocal_activity", "separation")
        )

        fields = read_song_analysis(path).brief_fields(SONG, EXAMPLE_SHA)

        assert fields == {"downbeats_s": DOWNBEATS, "hits_s": HITS}

    def test_an_analysis_of_version_0_1_gives_no_hits(self, write_analysis: WriteAnalysis) -> None:
        path = write_analysis(
            {"contract_version": "0.1.0"}, without=("hits_s", "hits_share"), methods=("hits",)
        )

        analysis = read_song_analysis(path)

        assert analysis.hits_s is None
        assert "hits_s" not in analysis.brief_fields(SONG, EXAMPLE_SHA)

    def test_an_analysis_of_the_voice_alone_gives_no_downbeats(
        self, write_analysis: WriteAnalysis
    ) -> None:
        path = write_analysis(
            without=("beats_s", "downbeats_s", "hits_s", "hits_share"), methods=("beats", "hits")
        )

        fields = read_song_analysis(path).brief_fields(SONG, EXAMPLE_SHA)

        assert list(fields) == ["vocal_activity"]

    def test_a_song_with_no_voice_gives_an_empty_vocal_field(
        self, write_analysis: WriteAnalysis
    ) -> None:
        analysis = read_song_analysis(write_analysis({"vocal_activity": []}))

        assert analysis.vocal_activity == ()
        assert analysis.brief_fields(SONG, EXAMPLE_SHA)["vocal_activity"] == []

    def test_a_measure_on_the_last_second_of_the_song_is_inside(
        self, write_analysis: WriteAnalysis
    ) -> None:
        analysis = read_song_analysis(write_analysis({"vocal_activity[1].to_s": 12.0}))

        assert analysis.brief_fields(SONG, EXAMPLE_SHA)["vocal_activity"] == [
            {"from_s": 1.02, "to_s": 4.6},
            {"from_s": 6.2, "to_s": 12.0},
        ]

    def test_the_spans_are_read_in_seconds_of_the_song(self, write_analysis: WriteAnalysis) -> None:
        assert read_song_analysis(write_analysis()).vocal_activity == (
            VocalSpan(from_s=1.02, to_s=4.6),
            VocalSpan(from_s=6.2, to_s=11.4),
        )


class TestAnAnalysisThatDoesNotFit:
    def test_an_analysis_of_another_song_is_refused(self, write_analysis: WriteAnalysis) -> None:
        path = write_analysis()
        analysis = read_song_analysis(path)

        with pytest.raises(SongAnalysisError) as refusal:
            analysis.brief_fields(SONG, "0" * 64)

        assert str(refusal.value) == (
            f"the song analysis {path} measured the song with sha256 {EXAMPLE_SHA}, and "
            f"brief.song.file media/audio/song.wav has sha256 {'0' * 64}; analyse that file"
        )

    @pytest.mark.parametrize(
        ("edits", "where"),
        [
            ({"vocal_activity[1].to_s": 12.5}, "vocal_activity[1].to_s is 12.5 s"),
            ({"downbeats_s[4]": 12.4}, "downbeats_s[4] is 12.4 s"),
            ({"hits_s[1]": 12.4}, "hits_s[1] is 12.4 s"),
        ],
        ids=["a sung stretch", "a downbeat", "a hit"],
    )
    def test_a_measure_past_the_end_of_the_song_is_refused(
        self, write_analysis: WriteAnalysis, edits: Mapping[str, object], where: str
    ) -> None:
        analysis = read_song_analysis(write_analysis(edits))

        with pytest.raises(SongAnalysisError, match="past the 12 s of the song") as refusal:
            analysis.brief_fields(SONG, EXAMPLE_SHA)

        assert where in str(refusal.value)

    def test_a_file_that_breaks_the_contract_is_refused_with_the_break(
        self, write_analysis: WriteAnalysis
    ) -> None:
        path = write_analysis({"song.sha256": "not a hash"})

        with pytest.raises(SongAnalysisError) as refusal:
            read_song_analysis(path)

        assert str(refusal.value).startswith(
            f"the song analysis {path} breaks the song-analysis contract: song.sha256 "
        )

    def test_hits_without_the_bar_grid_they_sit_on_are_refused(
        self, write_analysis: WriteAnalysis
    ) -> None:
        path = write_analysis(without=("beats_s", "downbeats_s"), methods=("beats",))

        with pytest.raises(SongAnalysisError, match="downbeats_s member is required"):
            read_song_analysis(path)

    def test_a_file_that_is_no_json_is_refused_with_its_name(self, tmp_path: Path) -> None:
        path = tmp_path / "analysis.json"
        path.write_text("{", encoding="utf-8")

        with pytest.raises(SongAnalysisError, match=r"the song analysis .* is not valid JSON"):
            read_song_analysis(path)


class TestTheSongFile:
    def test_the_song_is_hashed_from_the_folder_of_the_package(self, tmp_path: Path) -> None:
        (tmp_path / "song.wav").write_bytes(b"abc")

        digest = song_digest(tmp_path, Song(file="song.wav", length_s=1.0))

        assert digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    def test_a_song_file_that_is_not_there_is_refused_by_its_field(self, tmp_path: Path) -> None:
        with pytest.raises(SongAnalysisError, match=r"^brief.song.file gone.wav was not found at "):
            song_digest(tmp_path, Song(file="gone.wav", length_s=1.0))
