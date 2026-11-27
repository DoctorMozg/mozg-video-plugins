"""The song of a music video: one music stem that carries the file, wherever the song plays."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from budget_docs import shots_made
from dramakit.errors import DramaError
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from dramakit.export_report import ExportReport
from export_docs import (
    Json,
    MakeSubject,
    entry,
    left_out_paths,
    manifest_of,
    plan_of,
    problem_lines,
    problem_paths,
    request,
    section,
)
from fixtures_export import SONG_FILE, VOCAL_FILE, sha_of
from fixtures_export import bare as bare  # the fixture
from fixtures_export import beside as beside  # the fixture
from fixtures_export import pack as pack  # the fixture
from package_docs import music_video, song_of
from take_docs import windowed

SONG_SHA = sha_of(SONG_FILE)
LENGTH_S = 14.5
WITH_SONG: Json = {"brief.song": {"file": SONG_FILE, "length_s": LENGTH_S}}

# The kitchen package has one music cue from the user, `cue_bed`, after its sound effect.
SECOND_BED_FROM_THE_USER: Json = {"audio_cues": lambda old: [*old, {**old[1], "id": "cue_bed_two"}]}
PLACEMENT = {"shot_id", "offset_s", "duration_s"}
NOTE_OF_THE_BED = "From the user: light percussive bed that opens up on the result"


def stems_of(export: Export) -> list[str]:
    return [each["stem_id"] for each in section(export, "stems")]


def exported(
    make_subject: MakeSubject,
    folders: Folders | None,
    edits: Json | None = None,
    base: str = "harbour",
) -> Export:
    return manifest_of(make_subject, {**WITH_SONG, **(edits or {})}, base=base, folders=folders)


class TestTheStemOfASong:
    def test_a_song_is_one_music_stem_with_its_file_its_hash_and_its_length(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside)
        assert export.problems == ()
        assert entry(export, "stems", "stem_id", "song") == {
            "stem_id": "song",
            "kind": "music",
            "status": "ok",
            "file": SONG_FILE,
            "sha256": SONG_SHA,
            "duration_s": LENGTH_S,
        }

    def test_the_song_comes_after_the_voices_and_before_the_sounds_of_the_package(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        assert stems_of(exported(make_subject, beside)) == ["narration_s01", "song", "cue_bed"]

    def test_a_package_without_a_song_has_no_song_stem(self, make_subject: MakeSubject) -> None:
        assert stems_of(manifest_of(make_subject)) == ["narration_s01", "cue_bed"]

    def test_the_song_is_counted_among_the_stems(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        assert exported(make_subject, beside).counts["stems"] == 3

    @pytest.mark.parametrize(
        ("length", "written"),
        [(14, 14), (14.5, 14.5), (214.12345, 214.123)],
        ids=["whole seconds", "a fraction", "rounded to the millisecond"],
    )
    def test_the_length_is_written_to_the_millisecond(
        self, make_subject: MakeSubject, beside: Folders, length: float, written: float
    ) -> None:
        song = {"file": SONG_FILE, "length_s": length}
        found = entry(
            exported(make_subject, beside, {"brief.song": song}), "stems", "stem_id", "song"
        )
        assert found["duration_s"] == written

    def test_the_sections_of_the_song_are_not_the_business_of_the_stem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        song = {
            "file": SONG_FILE,
            "length_s": LENGTH_S,
            "sections": [{"name": "verse", "start_s": 0}],
        }
        with_sections = exported(make_subject, beside, {"brief.song": song})
        assert with_sections.document == exported(make_subject, beside).document


class TestWhereTheSongPlays:
    def test_a_music_cue_from_the_user_is_the_place_of_the_song_and_makes_no_second_stem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, base="kitchen")
        assert export.problems == ()
        assert stems_of(export) == ["narration_f03", "cue_crash", "cue_bed"]
        assert [each["file"] for each in section(export, "stems") if "file" in each] == [SONG_FILE]

    def test_that_stem_keeps_the_place_the_ducking_and_the_note_of_the_cue(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        found = entry(exported(make_subject, beside, base="kitchen"), "stems", "stem_id", "cue_bed")
        assert found == {
            "stem_id": "cue_bed",
            "kind": "music",
            "status": "ok",
            "file": SONG_FILE,
            "sha256": SONG_SHA,
            "duration_s": 15,
            "duck_priority": 1,
            "note": NOTE_OF_THE_BED,
        }

    @pytest.mark.parametrize(
        ("edits", "place"),
        [
            (
                {"audio_cues[1].range_s": {"start_s": 2, "end_s": 9}},
                {"offset_s": 2, "duration_s": 7},
            ),
            (
                {"audio_cues[1].range_s": None, "audio_cues[1].shot_id": "f02"},
                {"shot_id": "f02", "duration_s": 5},
            ),
            (
                {"audio_cues[1].range_s": {"start_s": 0, "end_s": 40}},
                {"duration_s": 40},
            ),
        ],
        ids=["a stretch of the timeline", "a shot", "longer than the song"],
    )
    def test_the_cue_says_where_and_for_how_long_the_song_plays(
        self, make_subject: MakeSubject, beside: Folders, edits: Json, place: Json
    ) -> None:
        export = exported(make_subject, beside, edits, base="kitchen")
        found = entry(export, "stems", "stem_id", "cue_bed")
        assert {key: value for key, value in found.items() if key in PLACEMENT} == place

    def test_a_cue_without_a_duck_priority_or_intent_leaves_the_stem_without_them(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        edits = {"audio_cues[1].duck_priority": None, "audio_cues[1].intent": None}
        found = entry(
            exported(make_subject, beside, edits, "kitchen"), "stems", "stem_id", "cue_bed"
        )
        assert (found.get("duck_priority"), found["note"]) == (None, "From the user.")

    def test_a_second_music_cue_from_the_user_is_a_problem_not_a_second_stem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, SECOND_BED_FROM_THE_USER, "kitchen")
        assert problem_lines(export) == [
            "audio_cues[2]: the song is one stem and audio_cues[1] already places it, so this "
            "second music cue from the user needs a file of its own or has to go"
        ]
        assert stems_of(export) == ["narration_f03", "cue_crash", "cue_bed"]

    def test_every_music_cue_after_the_first_is_told(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        edits = {
            "audio_cues": lambda old: [
                *old,
                {**old[1], "id": "cue_bed_two"},
                {**old[1], "id": "cue_bed_three"},
            ]
        }
        export = exported(make_subject, beside, edits, "kitchen")
        assert problem_paths(export) == ["audio_cues[2]", "audio_cues[3]"]

    def test_a_music_cue_from_the_library_does_not_place_the_song(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"audio_cues[1].source": "library"}, "kitchen")
        assert export.problems == ()
        assert stems_of(export) == ["narration_f03", "song", "cue_crash", "cue_bed"]
        assert entry(export, "stems", "stem_id", "cue_bed")["status"] == "planned"

    def test_a_music_cue_to_generate_does_not_place_the_song(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside)
        assert entry(export, "stems", "stem_id", "cue_bed")["status"] == "planned"
        assert entry(export, "stems", "stem_id", "song")["status"] == "ok"

    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    def test_a_sound_that_is_no_music_does_not_place_the_song(
        self, make_subject: MakeSubject, beside: Folders, kind: str
    ) -> None:
        edits = {"audio_cues[1].kind": kind, "audio_cues[1].source": "user"}
        export = exported(make_subject, beside, edits, "kitchen")
        assert export.problems == ()
        assert stems_of(export) == ["narration_f03", "song", "cue_crash", "cue_bed"]


class TestWhereTheSongIsWritten:
    def test_the_path_is_relative_to_the_manifest_while_the_song_lies_below_it(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        assert (
            entry(exported(make_subject, beside), "stems", "stem_id", "song")["file"] == SONG_FILE
        )

    def test_the_path_is_the_whole_one_when_the_manifest_lies_elsewhere(
        self, make_subject: MakeSubject, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        manifests = tmp_path_factory.mktemp("manifests")
        export = exported(make_subject, Folders(pack, manifests))
        assert entry(export, "stems", "stem_id", "song")["file"] == str(pack / SONG_FILE)

    def test_a_path_with_dots_is_written_without_them(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        song = {"file": "./audio/../audio/song.wav", "length_s": LENGTH_S}
        found = entry(
            exported(make_subject, beside, {"brief.song": song}), "stems", "stem_id", "song"
        )
        assert found["file"] == SONG_FILE

    def test_an_absolute_path_below_the_manifest_is_written_relative(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        song = {"file": str(pack / SONG_FILE), "length_s": LENGTH_S}
        found = entry(
            exported(make_subject, beside, {"brief.song": song}), "stems", "stem_id", "song"
        )
        assert (found["file"], found["sha256"]) == (SONG_FILE, SONG_SHA)

    def test_an_absolute_path_elsewhere_stays_absolute(
        self, make_subject: MakeSubject, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other")
        song = {"file": str(pack / SONG_FILE), "length_s": LENGTH_S}
        export = exported(make_subject, Folders(other, other), {"brief.song": song})
        assert entry(export, "stems", "stem_id", "song")["file"] == str(pack / SONG_FILE)

    @pytest.mark.parametrize("folders", [None, Folders()], ids=["no folders", "empty folders"])
    def test_a_run_that_knows_no_package_folder_looks_at_no_file(
        self, make_subject: MakeSubject, folders: Folders | None
    ) -> None:
        export = exported(make_subject, folders)
        assert export.problems == ()
        assert entry(export, "stems", "stem_id", "song") == {
            "stem_id": "song",
            "kind": "music",
            "status": "planned",
            "file": SONG_FILE,
            "duration_s": LENGTH_S,
        }


class TestASongThatCannotBeUsed:
    def test_a_song_that_is_not_there_is_a_problem_that_names_the_file_and_where_it_was_sought(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        export = exported(make_subject, bare)
        assert problem_lines(export) == [
            f"brief.song.file: {SONG_FILE} was not found at '{bare.package}/{SONG_FILE}'"
        ]

    def test_a_folder_is_no_song(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"brief.song": {"file": "audio", "length_s": 9}})
        assert problem_lines(export) == [
            f"brief.song.file: audio is not a regular file at '{pack}/audio'"
        ]

    def test_a_song_that_a_cue_places_is_refused_once_not_once_for_the_cue_too(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        export = exported(make_subject, bare, base="kitchen")
        assert problem_paths(export) == ["brief.song.file"]

    def test_a_song_that_the_package_does_not_reach_leaves_the_other_stems_alone(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        export = exported(make_subject, bare)
        assert stems_of(export) == ["narration_s01", "cue_bed"]

    def test_a_cue_with_the_id_of_the_song_stem_is_told_what_it_clashes_with(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"audio_cues[0].id": "song"})
        assert problem_lines(export) == [
            "audio_cues[0]: the id song is also the id of brief.song, and each stem takes its own"
        ]

    def test_a_line_with_the_id_of_the_song_stem_is_told_the_same_way(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"narration[0].id": "song"})
        assert problem_lines(export) == [
            "brief.song: the id song is also the id of narration[0], and each stem takes its own"
        ]

    def test_a_cue_may_take_the_id_song_when_it_places_the_song_itself(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, beside, {"audio_cues[1].id": "song"}, "kitchen")
        assert export.problems == ()
        assert stems_of(export) == ["narration_f03", "cue_crash", "song"]


VOCAL_STEM: Json = {"file": "vocal.wav", "sha256": "b" * 64}
ON_DISK_STEM: Json = {"file": VOCAL_FILE, "sha256": sha_of(VOCAL_FILE)}
TARGET = "target_audio_url"


def on_h3(*, stem: bool = False) -> Json:
    """One shot made against the song on H3 Max, whose text-to-video endpoint takes a song; no
    plate sends it elsewhere.
    """
    song = {**song_of(16), **({"vocal_stem": VOCAL_STEM} if stem else {})}
    return {
        **music_video(song),
        "brief.generator_profile": "h3-max@1",
        "brief.resolution": "768p",
        "assets": [],
        "shots": shots_made(windowed(0, 4, take_s=8, song_sync=True, audio_content="none")),
    }


def synced_plan(
    make_subject: MakeSubject, edits: Json | None = None, *, stem: bool = False
) -> Export:
    return plan_of(make_subject, {**on_h3(stem=stem), **(edits or {})})


def with_stem(stem: Json) -> Json:
    return {**on_h3(), "brief.song": {**song_of(16), "vocal_stem": stem}}


class TestTheSoundASungTakeIsMadeAgainst:
    def test_with_a_vocal_stem_the_take_is_made_against_the_stretch_of_the_stem(
        self, make_subject: MakeSubject
    ) -> None:
        plan = synced_plan(make_subject, stem=True)

        assert request(plan, "s01")["input"][TARGET] == "@slice:vocal.wav:0:8"
        assert plan.left_out == ()

    def test_without_one_the_full_mix_goes_and_the_vocal_only_line_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        plan = synced_plan(make_subject)

        assert request(plan, "s01")["input"][TARGET] == "@slice:song.wav:0:8"
        assert plan.problems == ()
        assert left_out_paths(plan) == ["shots[0].song_sync"]

    def test_the_report_says_the_vocal_only_line_is_left_out_and_the_plan_is_written(
        self, make_subject: MakeSubject
    ) -> None:
        report = ExportReport("harbour", "plan.json", synced_plan(make_subject))

        assert report.written
        assert report.text().splitlines()[1:] == [
            "left out shots[0].song_sync: the vocal-only line of shot s01, since brief.song "
            "records no vocal_stem and the take is made against the full mix",
            "note brief.style_family: not written; the medium is taken as live_action from the "
            "style line: write style_family in the brief to settle it",
        ]

    def test_the_stem_is_named_as_the_plan_names_a_file(
        self, make_subject: MakeSubject, pack: Path
    ) -> None:
        plan = plan_of(make_subject, with_stem(ON_DISK_STEM), folders=Folders(pack, pack / "out"))

        assert request(plan, "s01")["input"][TARGET] == f"@slice:../{VOCAL_FILE}:0:8"

    def test_a_shot_not_made_against_the_song_leaves_nothing_out(
        self, make_subject: MakeSubject
    ) -> None:
        plan = synced_plan(make_subject, {"shots": shots_made(windowed(0, 4, take_s=8))})

        assert TARGET not in request(plan, "s01")["input"]
        assert plan.left_out == ()


class TestAStemThatIsNotTheOneRecorded:
    def test_bytes_that_changed_never_reach_a_request(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        stale = with_stem({**ON_DISK_STEM, "sha256": "0" * 64})

        with pytest.raises(
            DramaError, match=re.escape("changed since brief.song.vocal_stem.sha256")
        ):
            plan_of(make_subject, stale, folders=beside)

    def test_a_stem_that_is_not_there_is_refused(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        with pytest.raises(DramaError, match=re.escape(f"{VOCAL_FILE!r} was not found at")):
            plan_of(make_subject, with_stem(ON_DISK_STEM), folders=bare)

    def test_without_a_package_folder_no_file_is_looked_at(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, with_stem({**ON_DISK_STEM, "sha256": "0" * 64}))

        assert request(plan, "s01")["input"][TARGET] == f"@slice:{VOCAL_FILE}:0:8"
