"""The local files a package names, found from the places that name them."""

from __future__ import annotations

from cue_docs import cue_doc, only
from dramakit.package_files import NamedFile, named_files
from fixtures_package import MakePackage

SONG_AND_SCRIPT = {
    "brief.song": {"file": "song.mp3", "length_s": 16},
    "brief.source_script": {"file": "own.fountain", "sha256": "a" * 64},
}


class TestNamedFiles:
    def test_a_generated_package_names_no_file_besides_its_script(
        self, make_package: MakePackage
    ) -> None:
        assert named_files(make_package()) == ()

    def test_a_footage_package_names_its_assets_clips_and_transcripts_in_package_order(
        self, make_package: MakePackage
    ) -> None:
        assert named_files(make_package(base="kitchen")) == (
            NamedFile("after-photo.jpg", "assets[0].file"),
            NamedFile("A001_C003.mov", "footage[0].file"),
            NamedFile("A001_C003.srt", "footage[0].transcript_ref"),
            NamedFile("A001_C007.mov", "footage[1].file"),
        )

    def test_the_song_and_the_script_the_user_supplied_come_first(
        self, make_package: MakePackage
    ) -> None:
        names = named_files(make_package(SONG_AND_SCRIPT, base="kitchen"))

        assert [each.where for each in names[:2]] == [
            "brief.source_script.file",
            "brief.song.file",
        ]
        assert [each.name for each in names[:2]] == ["own.fountain", "song.mp3"]

    def test_an_asset_that_is_only_described_names_no_file(self, make_package: MakePackage) -> None:
        package = make_package({"assets[0].file": None}, base="kitchen")

        assert "assets[0].file" not in {each.where for each in named_files(package)}

    def test_a_clip_without_a_transcript_names_only_its_file(
        self, make_package: MakePackage
    ) -> None:
        names = named_files(make_package(base="kitchen"))

        assert [each.where for each in names if each.where.startswith("footage[1]")] == [
            "footage[1].file"
        ]

    def test_a_name_is_kept_as_the_package_writes_it(self, make_package: MakePackage) -> None:
        package = make_package({"footage[1].file": "takes/day 2/A001_C007.mov"}, base="kitchen")

        assert NamedFile("takes/day 2/A001_C007.mov", "footage[1].file") in named_files(package)


class TestNamedCueFiles:
    def test_a_cue_that_names_a_file_is_named_after_the_clips(
        self, make_package: MakePackage
    ) -> None:
        crash = cue_doc("crash", "sfx", shot="f01", source="library", file="sfx/crash.wav")

        names = named_files(make_package(only("audio_cues", crash), base="kitchen"))

        assert names[-2:] == (
            NamedFile("A001_C007.mov", "footage[1].file"),
            NamedFile("sfx/crash.wav", "audio_cues[0].file"),
        )

    def test_the_cues_of_the_examples_name_no_file(self, make_package: MakePackage) -> None:
        assert [
            each for each in named_files(make_package(base="kitchen")) if "audio" in each.where
        ] == []

    def test_each_cue_is_named_where_it_stands_and_one_without_a_file_names_none(
        self, make_package: MakePackage
    ) -> None:
        cues = only(
            "audio_cues",
            cue_doc("a", "sfx", shot="f01", source="library", file="a.wav"),
            cue_doc("b", "sfx", shot="f01", source="library"),
            cue_doc("c", "music", within={"start_s": 0, "end_s": 15}, source="user", file="c.wav"),
        )

        names = named_files(make_package(cues, base="kitchen"))

        assert [each for each in names if "audio" in each.where] == [
            NamedFile("a.wav", "audio_cues[0].file"),
            NamedFile("c.wav", "audio_cues[2].file"),
        ]

    def test_the_file_of_the_song_and_a_cue_that_plays_it_are_named_in_both_places(
        self, make_package: MakePackage
    ) -> None:
        song = {"file": "song.mp3", "length_s": 16}
        bed = cue_doc(
            "bed", "music", within={"start_s": 0, "end_s": 16}, source="user", file="song.mp3"
        )

        names = named_files(make_package({"brief.song": song, **only("audio_cues", bed)}))

        assert names == (
            NamedFile("song.mp3", "brief.song.file"),
            NamedFile("song.mp3", "audio_cues[0].file"),
        )
