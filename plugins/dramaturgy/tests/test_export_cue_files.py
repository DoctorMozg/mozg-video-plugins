"""The file of a cue from the user or the library: it goes on the stem the cue gets."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from export_docs import (
    Json,
    MakeSubject,
    entry,
    manifest_of,
    problem_lines,
    problem_paths,
    section,
)
from fixtures_export import BED_FILE, CRASH_FILE, SONG_FILE, sha_of
from fixtures_export import bare as bare  # the fixture
from fixtures_export import beside as beside  # the fixture
from fixtures_export import pack as pack  # the fixture

# The kitchen package has a sound effect from the library and a music cue from the user.
CRASH_FROM_THE_LIBRARY: Json = {"audio_cues[0].file": CRASH_FILE}
BED_FROM_THE_USER: Json = {"audio_cues[1].file": BED_FILE}
BOTH: Json = {**CRASH_FROM_THE_LIBRARY, **BED_FROM_THE_USER}
SONG: Json = {"brief.song": {"file": SONG_FILE, "length_s": 14.5}}


def exported(
    make_subject: MakeSubject,
    folders: Folders | None,
    edits: Json | None = None,
    base: str = "kitchen",
) -> Export:
    return manifest_of(make_subject, edits, base=base, folders=folders)


def stem(export: Export, stem_id: str) -> Json:
    return entry(export, "stems", "stem_id", stem_id)


class TestACueWithAFile:
    def test_a_sound_from_the_library_has_its_file_and_its_hash_on_its_stem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, CRASH_FROM_THE_LIBRARY)
        assert export.problems == ()
        assert stem(export, "cue_crash") == {
            "stem_id": "cue_crash",
            "kind": "sfx",
            "status": "ok",
            "file": CRASH_FILE,
            "sha256": sha_of(CRASH_FILE),
            "shot_id": "f01",
            "duck_priority": 2,
            "note": "From the library: cabinets hitting the floor, close and dry",
        }

    def test_a_music_cue_from_the_user_has_its_file_and_keeps_its_place_and_ducking(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        assert stem(exported(make_subject, beside, BED_FROM_THE_USER), "cue_bed") == {
            "stem_id": "cue_bed",
            "kind": "music",
            "status": "ok",
            "file": BED_FILE,
            "sha256": sha_of(BED_FILE),
            "duration_s": 15,
            "duck_priority": 1,
            "note": "From the user: light percussive bed that opens up on the result",
        }

    def test_every_cue_with_a_file_has_its_own_hash(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, BOTH)
        assert [each.get("sha256") for each in section(export, "stems")[1:]] == [
            sha_of(CRASH_FILE),
            sha_of(BED_FILE),
        ]

    def test_two_cues_may_play_one_file_each_on_a_stem_of_its_own(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        edits = {"audio_cues[0].file": BED_FILE, **BED_FROM_THE_USER}
        export = exported(make_subject, beside, edits)
        assert export.problems == ()
        assert [each["sha256"] for each in section(export, "stems")[1:]] == [sha_of(BED_FILE)] * 2

    @pytest.mark.parametrize(
        "edits",
        [{}, {"audio_cues[0].file": None}],
        ids=["no file named", "a file that is null"],
    )
    def test_a_cue_without_a_file_stays_a_planned_stem_as_before(
        self, make_subject: MakeSubject, beside: Folders, edits: Json
    ) -> None:
        export = exported(make_subject, beside, edits)
        assert [(each["status"], "file" in each) for each in section(export, "stems")[1:]] == [
            ("planned", False),
            ("planned", False),
        ]

    def test_the_stems_come_in_the_order_of_the_cues(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, BOTH)
        assert [each["stem_id"] for each in section(export, "stems")] == [
            "narration_f03",
            "cue_crash",
            "cue_bed",
        ]


class TestWhereTheCueFileIsWritten:
    def test_the_path_is_relative_to_the_manifest_while_the_file_lies_below_it(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        assert stem(exported(make_subject, beside, BOTH), "cue_crash")["file"] == CRASH_FILE

    def test_the_path_is_the_whole_one_when_the_manifest_lies_elsewhere(
        self, make_subject: MakeSubject, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        manifests = tmp_path_factory.mktemp("manifests")
        export = exported(make_subject, Folders(pack, manifests), BOTH)
        assert stem(export, "cue_crash")["file"] == str(pack / CRASH_FILE)

    def test_an_absolute_path_is_found_wherever_it_lies(
        self, make_subject: MakeSubject, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other")
        edits = {"audio_cues[0].file": str(pack / CRASH_FILE)}
        found = stem(exported(make_subject, Folders(other, other), edits), "cue_crash")
        assert (found["file"], found["sha256"]) == (str(pack / CRASH_FILE), sha_of(CRASH_FILE))

    @pytest.mark.parametrize("folders", [None, Folders()], ids=["no folders", "empty folders"])
    def test_a_run_that_knows_no_package_folder_looks_at_no_file(
        self, make_subject: MakeSubject, folders: Folders | None
    ) -> None:
        export = exported(make_subject, folders, BOTH)
        assert export.problems == ()
        assert [(each["status"], each["file"]) for each in section(export, "stems")[1:]] == [
            ("planned", CRASH_FILE),
            ("planned", BED_FILE),
        ]


class TestACueFileThatCannotBeUsed:
    def test_a_file_that_is_not_there_is_a_problem_at_the_cue_that_names_it(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        export = exported(make_subject, bare, CRASH_FROM_THE_LIBRARY)
        assert problem_lines(export) == [
            f"audio_cues[0].file: {CRASH_FILE} was not found at '{bare.package}/{CRASH_FILE}'"
        ]

    def test_every_file_that_is_not_there_is_told_in_the_order_of_the_cues(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        assert problem_paths(exported(make_subject, bare, BOTH)) == [
            "audio_cues[0].file",
            "audio_cues[1].file",
        ]

    def test_a_cue_with_its_file_in_place_is_not_held_up_by_another_whose_file_is_not(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        edits = {**CRASH_FROM_THE_LIBRARY, "audio_cues[1].file": "music/gone.wav"}
        export = exported(make_subject, beside, edits)
        assert problem_paths(export) == ["audio_cues[1].file"]
        assert stem(export, "cue_crash")["status"] == "ok"

    def test_a_folder_is_no_file(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"audio_cues[0].file": "sfx"})
        assert problem_lines(export) == [
            f"audio_cues[0].file: sfx is not a regular file at '{pack}/sfx'"
        ]

    @pytest.mark.parametrize("source", ["generate", None])
    def test_a_cue_that_no_one_supplies_cannot_name_a_file(
        self, make_subject: MakeSubject, beside: Folders, source: str | None
    ) -> None:
        edits = {**BED_FROM_THE_USER, "audio_cues[1].source": source}
        export = exported(make_subject, beside, edits)
        shown = "not given" if source is None else source
        assert problem_lines(export) == [
            f"audio_cues[1].file: the cue names a file, but its source is {shown}, and only a "
            "cue from the user or the library has one"
        ]

    def test_that_holds_for_a_cue_whose_sound_the_video_would_have_carried(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        edits = {
            "audio_cues[0].kind": "sfx",
            "audio_cues[0].source": "generate",
            "audio_cues[0].shot_id": "s02",
            "audio_cues[0].range_s": None,
            "audio_cues[0].file": CRASH_FILE,
        }
        export = exported(make_subject, beside, edits, base="harbour")
        assert problem_paths(export) == ["audio_cues[0].file"]
        assert export.left_out == ()


class TestACueFileAndTheSong:
    def test_a_music_cue_from_the_user_with_a_file_of_its_own_is_not_the_place_of_the_song(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {**SONG, **BED_FROM_THE_USER})
        assert export.problems == ()
        assert [(each["stem_id"], each.get("file")) for each in section(export, "stems")[1:]] == [
            ("song", SONG_FILE),
            ("cue_crash", None),
            ("cue_bed", BED_FILE),
        ]

    @pytest.mark.parametrize(
        "spelling",
        [SONG_FILE, f"./{SONG_FILE}", "audio/../audio/song.wav"],
        ids=["as the song has it", "with a dot", "by a roundabout way"],
    )
    def test_a_music_cue_from_the_user_that_names_the_song_file_places_the_song(
        self, make_subject: MakeSubject, beside: Folders, spelling: str
    ) -> None:
        export = exported(make_subject, beside, {**SONG, "audio_cues[1].file": spelling})
        assert export.problems == ()
        assert [each["stem_id"] for each in section(export, "stems")] == [
            "narration_f03",
            "cue_crash",
            "cue_bed",
        ]
        assert stem(export, "cue_bed")["file"] == SONG_FILE

    def test_a_second_cue_with_a_file_of_its_own_is_no_second_place_of_the_song(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        second = {
            "audio_cues": lambda old: [*old, {**old[1], "id": "cue_extra", "file": BED_FILE}],
        }
        export = exported(make_subject, beside, {**SONG, **second})
        assert export.problems == ()
        assert stem(export, "cue_extra")["sha256"] == sha_of(BED_FILE)
        assert stem(export, "cue_bed")["sha256"] == sha_of(SONG_FILE)

    @pytest.mark.parametrize(
        "edits",
        [
            {"audio_cues[1].source": "library"},
            {"audio_cues[1].kind": "ambience"},
        ],
        ids=["from the library", "no music"],
    )
    def test_a_cue_that_names_the_song_file_but_is_not_music_from_the_user_has_a_stem_of_its_own(
        self, make_subject: MakeSubject, beside: Folders, edits: Json
    ) -> None:
        export = exported(make_subject, beside, {**SONG, **edits, "audio_cues[1].file": SONG_FILE})
        assert export.problems == ()
        assert [each["stem_id"] for each in section(export, "stems")] == [
            "narration_f03",
            "song",
            "cue_crash",
            "cue_bed",
        ]
