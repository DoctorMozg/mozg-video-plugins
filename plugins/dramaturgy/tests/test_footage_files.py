"""The look at the files of a package, and the facts the checks are given."""

from __future__ import annotations

import hashlib
import inspect
import os
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from dramakit.footage_files import (
    FileFacts,
    SongMeasured,
    SongUnmeasured,
    SongUnusable,
    Unhashable,
    digest_of,
    gather_file_facts,
)
from dramakit.media_probe import ProbeUnavailable, UnreadableMedia, ffprobe_duration
from dramakit.package import Package
from dramakit.subject import Subject
from footage_docs import put_clips
from stage_docs import cut, read_at

MakePackage = Callable[..., Package]
MakeSubject = Callable[..., Subject]
MakeDocument = Callable[..., dict[str, object]]

FIRST, SECOND = "A001_C003.mov", "A001_C007.mov"
TRANSCRIPT, PHOTO, SUPPLIED = "A001_C003.srt", "after-photo.jpg", "source_script.txt"
CRASH, SONG = "crash.wav", "song.wav"
OTHER = "0" * 64
# What `put_clips` writes into every file, so every file has this hash.
CLIP_HASH = hashlib.sha256(b"clip").hexdigest()


def problems_of(
    make_package: MakePackage, folder: Path, edits: Mapping[str, object] | None = None
) -> dict[str, str]:
    """What the look finds in the clips of the kitchen example, read from `folder`."""
    return dict(gather_file_facts(make_package(edits, base="kitchen"), folder).problems)


def supplied_of(
    make_package: MakePackage, folder: Path, edits: Mapping[str, object] | None = None
) -> dict[str, str]:
    """What the look finds in the files of the assets of the kitchen example."""
    return dict(gather_file_facts(make_package(edits, base="kitchen"), folder).supplied)


def cue_files_of(
    make_package: MakePackage, folder: Path, *names: str, edits: Mapping[str, object] | None = None
) -> dict[str, str]:
    """What the look finds in the files of the cues of the kitchen example, with the sound
    effect cue naming the first of these files and the music cue the second, if given.
    """
    named = dict(zip(("audio_cues[0].file", "audio_cues[1].file"), names, strict=False))
    package = make_package({**named, **(edits or {})}, base="kitchen")
    return dict(gather_file_facts(package, folder).cues)


class Measuring:
    """A probe that answers with a length, or fails as given, and notes which paths it was asked."""

    def __init__(self, answer: float | Exception = 150.4) -> None:
        self.answer = answer
        self.asked: list[Path] = []

    def __call__(self, path: Path) -> float:
        self.asked.append(path)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def with_song(name: str = SONG, length: float = 150) -> dict[str, object]:
    """The edit that has the brief record a song."""
    return {"brief.song": {"file": name, "length_s": length}}


def listing(*names: str) -> dict[str, object]:
    """The edit that has the provenance list a hash for each of these names beside the script."""
    return {"tail.provenance.input_hashes": lambda old: {**old, **dict.fromkeys(names, OTHER)}}


def facts_listing(
    make_package: MakePackage,
    folder: Path,
    *names: str,
    edits: Mapping[str, object] | None = None,
) -> FileFacts:
    """The facts of the kitchen example whose provenance lists these names, read from `folder`."""
    return gather_file_facts(
        make_package({**listing(*names), **(edits or {})}, base="kitchen"), folder
    )


@pytest.fixture
def media(tmp_path: Path) -> Path:
    """A folder holding both clip files of the kitchen example."""
    folder = tmp_path / "media"
    folder.mkdir()
    return put_clips(folder, FIRST, SECOND)


@pytest.fixture
def sealed_folder(tmp_path: Path) -> Iterator[Path]:
    """A folder nobody may enter, which holds a file; the mode is given back for the clean-up."""
    folder = tmp_path / "sealed"
    folder.mkdir()
    put_clips(folder, FIRST)
    folder.chmod(0)
    yield folder
    folder.chmod(0o700)


class TestFileFacts:
    def test_the_facts_hold_the_problems_by_file_name(self) -> None:
        assert dict(FileFacts({FIRST: "was not found at '/x'"}).problems) == {
            FIRST: "was not found at '/x'"
        }

    def test_no_problems_is_a_fact_too(self) -> None:
        assert dict(FileFacts({}).problems) == {}

    def test_the_facts_cannot_be_changed(self) -> None:
        facts = FileFacts({FIRST: "was not found at '/x'"})

        with pytest.raises(TypeError):
            facts.problems[SECOND] = "was not found at '/y'"  # type: ignore[index]

    def test_the_facts_are_a_copy_of_what_they_were_given(self) -> None:
        given = {FIRST: "was not found at '/x'"}
        facts = FileFacts(given)

        given[SECOND] = "was not found at '/y'"

        assert list(facts.problems) == [FIRST]

    @pytest.mark.parametrize(
        ("file", "problem", "message"),
        [("", "was not found", "name of a file"), (FIRST, " ", "problem of the file")],
    )
    def test_a_blank_name_or_problem_is_refused(
        self, file: str, problem: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            FileFacts({file: problem})

    def test_no_asset_file_problem_is_the_usual_fact(self) -> None:
        assert dict(FileFacts({FIRST: "was not found at '/x'"}).supplied) == {}

    def test_the_facts_hold_the_problems_of_asset_files_by_file_name(self) -> None:
        facts = FileFacts({}, supplied={PHOTO: "was not found at '/x'"})

        assert dict(facts.supplied) == {PHOTO: "was not found at '/x'"}

    def test_the_asset_files_cannot_be_changed_and_are_a_copy_of_what_they_were_given(
        self,
    ) -> None:
        given = {PHOTO: "was not found at '/x'"}
        facts = FileFacts({}, supplied=given)

        given[SUPPLIED] = "was not found at '/y'"

        assert list(facts.supplied) == [PHOTO]
        with pytest.raises(TypeError):
            facts.supplied[SUPPLIED] = "was not found at '/y'"  # type: ignore[index]

    @pytest.mark.parametrize(
        ("file", "problem", "message"),
        [("", "was not found", "name of an asset file"), (PHOTO, " ", "problem of the asset file")],
    )
    def test_a_blank_name_or_problem_of_an_asset_file_is_refused(
        self, file: str, problem: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            FileFacts({}, supplied={file: problem})

    def test_no_hashes_is_the_usual_fact(self) -> None:
        facts = FileFacts({})

        assert (dict(facts.hashes), dict(facts.unhashed)) == ({}, {})

    def test_the_facts_hold_the_hashes_and_the_reasons_for_none_by_file_name(self) -> None:
        facts = FileFacts({}, {FIRST: CLIP_HASH}, {SECOND: "was not found at '/x'"})

        assert (dict(facts.hashes), dict(facts.unhashed)) == (
            {FIRST: CLIP_HASH},
            {SECOND: "was not found at '/x'"},
        )

    def test_the_hashes_cannot_be_changed_and_are_a_copy_of_what_they_were_given(self) -> None:
        given = {FIRST: CLIP_HASH}
        facts = FileFacts({}, given)

        given[SECOND] = CLIP_HASH

        assert list(facts.hashes) == [FIRST]
        with pytest.raises(TypeError):
            facts.hashes[SECOND] = CLIP_HASH  # type: ignore[index]

    @pytest.mark.parametrize(
        "digest",
        [
            pytest.param("", id="nothing"),
            pytest.param(CLIP_HASH[:-1], id="a digit short"),
            pytest.param(CLIP_HASH + "0", id="a digit long"),
            pytest.param(CLIP_HASH.upper(), id="capitals"),
            pytest.param("g" * 64, id="not hex"),
        ],
    )
    def test_a_hash_that_is_not_a_lower_case_sha256_is_refused(self, digest: str) -> None:
        with pytest.raises(ValueError, match="64 lower case hex digits"):
            FileFacts({}, {FIRST: digest})

    @pytest.mark.parametrize(
        ("hashes", "unhashed", "message"),
        [
            ({"": CLIP_HASH}, {}, "name of a hashed file"),
            ({}, {"": "was not found"}, "name of a file with no hash"),
            ({}, {FIRST: " "}, "reason the file"),
        ],
    )
    def test_a_blank_name_or_reason_in_the_hashes_is_refused(
        self, hashes: dict[str, str], unhashed: dict[str, str], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            FileFacts({}, hashes, unhashed)

    def test_a_file_cannot_have_a_hash_and_a_reason_for_none(self) -> None:
        with pytest.raises(ValueError, match="both a hash and a reason"):
            FileFacts({}, {FIRST: CLIP_HASH}, {FIRST: "was not found at '/x'"})


class TestFactsOfCuesAndSong:
    def test_no_cue_file_problem_and_no_song_is_the_usual_fact(self) -> None:
        facts = FileFacts({})

        assert (dict(facts.cues), facts.song) == ({}, None)

    def test_the_facts_hold_the_problems_of_cue_files_by_file_name(self) -> None:
        facts = FileFacts({}, cues={CRASH: "was not found at '/x'"})

        assert dict(facts.cues) == {CRASH: "was not found at '/x'"}

    def test_the_cue_files_cannot_be_changed_and_are_a_copy_of_what_they_were_given(self) -> None:
        given = {CRASH: "was not found at '/x'"}
        facts = FileFacts({}, cues=given)

        given["bed.wav"] = "was not found at '/y'"

        assert list(facts.cues) == [CRASH]
        with pytest.raises(TypeError):
            facts.cues["bed.wav"] = "was not found at '/y'"  # type: ignore[index]

    @pytest.mark.parametrize(
        ("file", "problem", "message"),
        [("", "was not found", "name of a cue file"), (CRASH, " ", "problem of the cue file")],
    )
    def test_a_blank_name_or_problem_of_a_cue_file_is_refused(
        self, file: str, problem: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            FileFacts({}, cues={file: problem})

    @pytest.mark.parametrize(
        "song",
        [SongUnusable("was not found at '/x'"), SongMeasured(150.4), SongUnmeasured("no ffprobe")],
    )
    def test_the_facts_hold_what_the_look_found_of_the_song(
        self, song: SongUnusable | SongMeasured | SongUnmeasured
    ) -> None:
        assert FileFacts({}, song=song).song == song

    @pytest.mark.parametrize(
        ("make", "message"),
        [
            (lambda: SongUnusable(" "), "problem of the song file"),
            (lambda: SongUnmeasured(""), "reason the song file was not measured"),
            (lambda: SongMeasured(0), "measured length of the song file"),
            (lambda: SongMeasured(-3.5), "measured length of the song file"),
            (lambda: SongMeasured(float("nan")), "measured length of the song file"),
            (lambda: SongMeasured(float("inf")), "measured length of the song file"),
        ],
    )
    def test_a_fact_of_the_song_that_says_nothing_is_refused(
        self, make: Callable[[], object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            make()

    def test_a_fact_of_the_song_cannot_be_changed(self) -> None:
        with pytest.raises(FrozenInstanceError):
            SongMeasured(150.4).length_s = 1.0  # type: ignore[misc]


class TestGather:
    def test_files_that_are_there_are_no_problem(
        self, make_package: MakePackage, media: Path
    ) -> None:
        assert problems_of(make_package, media) == {}

    def test_a_file_that_is_not_there_says_where_the_look_went(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        found = problems_of(make_package, tmp_path)

        assert found == {
            FIRST: f"was not found at '{tmp_path / FIRST}'",
            SECOND: f"was not found at '{tmp_path / SECOND}'",
        }

    def test_a_folder_in_place_of_a_file_is_not_a_regular_file(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / FIRST).unlink()
        (media / FIRST).mkdir()

        assert problems_of(make_package, media) == {
            FIRST: f"is not a regular file at '{media / FIRST}'"
        }

    def test_a_relative_name_is_read_from_the_folder_of_the_package(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / "clips").mkdir()
        (media / SECOND).rename(media / "clips" / SECOND)

        assert problems_of(make_package, media, {"footage[1].file": f"clips/{SECOND}"}) == {}

    def test_an_absolute_name_is_taken_as_it_is(
        self, make_package: MakePackage, media: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        edits = {"footage[0].file": str(media / FIRST), "footage[1].file": str(media / SECOND)}

        assert problems_of(make_package, elsewhere, edits) == {}

    def test_a_name_below_a_file_is_a_file_that_is_not_there(
        self, make_package: MakePackage, media: Path
    ) -> None:
        found = problems_of(make_package, media, {"footage[1].file": f"{FIRST}/{SECOND}"})

        assert found == {f"{FIRST}/{SECOND}": f"was not found at '{media / FIRST / SECOND}'"}

    def test_a_pipe_is_not_a_regular_file(self, make_package: MakePackage, media: Path) -> None:
        (media / SECOND).unlink()
        os.mkfifo(media / SECOND)

        assert problems_of(make_package, media) == {
            SECOND: f"is not a regular file at '{media / SECOND}'"
        }

    def test_a_link_to_a_file_is_a_file(self, make_package: MakePackage, media: Path) -> None:
        (media / SECOND).rename(media / "original.mov")
        (media / SECOND).symlink_to("original.mov")

        assert problems_of(make_package, media) == {}

    def test_a_link_to_nothing_is_a_file_that_is_not_there(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / SECOND).unlink()
        (media / SECOND).symlink_to("gone.mov")

        assert problems_of(make_package, media) == {SECOND: f"was not found at '{media / SECOND}'"}

    def test_links_that_lead_round_in_a_circle_cannot_be_read(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / SECOND).unlink()
        (media / SECOND).symlink_to(SECOND)

        assert problems_of(make_package, media)[SECOND].startswith(
            f"cannot be read at '{media / SECOND}': "
        )

    def test_a_name_with_a_nul_byte_cannot_be_a_path(
        self, make_package: MakePackage, media: Path
    ) -> None:
        found = problems_of(make_package, media, {"footage[1].file": "A001\x00.mov"})

        prefix = f"cannot be read at '{media / 'A001?.mov'}': "
        assert re.fullmatch(
            re.escape(prefix) + r"(?:stat: )?embedded null (?:byte|character in path)",
            found["A001\x00.mov"],
        )

    def test_a_name_too_long_for_the_system_is_cut_short_in_the_words(
        self, make_package: MakePackage, media: Path
    ) -> None:
        name = "c" * 300 + ".mov"

        problem = problems_of(make_package, media, {"footage[1].file": name})[name]

        assert (problem.startswith("cannot be read at '"), "c" * 300 in problem) == (True, False)

    @pytest.mark.skipif(os.geteuid() == 0, reason="the superuser may enter any folder")
    def test_a_file_in_a_folder_nobody_may_enter_cannot_be_read(
        self, make_package: MakePackage, sealed_folder: Path
    ) -> None:
        found = problems_of(make_package, sealed_folder)

        assert found[FIRST] == f"cannot be read at '{sealed_folder / FIRST}': Permission denied"

    def test_a_file_that_two_clips_name_is_one_entry(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        found = problems_of(make_package, tmp_path, {"footage[1].file": FIRST})

        assert list(found) == [FIRST]

    def test_the_package_is_not_changed_by_the_look(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        package = make_package(base="kitchen")

        gather_file_facts(package, tmp_path)

        assert package == make_package(base="kitchen")


class TestGatherAssetFiles:
    @pytest.fixture
    def photo(self, media: Path) -> Path:
        """The folder of the clips, with the file of the one supplied asset beside them."""
        (media / PHOTO).write_bytes(b"photo")
        return media

    def test_the_file_of_an_asset_that_is_there_is_no_problem(
        self, make_package: MakePackage, photo: Path
    ) -> None:
        assert supplied_of(make_package, photo) == {}

    def test_a_file_that_is_not_there_says_where_the_look_went(
        self, make_package: MakePackage, media: Path
    ) -> None:
        found = supplied_of(make_package, media)

        assert found == {PHOTO: f"was not found at '{media / PHOTO}'"}

    def test_a_folder_in_place_of_the_file_is_not_a_regular_file(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / PHOTO).mkdir()

        assert supplied_of(make_package, media) == {
            PHOTO: f"is not a regular file at '{media / PHOTO}'"
        }

    def test_a_relative_name_is_read_from_the_folder_of_the_package(
        self, make_package: MakePackage, photo: Path
    ) -> None:
        (photo / "plates").mkdir()
        (photo / PHOTO).rename(photo / "plates" / PHOTO)

        assert supplied_of(make_package, photo, {"assets[0].file": f"plates/{PHOTO}"}) == {}

    def test_an_absolute_name_is_taken_as_it_is(
        self, make_package: MakePackage, photo: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        assert supplied_of(make_package, elsewhere, {"assets[0].file": str(photo / PHOTO)}) == {}

    def test_the_files_of_the_clips_and_of_the_assets_are_told_apart(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        facts = gather_file_facts(make_package(base="kitchen"), tmp_path)

        assert (sorted(facts.problems), sorted(facts.supplied)) == ([FIRST, SECOND], [PHOTO])

    def test_a_missing_clip_does_not_make_the_asset_file_a_problem(
        self, make_package: MakePackage, photo: Path
    ) -> None:
        (photo / FIRST).unlink()
        facts = gather_file_facts(make_package(base="kitchen"), photo)

        assert (list(facts.problems), dict(facts.supplied)) == ([FIRST], {})

    def test_a_package_whose_assets_are_all_generated_names_no_file_to_look_at(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        assert dict(gather_file_facts(make_package(), tmp_path).supplied) == {}

    def test_a_file_that_two_assets_name_is_one_entry(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        twice = {"assets": lambda old: [*old, {**old[0], "id": "second-photo"}]}

        assert list(supplied_of(make_package, tmp_path, twice)) == [PHOTO]

    def test_a_name_with_a_nul_byte_is_reported_without_the_raw_byte(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        found = supplied_of(make_package, tmp_path, {"assets[0].file": "a\x00b.jpg"})

        assert [problem.startswith("cannot be read at ") for problem in found.values()] == [True]

    def test_the_package_is_not_changed_by_the_look(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        package = make_package(base="kitchen")

        gather_file_facts(package, tmp_path)

        assert package == make_package(base="kitchen")


class TestGatherCueFiles:
    @pytest.fixture
    def sounds(self, tmp_path: Path) -> Path:
        """A folder holding the files of both cues."""
        folder = tmp_path / "sounds"
        folder.mkdir()
        (folder / CRASH).write_bytes(b"crash")
        (folder / "bed.wav").write_bytes(b"bed")
        return folder

    def test_cues_that_name_no_file_leave_nothing_to_look_at(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        assert cue_files_of(make_package, tmp_path) == {}

    def test_the_files_of_cues_that_are_there_are_no_problem(
        self, make_package: MakePackage, sounds: Path
    ) -> None:
        assert cue_files_of(make_package, sounds, CRASH, "bed.wav") == {}

    def test_a_file_that_is_not_there_says_where_the_look_went(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        found = cue_files_of(make_package, tmp_path, CRASH)

        assert found == {CRASH: f"was not found at '{tmp_path / CRASH}'"}

    def test_only_the_files_that_are_missing_are_problems(
        self, make_package: MakePackage, sounds: Path
    ) -> None:
        (sounds / "bed.wav").unlink()

        assert list(cue_files_of(make_package, sounds, CRASH, "bed.wav")) == ["bed.wav"]

    def test_a_folder_in_place_of_the_file_is_not_a_regular_file(
        self, make_package: MakePackage, sounds: Path
    ) -> None:
        (sounds / CRASH).unlink()
        (sounds / CRASH).mkdir()

        assert cue_files_of(make_package, sounds, CRASH) == {
            CRASH: f"is not a regular file at '{sounds / CRASH}'"
        }

    def test_a_relative_name_is_read_from_the_folder_of_the_package(
        self, make_package: MakePackage, sounds: Path
    ) -> None:
        (sounds / "library").mkdir()
        (sounds / CRASH).rename(sounds / "library" / CRASH)

        assert cue_files_of(make_package, sounds, f"library/{CRASH}") == {}

    def test_an_absolute_name_is_taken_as_it_is(
        self, make_package: MakePackage, sounds: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()

        assert cue_files_of(make_package, elsewhere, str(sounds / CRASH)) == {}

    def test_a_file_that_two_cues_name_is_one_entry(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        assert list(cue_files_of(make_package, tmp_path, CRASH, CRASH)) == [CRASH]

    def test_the_files_of_the_cues_are_told_apart_from_those_of_the_clips(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        package = make_package({"audio_cues[0].file": CRASH}, base="kitchen")

        facts = gather_file_facts(package, tmp_path)

        assert (sorted(facts.problems), sorted(facts.supplied), sorted(facts.cues)) == (
            [FIRST, SECOND],
            [PHOTO],
            [CRASH],
        )

    def test_a_package_read_before_its_cues_are_written_names_no_cue_file(
        self, make_document: MakeDocument, tmp_path: Path
    ) -> None:
        document = cut(make_document({"audio_cues[0].file": CRASH}, base="kitchen"), "shots")

        facts = gather_file_facts(read_at(document, "shots"), tmp_path)

        assert dict(facts.cues) == {}


class TestGatherSong:
    def test_a_brief_without_a_song_has_no_song_facts(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        assert gather_file_facts(make_package(), tmp_path, Measuring()).song is None

    def test_a_song_file_that_is_there_is_measured_by_the_probe(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        (tmp_path / SONG).write_bytes(b"song")
        probe = Measuring(150.4)

        facts = gather_file_facts(make_package(with_song()), tmp_path, probe)

        assert (facts.song, probe.asked) == (SongMeasured(150.4), [tmp_path / SONG])

    def test_a_song_file_that_is_not_there_says_where_the_look_went_and_is_not_measured(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        probe = Measuring()

        facts = gather_file_facts(make_package(with_song()), tmp_path, probe)

        assert (facts.song, probe.asked) == (
            SongUnusable(f"was not found at '{tmp_path / SONG}'"),
            [],
        )

    def test_a_folder_in_place_of_the_song_is_not_a_regular_file(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        (tmp_path / SONG).mkdir()

        facts = gather_file_facts(make_package(with_song()), tmp_path, Measuring())

        assert facts.song == SongUnusable(f"is not a regular file at '{tmp_path / SONG}'")

    def test_a_relative_name_is_read_from_the_folder_of_the_package(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        (tmp_path / "audio").mkdir()
        (tmp_path / "audio" / SONG).write_bytes(b"song")
        probe = Measuring()

        gather_file_facts(make_package(with_song(f"audio/{SONG}")), tmp_path, probe)

        assert probe.asked == [tmp_path / "audio" / SONG]

    def test_a_song_the_probe_cannot_read_is_unusable_in_the_words_of_the_probe(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        (tmp_path / SONG).write_bytes(b"song")
        probe = Measuring(UnreadableMedia("cannot be read by ffprobe: Invalid data"))

        facts = gather_file_facts(make_package(with_song()), tmp_path, probe)

        assert facts.song == SongUnusable("cannot be read by ffprobe: Invalid data")

    def test_a_probe_that_cannot_run_leaves_the_song_unmeasured_and_says_why(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        (tmp_path / SONG).write_bytes(b"song")
        probe = Measuring(ProbeUnavailable("ffprobe is not on the PATH of this run"))

        facts = gather_file_facts(make_package(with_song()), tmp_path, probe)

        assert facts.song == SongUnmeasured("ffprobe is not on the PATH of this run")

    def test_the_probe_is_ffprobe_unless_one_is_given(self) -> None:
        probe = inspect.signature(gather_file_facts).parameters["probe"]

        assert probe.default is ffprobe_duration

    def test_the_song_of_a_package_read_to_the_brief_is_looked_at_with_nothing_else(
        self, make_document: MakeDocument, tmp_path: Path
    ) -> None:
        document = cut(make_document(with_song()), "brief")

        facts = gather_file_facts(read_at(document, "brief"), tmp_path, Measuring())

        assert (facts.song, dict(facts.supplied), dict(facts.cues)) == (
            SongUnusable(f"was not found at '{tmp_path / SONG}'"),
            {},
            {},
        )


class TestGatherHashes:
    def test_a_package_that_lists_only_its_script_hashes_no_file(
        self, make_package: MakePackage, media: Path
    ) -> None:
        facts = gather_file_facts(make_package(base="kitchen"), media)

        assert (dict(facts.hashes), dict(facts.unhashed)) == ({}, {})

    def test_a_clip_file_the_provenance_lists_is_hashed_by_the_name_the_package_gives_it(
        self, make_package: MakePackage, media: Path
    ) -> None:
        facts = facts_listing(make_package, media, FIRST)

        assert dict(facts.hashes) == {FIRST: CLIP_HASH}

    def test_every_kind_of_file_the_package_names_is_hashed_when_it_is_listed(
        self, make_package: MakePackage, media: Path
    ) -> None:
        put_clips(media, TRANSCRIPT, PHOTO, SUPPLIED)
        edits = {"brief.source_script": {"file": SUPPLIED, "sha256": OTHER}}
        names = (FIRST, TRANSCRIPT, PHOTO, SUPPLIED)

        facts = facts_listing(make_package, media, *names, edits=edits)

        assert dict(facts.hashes) == dict.fromkeys(names, CLIP_HASH)

    def test_a_file_that_differs_has_its_own_hash(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / SECOND).write_bytes(b"another clip")

        facts = facts_listing(make_package, media, FIRST, SECOND)

        assert dict(facts.hashes) == {
            FIRST: CLIP_HASH,
            SECOND: hashlib.sha256(b"another clip").hexdigest(),
        }

    def test_a_file_the_provenance_does_not_list_is_left_unread(
        self, make_package: MakePackage, media: Path
    ) -> None:
        facts = facts_listing(make_package, media, FIRST)

        assert list(facts.hashes) == [FIRST]
        assert dict(facts.unhashed) == {}

    @pytest.mark.parametrize("name", ["brief", "beats", "shots", "doctrine_hash"])
    def test_a_listed_name_that_is_no_file_of_the_package_is_left_out(
        self, make_package: MakePackage, media: Path, name: str
    ) -> None:
        facts = facts_listing(make_package, media, name)

        assert (dict(facts.hashes), dict(facts.unhashed)) == ({}, {})

    def test_a_file_that_two_places_name_is_hashed_once(
        self, make_package: MakePackage, media: Path
    ) -> None:
        facts = facts_listing(make_package, media, FIRST, edits={"footage[1].file": FIRST})

        assert list(facts.hashes) == [FIRST]

    def test_a_relative_name_is_read_from_the_folder_of_the_package(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / "clips").mkdir()
        (media / SECOND).rename(media / "clips" / SECOND)
        name = f"clips/{SECOND}"

        facts = facts_listing(make_package, media, name, edits={"footage[1].file": name})

        assert dict(facts.hashes) == {name: CLIP_HASH}

    def test_a_file_longer_than_one_read_is_hashed_whole(
        self, make_package: MakePackage, media: Path
    ) -> None:
        body = bytes(range(256)) * 12_000
        (media / FIRST).write_bytes(body)

        facts = facts_listing(make_package, media, FIRST)

        assert dict(facts.hashes) == {FIRST: hashlib.sha256(body).hexdigest()}

    def test_a_listed_file_that_is_not_there_has_no_hash_and_says_where_the_look_went(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        facts = facts_listing(make_package, tmp_path, FIRST)

        assert (dict(facts.hashes), dict(facts.unhashed)) == (
            {},
            {FIRST: f"was not found at '{tmp_path / FIRST}'"},
        )

    def test_a_folder_in_place_of_a_listed_file_has_no_hash(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / FIRST).unlink()
        (media / FIRST).mkdir()

        facts = facts_listing(make_package, media, FIRST)

        assert dict(facts.unhashed) == {FIRST: f"is not a regular file at '{media / FIRST}'"}

    @pytest.mark.skipif(os.geteuid() == 0, reason="the superuser may read any file")
    def test_a_listed_file_nobody_may_read_has_no_hash(
        self, make_package: MakePackage, media: Path
    ) -> None:
        (media / FIRST).chmod(0)

        facts = facts_listing(make_package, media, FIRST)

        assert dict(facts.unhashed) == {
            FIRST: f"cannot be read at '{media / FIRST}': Permission denied"
        }

    def test_the_problems_of_the_clips_are_what_they_were_without_the_listing(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        plain = gather_file_facts(make_package(base="kitchen"), tmp_path)

        facts = facts_listing(make_package, tmp_path, FIRST)

        assert dict(facts.problems) == dict(plain.problems)

    def test_a_package_read_before_its_provenance_is_written_lists_nothing_to_hash(
        self, make_document: MakeDocument, media: Path
    ) -> None:
        document = cut(make_document(listing(FIRST), base="kitchen"), "audio")

        facts = gather_file_facts(read_at(document, "audio"), media)

        assert (dict(facts.hashes), dict(facts.unhashed)) == ({}, {})


class TestDigestOf:
    """The hash the provenance holds, which the look at the files and the seal both take."""

    def test_a_file_is_hashed_whole_however_long_it_is(self, tmp_path: Path) -> None:
        body = bytes(range(256)) * 12_000
        (tmp_path / FIRST).write_bytes(body)

        assert digest_of(tmp_path / FIRST) == hashlib.sha256(body).hexdigest()

    def test_an_empty_file_has_the_hash_of_nothing(self, tmp_path: Path) -> None:
        (tmp_path / FIRST).write_bytes(b"")

        assert digest_of(tmp_path / FIRST) == hashlib.sha256(b"").hexdigest()

    def test_a_file_that_is_not_there_is_refused_with_the_place_that_was_looked_at(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(Unhashable) as refused:
            digest_of(tmp_path / FIRST)

        assert str(refused.value) == f"was not found at '{tmp_path / FIRST}'"

    def test_a_name_under_a_file_is_a_file_that_is_not_there(self, media: Path) -> None:
        with pytest.raises(Unhashable, match="was not found at"):
            digest_of(media / FIRST / SECOND)

    def test_a_folder_is_not_a_file_to_hash(self, tmp_path: Path) -> None:
        with pytest.raises(Unhashable) as refused:
            digest_of(tmp_path)

        assert str(refused.value) == f"is not a regular file at '{tmp_path}'"

    @pytest.mark.skipif(os.geteuid() == 0, reason="the superuser may read any file")
    def test_a_file_nobody_may_read_is_refused_with_the_reason(self, media: Path) -> None:
        (media / FIRST).chmod(0)

        with pytest.raises(Unhashable) as refused:
            digest_of(media / FIRST)

        assert str(refused.value) == f"cannot be read at '{media / FIRST}': Permission denied"

    def test_a_name_that_cannot_be_a_path_is_refused_and_shown_without_the_raw_byte(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(Unhashable) as refused:
            digest_of(tmp_path / "clip\x00.mov")

        assert re.search(r"embedded null (?:byte|character in path)", str(refused.value))
        assert "\x00" not in str(refused.value)

    def test_a_long_path_is_cut_in_the_reason(self, tmp_path: Path) -> None:
        with pytest.raises(Unhashable) as refused:
            digest_of(tmp_path / ("c" * 300))

        assert "c" * 300 not in str(refused.value)


class TestOnTheSubject:
    def test_a_subject_has_no_facts_unless_a_run_hands_them_in(
        self, make_subject: MakeSubject
    ) -> None:
        assert make_subject(base="kitchen").files is None

    def test_the_facts_are_handed_in_with_the_subject(self, make_subject: MakeSubject) -> None:
        facts = FileFacts({FIRST: "was not found at '/x'"})

        assert replace(make_subject(base="kitchen"), files=facts).files is facts
