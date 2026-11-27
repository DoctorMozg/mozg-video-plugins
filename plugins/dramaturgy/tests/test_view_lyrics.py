"""The user's lyric file in the round folder: LRC lines on the shots they are sung over, plain
text marked untimed, and a file changed since the brief recorded it refused.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.errors import DramaError
from dramakit.package import Package
from dramakit.view_lyrics import LyricsView, lyrics_view
from fixtures_package import MakePackage, WritePackage
from package_docs import music_video, song_of
from review_cli_docs import Run
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture

# A song of 20 s over the four 4 s shots of the harbour example, so it runs on past the cut.
SECTIONS: list[Json] = [{"name": "Verse", "start_s": 0}, {"name": "Chorus", "start_s": 8}]
LRC = "lyrics.lrc"
Place = Callable[..., LyricsView]
# s03 laid over s02 from 5 s to 7 s; the main line is then s01, s02 and s04, 12 s.
INSERT = {"shots[2].insert_over": "s02", "shots[2].at_s": 1, "shots[2].planned_s": 2}


def recorded(words: bytes) -> Json:
    """The edits that make the example a music video whose song records this lyric file."""
    song = song_of(20, SECTIONS)
    song["lyrics_file"] = {"file": LRC, "sha256": hashlib.sha256(words).hexdigest()}
    return music_video(song)


@pytest.fixture
def placed(make_package: MakePackage, tmp_path: Path) -> Place:
    """The lyric view of `words`, written beside a package file in tmp_path, with `edits`."""

    def place(words: bytes, edits: Json | None = None) -> LyricsView:
        (tmp_path / LRC).write_bytes(words)
        package = make_package({**recorded(words), **(edits or {})})
        view = lyrics_view(package, tmp_path / "package.json")
        assert view is not None
        return view

    return place


def lines_of(view: LyricsView) -> list[str]:
    return view.text.splitlines()[1:]


class TestTimedLines:
    def test_each_line_lands_on_the_shot_it_is_sung_over_with_its_section(
        self, placed: Place
    ) -> None:
        view = placed(b"[00:01.00]first line\n[00:05.50] second line\n[00:13.25]third line\n")

        assert (view.timed, view.lines) == (True, 3)
        assert view.text.splitlines() == [
            "lyric file: brief.song.lyrics_file, its hash matching; timed (LRC): 3 sung lines, "
            "each at its second of the song with its section and the shots on screen there",
            "at 1 s in section 0 'Verse', on s01: first line",
            "at 5.5 s in section 0 'Verse', on s02: second line",
            "at 13.25 s in section 1 'Chorus', on s04: third line",
        ]

    def test_a_line_on_a_cut_belongs_to_the_shot_that_starts_there(self, placed: Place) -> None:
        view = placed(b"[00:04.00]on the cut\n")

        assert lines_of(view) == ["at 4 s in section 0 'Verse', on s02: on the cut"]

    def test_a_line_with_several_times_is_placed_at_each_in_the_order_of_the_song(
        self, placed: Place
    ) -> None:
        view = placed(b"[00:09.00][00:01.00]again\n[00:03.00]between\n")

        assert [line.split(",")[0] for line in lines_of(view)] == [
            "at 1 s in section 0 'Verse'",
            "at 3 s in section 0 'Verse'",
            "at 9 s in section 1 'Chorus'",
        ]

    def test_a_line_under_an_insert_names_the_insert_too(self, placed: Place) -> None:
        view = placed(b"[00:06.00]covered\n", INSERT)

        assert lines_of(view) == [
            "at 6 s in section 0 'Verse', on s02 under the insert s03: covered"
        ]

    def test_a_line_sung_after_the_last_shot_is_said_to_be_after_the_cut(
        self, placed: Place
    ) -> None:
        view = placed(b"[00:17.00]outro\n")

        assert lines_of(view) == ["at 17 s in section 1 'Chorus', after the cut ends: outro"]

    def test_a_song_with_no_sections_names_none(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        words = b"[00:02.00]plain\n"
        (tmp_path / LRC).write_bytes(words)
        package = make_package({**recorded(words), "brief.song.sections": None})

        view = lyrics_view(package, tmp_path / "package.json")

        assert view is not None
        assert lines_of(view) == ["at 2 s, on s01: plain"]

    def test_the_tags_of_the_file_and_of_its_words_are_not_lyrics(self, placed: Place) -> None:
        words = b"[ar:Someone]\n[ti:A song]\n[00:01.00]<00:01.00>one <00:01.50>word\n[00:02.00]\n"
        view = placed(words)

        assert lines_of(view) == [
            "at 1 s in section 0 'Verse', on s01: one word",
            "at 2 s in section 0 'Verse', on s01: (no words)",
        ]

    def test_an_offset_is_named_and_left_unapplied(self, placed: Place) -> None:
        view = placed(b"[offset:+500]\n[00:01.00]first\n")

        assert lines_of(view) == [
            "offset tag [offset:+500] is not applied: each second is the one its line is written "
            "with",
            "at 1 s in section 0 'Verse', on s01: first",
        ]

    def test_a_line_without_a_time_in_a_timed_file_is_listed_with_its_number(
        self, placed: Place
    ) -> None:
        view = placed(b"[Chorus]\n[00:01.00]first\n")

        assert lines_of(view)[0] == "no time tag, file line 1: [Chorus]"
        assert view.lines == 1


class TestUntimedText:
    def test_plain_text_is_numbered_and_marked_untimed(self, placed: Place) -> None:
        view = placed(b"[Verse]\nfirst line\n\nsecond line\n")

        assert (view.timed, view.lines) == (False, 3)
        assert view.text.splitlines() == [
            "lyric file: brief.song.lyrics_file, its hash matching; untimed: no line carries a "
            "time tag, so none is placed against the song or a shot; 3 lines, numbered as in the "
            "file",
            "   1  [Verse]",
            "   2  first line",
            "   4  second line",
        ]


class TestTheRecordedFile:
    def test_a_song_without_a_lyric_file_gives_no_view(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        package = make_package(music_video(song_of(20, SECTIONS)))

        assert lyrics_view(package, tmp_path / "package.json") is None

    def test_a_file_changed_since_the_brief_recorded_it_is_refused(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        package: Package = make_package(recorded(b"[00:01.00]as recorded\n"))
        (tmp_path / LRC).write_bytes(b"[00:01.00]changed after\n")

        with pytest.raises(DramaError, match=re.escape("changed since brief.song.lyrics_file")):
            lyrics_view(package, tmp_path / "package.json")


class TestTheViewCommand:
    def test_the_round_folder_holds_the_placed_lyrics(
        self, run_review: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        words = b"[00:05.00]second shot\n"
        (tmp_path / LRC).write_bytes(words)
        folder = tmp_path / "r1"

        status, out, err = run_review("view", write_package(recorded(words)), folder)

        assert (status, err) == (0, "")
        assert (folder / "lyrics.txt").read_text(encoding="utf-8").splitlines()[1] == (
            "at 5 s in section 0 'Verse', on s02: second shot"
        )
        assert (
            f"lyrics: 1 line of the lyric file, each at its second of the song, in {folder}" in out
        )

    def test_a_changed_lyric_file_stops_the_view_before_any_file_is_written(
        self, run_review: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        package = write_package(recorded(b"[00:05.00]as recorded\n"))
        (tmp_path / LRC).write_bytes(b"[00:05.00]changed\n")

        status, _, err = run_review("view", package, tmp_path / "r1")

        assert status == 2
        assert "has changed since brief.song.lyrics_file.sha256 recorded it" in err
        assert not (tmp_path / "r1").exists()
