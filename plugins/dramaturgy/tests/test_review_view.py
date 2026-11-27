"""The files a judge reads of a package: its view, the numbered script, the facts for the sound,
the shots in play order, every other value under its path and the beats on the timeline.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.errors import DramaError
from dramakit.review_audio import audio_text
from dramakit.review_shots import judged_package, shots_text
from dramakit.review_timeline import timeline_text
from dramakit.review_view import (
    AUDIO_FILE,
    PARTS_FILE,
    SCRIPT_FILE,
    SHOTS_FILE,
    TIMELINE_FILE,
    VIEW_FILE,
    ViewReport,
    numbered_script,
    parts_text,
    write_view,
)
from dramakit.view_lyrics import LYRICS_FILE, LyricsView
from package_docs import music_video, song_of

SCRIPT_LINE_3 = (
    "Mist lies on flat water. Fishing boats rock at their moorings and nothing else moves."
)


class TestNumberedScript:
    def test_each_line_is_numbered_from_one(self) -> None:
        assert numbered_script(["INT. PIER - DAY", "", "Mara waits."]) == (
            "   1  INT. PIER - DAY\n   2  \n   3  Mara waits.\n"
        )

    def test_a_script_of_no_lines_gives_no_text(self) -> None:
        assert numbered_script([]) == ""

    def test_a_number_of_four_digits_still_fits_the_column(self) -> None:
        assert numbered_script(["x"] * 1000).splitlines()[-1] == "1000  x"


class TestPartsText:
    def test_each_value_is_one_line_under_its_path(self) -> None:
        view = {"brief": {"tone": "calm", "runtime_s": 16}, "script": {"beats": [{"id": "b1"}]}}

        assert parts_text(view) == "brief.tone: calm\nbrief.runtime_s: 16\nscript.beats[0].id: b1\n"

    def test_empty_values_and_null_are_written_so_a_judge_sees_them(self) -> None:
        view = {"narration": [], "brief": {"song": None, "constraints": {}}}

        assert parts_text(view).splitlines() == [
            "narration: []",
            "brief.song: -",
            "brief.constraints: {}",
        ]

    def test_the_shots_are_left_to_their_own_file(self) -> None:
        assert parts_text({"shots": [{"id": "s01"}], "package_id": "p"}) == "package_id: p\n"

    def test_text_is_written_as_it_is_so_a_quote_of_it_greps(self) -> None:
        view = {"brief": {"idea": 'a "quiet" morning, no \\ escapes, café'}}

        assert parts_text(view) == 'brief.idea: a "quiet" morning, no \\ escapes, café\n'


class TestWriteView:
    def test_the_judge_reads_the_package_without_its_tail(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        write_view(make_artifact(), tmp_path / "r1")

        seen = json.loads((tmp_path / "r1" / VIEW_FILE).read_text(encoding="utf-8"))

        assert "tail" not in seen
        assert seen["script"]["beats"][0]["id"] == "b1"

    def test_script_lines_are_numbered_as_the_paths_count_them(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        write_view(make_artifact(), tmp_path / "r1")

        lines = (tmp_path / "r1" / SCRIPT_FILE).read_text(encoding="utf-8").splitlines()

        assert lines[2].split(maxsplit=1) == ["3", SCRIPT_LINE_3]

    def test_the_sound_judges_read_the_lines_the_package_gives_them(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        artifact = make_artifact()

        write_view(artifact, tmp_path / "r1")

        assert (tmp_path / "r1" / AUDIO_FILE).read_text(encoding="utf-8") == audio_text(
            artifact.view
        )

    def test_a_package_without_its_script_gives_an_empty_script_file(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        write_view(make_artifact(script=None), tmp_path / "r1")

        assert (tmp_path / "r1" / SCRIPT_FILE).read_text(encoding="utf-8") == ""

    def test_the_folder_and_the_ones_above_it_are_made(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        report = write_view(make_artifact(), tmp_path / "task" / "r1")

        assert report.folder == tmp_path / "task" / "r1"
        assert sorted(each.name for each in report.folder.iterdir()) == [
            AUDIO_FILE,
            PARTS_FILE,
            SCRIPT_FILE,
            SHOTS_FILE,
            TIMELINE_FILE,
            VIEW_FILE,
        ]

    def test_files_of_an_earlier_round_are_replaced_whole(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"
        folder.mkdir()
        (folder / SCRIPT_FILE).write_text(
            "an old script that was much longer\n" * 50, encoding="utf-8"
        )

        write_view(make_artifact(script="Mara waits.\n"), folder)

        assert (folder / SCRIPT_FILE).read_text(encoding="utf-8") == "   1  Mara waits.\n"

    def test_characters_beyond_ascii_reach_the_judge_as_they_are(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        text = "calm \N{EM DASH} not slow"

        write_view(make_artifact({"brief.tone": text}), tmp_path / "r1")

        assert text in (tmp_path / "r1" / VIEW_FILE).read_text(encoding="utf-8")

    def test_a_folder_that_is_a_file_is_refused(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        (tmp_path / "taken").write_text("text", encoding="utf-8")

        with pytest.raises(DramaError, match="cannot create"):
            write_view(make_artifact(), tmp_path / "taken")


WORDS = b"[00:01.00]first line\n"


def with_lyrics(words: bytes = WORDS) -> dict[str, object]:
    """The edits that make the example a music video whose song records a lyric file of `words`."""
    song = song_of(16)
    song["lyrics_file"] = {"file": "lyrics.lrc", "sha256": hashlib.sha256(words).hexdigest()}
    return music_video(song)


class TestTheLyricsOfTheSong:
    def test_a_recorded_lyric_file_is_written_beside_the_other_files(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        (tmp_path / "lyrics.lrc").write_bytes(WORDS)

        report = write_view(
            make_artifact(with_lyrics()), tmp_path / "r1", package_file=tmp_path / "p.json"
        )

        assert (tmp_path / "r1" / LYRICS_FILE).read_text(encoding="utf-8").splitlines()[1:] == [
            "at 1 s, on s01: first line"
        ]
        assert report.lyrics == LyricsView(
            (tmp_path / "r1" / LYRICS_FILE).read_text(encoding="utf-8"), 1, timed=True
        )

    def test_a_song_without_one_writes_no_lyric_file(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        report = write_view(
            make_artifact(music_video(song_of(16))), tmp_path / "r1", package_file=tmp_path / "p"
        )

        assert (report.lyrics, (tmp_path / "r1" / LYRICS_FILE).exists()) == (None, False)

    def test_a_package_with_no_shot_yet_has_nothing_to_place_the_words_on(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        artifact = make_artifact({**with_lyrics(b"changed"), "shots": []})

        assert write_view(artifact, tmp_path / "r1", package_file=tmp_path / "p").lyrics is None

    def test_a_recorded_lyric_file_needs_the_package_file_to_be_found(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        with pytest.raises(ValueError, match="given no package file"):
            write_view(make_artifact(with_lyrics()), tmp_path / "r1")

        assert not (tmp_path / "r1").exists()

    @pytest.mark.parametrize(
        ("timed", "how"), [(True, "each at its second of the song"), (False, "untimed")]
    )
    def test_the_report_names_the_lyric_file_and_how_it_is_shown(
        self, timed: bool, how: str
    ) -> None:
        report = ViewReport(Path("/work/r1"), 1, 1, 1, 1, lyrics=LyricsView("", 12, timed))

        assert report.text().splitlines()[-1] == (
            f"lyrics: 12 lines of the lyric file, {how}, in /work/r1/lyrics.txt"
        )


class TestTheReport:
    def test_it_counts_what_was_written(self, make_artifact: MakeArtifact, tmp_path: Path) -> None:
        artifact = make_artifact()

        report = write_view(artifact, tmp_path / "r1")

        assert report.package_keys == len(artifact.view)
        assert report.script_lines == len(artifact.lines)
        assert report.audio_lines == len(audio_text(artifact.view).splitlines())
        assert report.shot_records == 4  # the shots of the example
        assert report.part_lines == len(parts_text(artifact.view).splitlines())
        assert report.timeline_lines == 5  # the main line, then two lines for each of two beats

    def test_the_shot_judges_get_every_shot_in_play_order(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        artifact = make_artifact()

        write_view(artifact, tmp_path / "r1")

        assert (tmp_path / "r1" / SHOTS_FILE).read_text(encoding="utf-8") == shots_text(
            artifact.view, judged_package(artifact.view)
        )

    def test_the_parts_and_the_timeline_are_written_beside_the_view(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        artifact = make_artifact()

        write_view(artifact, tmp_path / "r1")

        written = {
            name: (tmp_path / "r1" / name).read_text(encoding="utf-8")
            for name in [PARTS_FILE, TIMELINE_FILE]
        }
        assert written == {
            PARTS_FILE: parts_text(artifact.view),
            TIMELINE_FILE: timeline_text(artifact.view, judged_package(artifact.view)),
        }

    def test_an_act_keeps_its_shots_in_the_shots_file_and_leaves_the_rest_whole(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        artifact = make_artifact({"script.beats[0].act": 1, "script.beats[1].act": 2})

        report = write_view(artifact, tmp_path / "r1", act=2)

        assert (report.shot_records, report.act) == (3, 2)
        assert report.audio_lines == len(audio_text(artifact.view).splitlines())

    def test_an_act_that_cannot_be_shown_writes_nothing(
        self, make_artifact: MakeArtifact, tmp_path: Path
    ) -> None:
        with pytest.raises(DramaError, match="no beat names an act"):
            write_view(make_artifact(), tmp_path / "r1", act=1)

        assert not (tmp_path / "r1").exists()

    def test_the_text_names_the_counts_and_the_folder(self) -> None:
        report = ViewReport(Path("/work/r1"), 12, 14, 15, 9, 380, 21)

        assert report.text().splitlines() == [
            "view: 12 package keys and 14 script lines in /work/r1",
            "audio: 15 lines for the sound judges in /work/r1/audio.txt",
            "shots: 9 shots in play order for the shot judges in /work/r1/shots.txt",
            "parts: 380 lines, every value but the shots, in /work/r1/parts.txt",
            "timeline: 21 lines of beats and song sections in /work/r1/timeline.txt",
        ]

    def test_the_text_names_the_act_the_shots_were_kept_for(self) -> None:
        text = ViewReport(Path("/work/r1"), 12, 14, 15, 1, act=2).text()

        assert text.splitlines()[2] == (
            "shots: 1 shot of act 2 and its neighbours for the shot judges in /work/r1/shots.txt"
        )

    def test_one_of_a_kind_is_said_in_the_singular(self) -> None:
        text = ViewReport(Path("/work/r1"), 1, 1, 1, 1, 1, 1).text()

        assert "1 package key and 1 script line in" in text
        assert "audio: 1 line for" in text
        assert "shots: 1 shot in play order" in text
        assert "parts: 1 line, every value" in text
        assert "timeline: 1 line of beats" in text

    def test_an_episode_adds_the_line_of_its_canon_sheet(self) -> None:
        text = ViewReport(Path("/work/r1"), 1, 1, 1, 1, canon_questions=5).text()

        assert (
            text.splitlines()[-1]
            == "canon: 5 questions on the series canon in /work/r1/canon_sheet.txt"
        )
