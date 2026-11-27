"""Reading the brief and beat fields: idea, style family, supplied script, song and story."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from typing import Any

import pytest
from dramakit.errors import PackageError
from dramakit.package import Package, Song, SongSection, SourceScript
from dramakit.package_terms import StyleFamily

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]
PackageErrors = Callable[[object], list[str]]

SOURCE = "the harbour package"
HASH = "cd" * 32
SONG: Json = {
    "file": "song.wav",
    "length_s": 150.5,
    "sections": [{"name": "intro", "start_s": 0}, {"name": "verse 1", "start_s": 12.5}],
}


def song() -> Json:
    """A fresh song, since an edit by path writes into the object it is given."""
    return copy.deepcopy(SONG)


class TestTheIdeaAndTheOutcome:
    @pytest.mark.parametrize("member", ["idea", "outcome"])
    def test_each_is_read_as_the_user_wrote_it(
        self, make_package: MakePackage, member: str
    ) -> None:
        brief = make_package({f"brief.{member}": "A fisherman leaves. Nobody sees him go."}).brief

        assert getattr(brief, member) == "A fisherman leaves. Nobody sees him go."

    @pytest.mark.parametrize("member", ["idea", "outcome"])
    def test_a_brief_that_does_not_say_it_reads_it_as_not_set(
        self, make_package: MakePackage, member: str
    ) -> None:
        assert getattr(make_package({f"brief.{member}": None}).brief, member) is None

    @pytest.mark.parametrize("member", ["idea", "outcome"])
    def test_a_member_of_the_wrong_kind_is_refused_with_its_place(
        self, make_package: MakePackage, member: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: brief\.{member} must be text, got a"):
            make_package({f"brief.{member}": 5})


class TestTheStyleFamily:
    @pytest.mark.parametrize("family", list(StyleFamily), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, family: StyleFamily
    ) -> None:
        assert make_package({"brief.style_family": family.value}).brief.style_family is family

    @pytest.mark.parametrize("edits", [{}, {"brief.style_family": None}], ids=["absent", "null"])
    def test_a_brief_that_does_not_say_it_has_none(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert make_package(edits).brief.style_family is None

    @pytest.mark.parametrize("word", ["live action", "Live_Action", "anime", ""])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_package: MakePackage, word: str
    ) -> None:
        with pytest.raises(
            PackageError,
            match=re.escape(
                f"{SOURCE}: brief.style_family must be one of ['live_action', 'animation_2d', "
                f"'animation_3d', 'stop_motion', 'painterly', 'mixed'], got {word!r}"
            ),
        ):
            make_package({"brief.style_family": word})

    @pytest.mark.parametrize("value", [1, ["live_action"]])
    def test_a_family_that_is_no_text_is_refused_with_its_place(
        self, make_package: MakePackage, value: object
    ) -> None:
        with pytest.raises(PackageError, match=re.escape("brief.style_family must be text")):
            make_package({"brief.style_family": value})

    @pytest.mark.parametrize("version", ["0.1.0", "0.9.0"])
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({"brief.style_family": "painterly", "contract_version": version})

        assert package.brief.style_family is StyleFamily.PAINTERLY

    def test_the_schema_refuses_a_word_it_does_not_list(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document({"brief.style_family": "anime"})

        assert package_errors(document) == ["brief/style_family:enum"]


class TestTheSuppliedScript:
    def test_it_is_read_as_its_file_and_its_hash(self, make_package: MakePackage) -> None:
        edits = {"brief.source_script": {"file": "source_script.txt", "sha256": HASH}}

        assert make_package(edits).brief.source_script == SourceScript(
            file="source_script.txt", sha256=HASH
        )

    def test_a_brief_without_one_has_none(self, make_package: MakePackage) -> None:
        assert make_package().brief.source_script is None

    @pytest.mark.parametrize("member", ["file", "sha256"])
    def test_a_script_without_its_file_or_its_hash_is_refused(
        self, make_package: MakePackage, member: str
    ) -> None:
        source = {"file": "source_script.txt", "sha256": HASH}
        del source[member]

        with pytest.raises(
            PackageError, match=rf"^{SOURCE}: brief\.source_script\.{member} is missing$"
        ):
            make_package({"brief.source_script": source})

    def test_a_member_it_does_not_know_is_ignored(self, make_package: MakePackage) -> None:
        source = {"file": "source_script.txt", "sha256": HASH, "future": 1}

        assert make_package({"brief.source_script": source}).brief.source_script is not None

    def test_a_script_that_is_no_object_is_refused_with_its_place(
        self, make_package: MakePackage
    ) -> None:
        with pytest.raises(PackageError, match=r"brief\.source_script must be an object, got text"):
            make_package({"brief.source_script": "source_script.txt"})


class TestTheSong:
    def test_it_is_read_with_its_sections_in_the_order_written(
        self, make_package: MakePackage
    ) -> None:
        read = make_package({"brief.song": song()}).brief.song

        assert read == Song(
            file="song.wav",
            length_s=150.5,
            sections=(
                SongSection(name="intro", start_s=0),
                SongSection(name="verse 1", start_s=12.5),
            ),
        )

    def test_a_silent_section_says_so_and_any_other_is_not_silent(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            "brief.song": song(),
            "brief.song.sections": [
                {"name": "cold open", "start_s": 0, "silent": True},
                {"name": "intro", "start_s": 20, "silent": False},
                {"name": "verse 1", "start_s": 36},
            ],
        }

        read = make_package(edits).brief.song

        assert read is not None
        assert [each.silent for each in read.sections] == [True, False, False]

    def test_sections_that_run_backwards_are_kept_as_written_for_the_check(
        self, make_package: MakePackage
    ) -> None:
        backwards = [{"name": "b", "start_s": 40}, {"name": "a", "start_s": 5}]

        read = make_package({"brief.song": {**song(), "sections": backwards}}).brief.song

        assert read is not None
        assert [section.name for section in read.sections] == ["b", "a"]

    def test_a_song_that_waits_for_its_sections_has_none(self, make_package: MakePackage) -> None:
        read = make_package({"brief.song": {"file": "song.wav", "length_s": 90}}).brief.song

        assert read == Song(file="song.wav", length_s=90, sections=())

    def test_a_brief_without_a_song_has_none(self, make_package: MakePackage) -> None:
        assert make_package().brief.song is None

    def test_a_tempo_is_read_and_a_bar_is_four_beats_unless_the_brief_says_other(
        self, make_package: MakePackage
    ) -> None:
        read = make_package({"brief.song": {**song(), "bpm": 87.5}}).brief.song

        assert read is not None
        assert (read.bpm, read.beats_per_bar) == (87.5, 4)

    def test_a_song_with_no_tempo_has_none_and_no_bar_length(
        self, make_package: MakePackage
    ) -> None:
        read = make_package({"brief.song": song()}).brief.song

        assert read is not None
        assert (read.bpm, read.bar_s) == (None, None)

    @pytest.mark.parametrize(
        ("bpm", "beats", "bar_s"),
        [(120, 4, 2.0), (90, 3, 2.0), (60, 4, 4.0), (174, 4, 240 / 174), (100, 7, 4.2)],
    )
    def test_a_bar_lasts_its_beats_at_the_tempo(
        self, make_package: MakePackage, bpm: float, beats: int, bar_s: float
    ) -> None:
        edits = {"brief.song": {**song(), "bpm": bpm, "beats_per_bar": beats}}

        read = make_package(edits).brief.song

        assert read is not None
        assert read.bar_s == pytest.approx(bar_s)

    @pytest.mark.parametrize("bpm", [0, -120])
    def test_a_tempo_that_is_no_tempo_gives_no_bar_for_the_check_to_divide_by(
        self, make_package: MakePackage, bpm: float
    ) -> None:
        read = make_package({"brief.song": {**song(), "bpm": bpm}}).brief.song

        assert read is not None
        assert read.bar_s is None

    @pytest.mark.parametrize(
        ("path", "value", "message"),
        [
            ("brief.song.bpm", "120", r"brief\.song\.bpm must be a number, got text"),
            (
                "brief.song.beats_per_bar",
                3.5,
                r"brief\.song\.beats_per_bar must be a whole number, got a number",
            ),
        ],
    )
    def test_a_tempo_or_a_bar_of_the_wrong_kind_is_refused_with_its_place(
        self, make_package: MakePackage, path: str, value: object, message: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: {message}"):
            make_package({"brief.song": song(), path: value})

    @pytest.mark.parametrize(
        ("path", "value", "message"),
        [
            ("brief.song", "song.wav", r"brief\.song must be an object, got text"),
            ("brief.song.file", None, r"brief\.song\.file is missing"),
            ("brief.song.length_s", None, r"brief\.song\.length_s is missing"),
            ("brief.song.length_s", "150", r"brief\.song\.length_s must be a number, got text"),
            ("brief.song.sections", "intro", r"brief\.song\.sections must be a list, got text"),
            (
                "brief.song.sections[1].name",
                None,
                r"brief\.song\.sections\[1\]\.name is missing",
            ),
            (
                "brief.song.sections[1].start_s",
                "12",
                r"brief\.song\.sections\[1\]\.start_s must be a number, got text",
            ),
            (
                "brief.song.sections[0]",
                "intro",
                r"brief\.song\.sections\[0\] must be an object, got text",
            ),
        ],
    )
    def test_a_member_that_is_missing_or_of_the_wrong_kind_is_refused_with_its_place(
        self, make_package: MakePackage, path: str, value: object, message: str
    ) -> None:
        edits: dict[str, object] = {"brief.song": song(), path: value}

        with pytest.raises(PackageError, match=rf"^{SOURCE}: {message}"):
            make_package(edits)


class TestTheStoryOfABeat:
    def test_a_beat_is_read_with_its_act_place_plants_and_payoffs(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            "script.beats[0].act": 1,
            "script.beats[0].location_id": "harbour",
            "script.beats[0].plants": ["a wet rope", "a small blue boat"],
            "script.beats[1].act": 2.0,
            "script.beats[1].location_id": None,
            "script.beats[1].pays_off": ["b1"],
        }

        first, second = make_package(edits).script.beats

        assert (first.act, first.location_id, first.plants, first.pays_off) == (
            1,
            "harbour",
            ("a wet rope", "a small blue boat"),
            (),
        )
        assert (second.act, second.location_id, second.plants, second.pays_off) == (
            2,
            None,
            (),
            ("b1",),
        )

    def test_a_beat_that_says_none_of_it_reads_as_not_set(self, make_package: MakePackage) -> None:
        beat = make_package().script.beats[0]

        assert (beat.act, beat.plants, beat.pays_off) == (None, (), ())

    @pytest.mark.parametrize("value", [None, []], ids=["null", "empty"])
    def test_a_list_that_is_null_or_empty_is_no_plant_and_no_payoff(
        self, make_package: MakePackage, value: object
    ) -> None:
        beat = make_package(
            {"script.beats[0].plants": value, "script.beats[0].pays_off": value}
        ).script.beats[0]

        assert (beat.plants, beat.pays_off) == ((), ())

    @pytest.mark.parametrize(
        ("path", "value", "message"),
        [
            ("act", 1.5, r"act must be a whole number, got a number"),
            ("act", "one", r"act must be a whole number, got text"),
            ("act", True, r"act must be a whole number, got true or false"),
            ("location_id", 3, r"location_id must be text, got a number"),
            ("plants", "a rope", r"plants must be a list, got text"),
            ("plants", [4], r"plants\[0\] must be text, got a number"),
            ("pays_off", "b1", r"pays_off must be a list, got text"),
            ("pays_off", [None], r"pays_off\[0\] must be text, got null"),
        ],
    )
    def test_a_member_of_the_wrong_kind_is_refused_with_its_place(
        self, make_package: MakePackage, path: str, value: object, message: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: script\.beats\[1\]\.{message}"):
            make_package({f"script.beats[1].{path}": value})
