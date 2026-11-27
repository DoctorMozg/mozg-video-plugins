"""The manifest as a whole: its blocks, its contract and its refusals."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import edited
from dramakit.contract_schema import bundled_contract
from dramakit.errors import DramaError
from dramakit.export_manifest import build_manifest
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from dramakit.series_write import bible_text
from export_docs import (
    IN_A_SERIES,
    NOW,
    SERIES_BIBLE,
    Json,
    MakeSubject,
    as_footage,
    block,
    left_out_paths,
    manifest_of,
    problem_lines,
    problem_paths,
    section,
)
from fixtures_export import SONG_FILE, VOCAL_FILE, sha_of
from fixtures_export import bare as bare  # the fixture
from fixtures_export import beside as beside  # the fixture
from fixtures_export import pack as pack  # the fixture
from series_docs import example_bible

SuiteExample = Callable[[str, str], dict[str, object]]

BASES = ["harbour", "kitchen"]
NO_NARRATION_OR_SOUND: Json = {"narration": [], "audio_cues": [], "overlays": []}


def fits_the_contract(export: Export) -> bool:
    return bundled_contract("assembly-manifest").validate(export.document) == []


class TestDocument:
    @pytest.mark.parametrize("base", BASES)
    def test_the_package_of_a_contract_example_makes_a_manifest_without_problem(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        export = manifest_of(make_subject, base=base)
        assert export.ok
        assert export.left_out == ()

    @pytest.mark.parametrize("base", BASES)
    def test_it_fits_the_contract_of_the_plugin_that_conforms_it(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert fits_the_contract(manifest_of(make_subject, base=base))

    def test_it_carries_the_version_of_the_contract_and_is_named_after_the_package(
        self, make_subject: MakeSubject, suite_example: SuiteExample
    ) -> None:
        document = manifest_of(make_subject).document
        example = suite_example("assembly-manifest", "generated-skeleton")
        assert document["contract_version"] == example["contract_version"]
        assert document["manifest_id"] == "harbour-morning-skeleton"

    def test_a_skeleton_with_key_shots_and_a_take_made_against_the_song_fits_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].key": "opening", "shots[3].key": "ending", "shots[1].song_sync": True}
        export = manifest_of(make_subject, edits)

        assert (problem_lines(export), fits_the_contract(export)) == ([], True)

    def test_it_keeps_the_time_it_is_given(self, make_subject: MakeSubject) -> None:
        assert manifest_of(make_subject).document["created_at"] == NOW

    @pytest.mark.parametrize("moment", ["", "  ", "\n"])
    def test_a_manifest_made_at_no_time_is_refused(
        self, make_subject: MakeSubject, moment: str
    ) -> None:
        with pytest.raises(ValueError, match="the time the manifest is made"):
            build_manifest(make_subject(), moment, True)

    def test_it_counts_what_it_made(self, make_subject: MakeSubject) -> None:
        assert manifest_of(make_subject).counts == {"shots": 4, "stems": 2, "cues": 1}
        assert manifest_of(make_subject, base="kitchen").counts == {
            "shots": 4,
            "stems": 3,
            "cues": 2,
        }

    def test_it_is_the_same_every_time(self, make_subject: MakeSubject) -> None:
        assert manifest_of(make_subject).document == manifest_of(make_subject).document

    def test_a_manifest_is_a_skeleton_every_shot_stem_and_planned(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject)
        statuses = {each["status"] for name in ("shots", "stems") for each in section(export, name)}
        assert statuses == {"planned"}


class TestSources:
    def test_it_names_the_package_and_the_plan_that_goes_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        sources = block(manifest_of(make_subject), "sources")
        assert sources == {"package_id": "harbour-morning", "plan_id": "harbour-morning-plan"}

    def test_it_names_no_plan_when_there_is_none(self, make_subject: MakeSubject) -> None:
        sources = block(manifest_of(make_subject, has_plan=False), "sources")
        assert sources == {"package_id": "harbour-morning"}

    def test_a_footage_package_names_a_plan_for_the_voice_it_asks_for(
        self, make_subject: MakeSubject
    ) -> None:
        assert block(manifest_of(make_subject, base="kitchen"), "sources") == {
            "package_id": "kitchen-recap",
            "plan_id": "kitchen-recap-plan",
        }


IN_THE_FILM: Json = {"brief.film_folder": ".."}


class TestFilmFolder:
    FILM = Path("/work/MyFilm")

    def film_folder_of(self, export: Export) -> object:
        return export.document.get("film_folder")

    def test_a_package_without_a_film_folder_writes_none(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, {"brief.film_folder": None})
        assert "film_folder" not in export.document
        assert fits_the_contract(export)

    @pytest.mark.parametrize(
        ("output", "written"),
        [
            pytest.param(FILM / "drama/export/r1", "../../..", id="in the export folder"),
            pytest.param(FILM / "drama", "..", id="beside the package"),
            pytest.param(Path("/elsewhere/out"), "../../work/MyFilm", id="in another folder"),
        ],
    )
    def test_the_folder_is_restated_for_the_place_the_manifest_is_written_to(
        self, make_subject: MakeSubject, output: Path, written: str
    ) -> None:
        folders = Folders(self.FILM / "drama", output)
        export = manifest_of(make_subject, IN_THE_FILM, folders=folders)
        assert self.film_folder_of(export) == written
        assert fits_the_contract(export)

    @pytest.mark.parametrize("folders", [None, Folders()], ids=["no folders", "empty folders"])
    def test_without_folders_it_stays_as_the_package_says(
        self, make_subject: MakeSubject, folders: Folders | None
    ) -> None:
        export = manifest_of(make_subject, IN_THE_FILM, folders=folders)
        assert self.film_folder_of(export) == ".."

    def test_an_absolute_folder_stays_absolute(self, make_subject: MakeSubject) -> None:
        folders = Folders(self.FILM / "drama", self.FILM / "drama/export/r1")
        export = manifest_of(make_subject, {"brief.film_folder": "/films/Other"}, folders=folders)
        assert self.film_folder_of(export) == "/films/Other"

    def test_it_stands_between_the_sources_and_the_project_as_the_schema_lists_them(
        self, make_subject: MakeSubject
    ) -> None:
        keys = list(manifest_of(make_subject, IN_THE_FILM).document)
        assert keys.index("sources") + 1 == keys.index("film_folder") == keys.index("project") - 1

    def test_an_empty_folder_is_a_problem_at_the_brief_and_not_a_crash(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.film_folder": " "})
        assert problem_lines(export) == ["brief.film_folder: the folder of the film is empty"]
        assert "film_folder" not in export.document


VOCAL_STEM: Json = {"file": VOCAL_FILE, "sha256": sha_of(VOCAL_FILE)}
STALE_HASH = "0" * 64


def with_song(**members: object) -> Json:
    return {"brief.song": {"file": SONG_FILE, "length_s": 16, **members}}


class TestVocalStem:
    def test_the_voice_of_the_song_is_copied_into_the_project(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = manifest_of(make_subject, with_song(vocal_stem=VOCAL_STEM), folders=beside)

        assert block(export, "project")["vocal_stem"] == VOCAL_STEM
        assert export.ok
        assert fits_the_contract(export)

    def test_its_file_is_restated_for_the_place_the_manifest_is_written_to(
        self, make_subject: MakeSubject, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        folders = Folders(pack, tmp_path_factory.mktemp("manifests"))
        export = manifest_of(make_subject, with_song(vocal_stem=VOCAL_STEM), folders=folders)

        assert block(export, "project")["vocal_stem"] == {
            "file": (pack / VOCAL_FILE).as_posix(),
            "sha256": sha_of(VOCAL_FILE),
        }

    @pytest.mark.parametrize(
        "edits",
        [pytest.param({}, id="no song"), pytest.param(with_song(), id="a song without its voice")],
    )
    def test_a_package_without_a_vocal_stem_writes_none(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        export = manifest_of(make_subject, edits)

        assert "vocal_stem" not in block(export, "project")
        assert fits_the_contract(export)

    def test_a_stem_with_no_file_is_a_problem_at_the_brief_and_not_a_crash(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, with_song(vocal_stem={**VOCAL_STEM, "file": " "}))

        assert problem_lines(export) == ["brief.song.vocal_stem.file: the vocal stem names no file"]
        assert "vocal_stem" not in block(export, "project")


class TestAVocalStemNotHeldToItsFile:
    def test_bytes_that_changed_are_refused_with_the_file_and_both_hashes(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        stale = with_song(vocal_stem={**VOCAL_STEM, "sha256": STALE_HASH})

        with pytest.raises(DramaError) as refused:
            manifest_of(make_subject, stale, folders=beside)

        assert str(refused.value) == (
            f"the vocal stem {(pack / VOCAL_FILE).resolve()} has changed since "
            f"brief.song.vocal_stem.sha256 recorded it: its bytes hash to {sha_of(VOCAL_FILE)}, "
            f"and the brief records {STALE_HASH}; record the file again, or bring back the one "
            "recorded"
        )

    def test_a_stem_that_is_not_there_is_refused_with_where_it_was_sought(
        self, make_subject: MakeSubject, bare: Folders
    ) -> None:
        assert bare.package is not None
        sought = (bare.package / VOCAL_FILE).resolve()

        with pytest.raises(DramaError) as refused:
            manifest_of(make_subject, with_song(vocal_stem=VOCAL_STEM), folders=bare)

        assert str(refused.value) == (
            f"the vocal stem brief.song.vocal_stem.file {VOCAL_FILE!r} was not found at "
            f"'{sought}': put the file back, or record the stem again"
        )

    def test_without_a_package_folder_the_hash_is_not_passed_on(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(
            make_subject, with_song(vocal_stem={**VOCAL_STEM, "sha256": STALE_HASH})
        )

        assert "vocal_stem" not in block(export, "project")
        assert left_out_paths(export) == ["brief.song.vocal_stem"]
        assert export.ok


LOOK = {"file": "../library/look/series.cube", "sha256": "1" * 64, "kind": "lut"}
INTRO = {"file": "../library/look/intro.mov", "sha256": "2" * 64, "length_s": 1.5}


def write_bible(folder: Path, edits: Json | None = None) -> None:
    """The fiction example with a look and an intro, at `SERIES_BIBLE` of the package folder."""
    library = {"library.look": LOOK, "library.intro": INTRO}
    path = folder / SERIES_BIBLE
    path.parent.mkdir()
    bible = edited(example_bible("fiction"), {**library, **(edits or {})})
    path.write_text(bible_text(bible), encoding="utf-8")


class TestSeries:
    def test_an_episode_carries_its_series_library_and_loudness_from_the_bible(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        write_bible(pack)

        export = manifest_of(make_subject, IN_A_SERIES, folders=beside)

        project = block(export, "project")
        assert project["series"] == {
            "series_id": "last-ferry",
            "episode": 2,
            "look": {**LOOK, "file": "library/look/series.cube"},
            "intro": {**INTRO, "file": "library/look/intro.mov"},
        }
        assert project["loudness_target"] == {"integrated_lufs": -14, "true_peak_dbtp": -1}
        assert (export.ok, fits_the_contract(export)) == (True, True)

    def test_a_delta_subject_the_bible_lacks_is_noted_and_blocks_nothing(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        write_bible(pack)
        delta = {"series_delta": {"exits": [{"subject": "guest", "status": "exited", "at": "b2"}]}}

        export = manifest_of(make_subject, {**IN_A_SERIES, **delta}, folders=beside)

        noted = [note for note in export.notes if note.path.startswith("series_delta")]
        assert [note.path for note in noted] == ["series_delta.exits[0].subject"]
        assert "'guest' is no character, place or prop of the bible" in noted[0].text
        assert export.ok

    def test_a_fact_of_a_subject_the_bible_lacks_is_noted_and_blocks_nothing(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        write_bible(pack)
        fact = {"id": "f9", "beat_id": "b2", "subject": "S", "subject_id": "surgery", "kind": "at"}
        edits = {
            "script.facts": lambda old: [*old, {**fact, "value": "the surgery is scorched"}],
            "series_delta": {"facts_established": [{"fact": "f9", "at": "b2"}]},
        }

        export = manifest_of(make_subject, {**IN_A_SERIES, **edits}, folders=beside)

        noted = [note for note in export.notes if note.path.startswith("series_delta")]
        assert [note.path for note in noted] == ["series_delta.facts_established[0].fact"]
        assert "'surgery'" in noted[0].text
        assert export.ok

    def test_a_package_of_no_series_writes_neither_block(self, make_subject: MakeSubject) -> None:
        project = block(manifest_of(make_subject), "project")

        assert {"series", "loudness_target"}.isdisjoint(project)

    def test_without_a_package_folder_only_the_brief_is_copied_and_the_rest_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, IN_A_SERIES)

        assert block(export, "project")["series"] == {"series_id": "last-ferry", "episode": 2}
        assert "loudness_target" not in block(export, "project")
        assert left_out_paths(export) == ["brief.series.bible"]
        assert fits_the_contract(export)

    def test_a_bible_of_another_series_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        write_bible(pack, {"series_id": "first-ferry"})

        export = manifest_of(make_subject, IN_A_SERIES, folders=beside)

        assert problem_lines(export) == [
            "brief.series.series_id: the brief names the series last-ferry, the bible "
            f"{SERIES_BIBLE} is first-ferry"
        ]

    def test_a_missing_bible_is_a_problem_at_the_brief_and_not_a_crash(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = manifest_of(make_subject, IN_A_SERIES, folders=beside)

        assert problem_paths(export) == ["brief.series.bible"]
        assert "series" in block(export, "project")


class TestOptionalSections:
    def test_a_package_without_sound_or_texts_has_neither_stems_nor_cues(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, NO_NARRATION_OR_SOUND)
        assert {"stems", "cues"} & set(export.document) == set()
        assert export.counts == {"shots": 4, "stems": 0, "cues": 0}
        assert fits_the_contract(export)

    def test_a_package_with_only_texts_has_cues_and_no_stems(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"narration": [], "audio_cues": []})
        assert "stems" not in export.document
        assert [each["cue_id"] for each in section(export, "cues")] == ["line_s01"]

    def test_the_stems_come_before_the_cues_in_the_document(
        self, make_subject: MakeSubject
    ) -> None:
        keys = list(manifest_of(make_subject).document)
        assert keys.index("shots") < keys.index("stems") < keys.index("cues")


class TestRefusals:
    def test_a_package_without_shots_cannot_make_a_manifest(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"shots": [], **NO_NARRATION_OR_SOUND})
        assert "shots: the package has no shot to put in a manifest" in problem_lines(export)
        assert not export.ok

    def test_independent_faults_are_all_listed_not_only_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(
            make_subject,
            {
                "shots[0].continuity_from": "s99",
                "narration[0].shot_id": "s98",
                "overlays[0].shot_id": "s97",
                "brief.resolution": "4K",
            },
        )
        assert problem_paths(export) == [
            "brief.resolution",
            "shots[0].continuity_from",
            "narration[0].shot_id",
            "overlays[0].shot_id",
        ]

    def test_a_manifest_with_problems_is_not_held_to_the_contract_a_second_time(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].continuity_from": "s99"})
        export = build_manifest(subject, "yesterday", True)
        assert problem_lines(export) == ["shots[0].continuity_from: names s99, which is no shot"]

    def test_a_break_of_the_contract_outside_the_entries_is_told_of_the_whole_package(
        self, make_subject: MakeSubject
    ) -> None:
        export = build_manifest(make_subject(), "yesterday", True)
        (line,) = problem_lines(export)
        assert line.startswith("$: the assembly-manifest export breaks its contract at ")
        assert "created_at" in line

    def test_a_break_of_the_contract_inside_an_entry_is_told_at_the_part_that_made_it(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"narration[0].est_duration_s": 0})
        (line,) = problem_lines(export)
        assert line.startswith("narration[0]: the assembly-manifest export breaks its contract at ")
        assert "stems[0].duration_s" in line


class TestFootageManifest:
    def test_a_footage_package_is_cut_from_its_clips_and_fits_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, base="kitchen")
        assert export.ok
        assert left_out_paths(export) == []
        assert fits_the_contract(export)

    def test_a_mixed_package_fits_the_contract(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, {"brief.mode": "mixed", **as_footage(1, 3)})
        assert export.ok
        assert fits_the_contract(export)
