"""Reading a package document into the model: all of it, tolerantly, and refusing what it cannot."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import MISSING, fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import pytest
from dramakit.contract_schema import pinned_version
from dramakit.errors import DramaError, PackageError
from dramakit.findings import Resolution, Waiver, WaiverBy
from dramakit.package import (
    Asset,
    Brand,
    CallToAction,
    CanonStamp,
    EpisodeRange,
    Fact,
    FactEstablished,
    FactSuperseded,
    LegalLine,
    LoopClosed,
    LoopOpened,
    LyricsFile,
    Package,
    SecretRevealed,
    SeriesDelta,
    SeriesExit,
    SeriesLink,
    SeriesReturn,
    Shot,
    ShotFill,
    Song,
    StagedSubject,
    StateChanges,
    StateStarted,
    StorySpan,
    StoryTime,
    VersionAsk,
    VersionCut,
    VersionShot,
    VocalSpan,
    VocalStem,
)
from dramakit.package_loader import SUPPORTED_CONTRACTS, load_package, read_package
from dramakit.package_song import lyrics_path, read_lyrics
from dramakit.package_terms import (
    AudioContent,
    CarriedBy,
    DeliveryMode,
    Engine,
    ExitStatus,
    Eyes,
    Face,
    FactKind,
    FillKind,
    InsertSound,
    LoopWeight,
    Origin,
    Palette,
    Provision,
    Register,
    ShotKey,
    SizeAxis,
    TextMode,
    Turn,
    View,
)
from dramakit.rules import Mode

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]
PackageErrors = Callable[[object], list[str]]

SOURCE = "the harbour package"
BASES = ["harbour", "kitchen"]
# The minor of the bundled contract, so that a bump of the schema moves no number in this file.
BUNDLED_MINOR = int(pinned_version("production-package").split(".")[1])
# Two looks for the harbour fisherman, the second changing his hair, and the first worn in s02.
LOOKS: Json = {
    "characters[0].identity_anchors.build": "a head taller than the harbour bollards",
    "characters[0].looks": [
        {"id": "fisherman-dry", "outfit": "grey wool jumper, dark trousers"},
        {"id": "fisherman-town", "outfit": "dark wool suit", "hair": "combed back, no cap"},
    ],
    "shots[1].looks": ["fisherman-dry"],
}


def plain(value: object) -> object:
    """The model as JSON would hold it, with the members left out that are unset, empty or at
    the default that an absent member reads as (`wordless` is false when the brief omits it).
    """
    if is_dataclass(value) and not isinstance(value, type):
        members = {
            field.name: plain(getattr(value, field.name))
            for field in fields(value)
            if getattr(value, field.name) != field.default
        }
        return {name: member for name, member in members.items() if member not in (None, [], {})}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [plain(item) for item in value]
    if isinstance(value, Mapping):
        return {name: plain(item) for name, item in value.items()}
    return value


def pruned(document: object) -> object:
    """The document without its null members and its empty lists and objects."""
    if isinstance(document, dict):
        members = {name: pruned(item) for name, item in document.items()}
        return {name: item for name, item in members.items() if item not in (None, [], {})}
    if isinstance(document, list):
        return [pruned(item) for item in document]
    return document


class TestEverythingInTheDocumentIsRead:
    @pytest.mark.parametrize("base", BASES)
    def test_the_model_holds_what_the_example_says_and_nothing_else(
        self, make_document: MakeDocument, make_package: MakePackage, base: str
    ) -> None:
        assert plain(make_package(base=base)) == pruned(make_document(base=base))

    def test_a_speech_reference_is_read(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        edits = {"shots[1].speech_ref": "narration_s01", "shots[1].audio_content": "speech_lipsync"}

        assert plain(make_package(edits)) == pruned(make_document(edits))

    def test_the_enums_are_read_as_their_members(self, make_package: MakePackage) -> None:
        package = make_package()

        assert (
            package.brief.mode,
            package.brief.text_mode,
            package.shots[0].origin,
            package.script.beats[0].carried_by,
            package.narration[0].delivery_mode,
        ) == (
            Mode.GENERATED,
            TextMode.VISUAL_FIRST,
            Origin.GENERATED,
            CarriedBy.VISUAL,
            DeliveryMode.VOICE_OVER,
        )

    def test_a_waiver_in_the_tail_is_read(self, make_package: MakePackage) -> None:
        [finding] = make_package(base="plain").tail.findings

        assert (finding.rule, finding.path, finding.waiver is not None and finding.waiver.on) == (
            "SHT-011",
            "shots",
            "2026-10-24",
        )


def shot_of(package: Package, shot_id: str) -> Shot:
    found = package.shot(shot_id)
    assert found is not None
    return found


class TestLooksAndBuild:
    def test_the_looks_of_a_character_and_of_a_shot_and_the_build_are_read(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        assert plain(make_package(LOOKS)) == pruned(make_document(LOOKS))

    def test_a_look_is_found_by_its_id_with_the_character_who_wears_it(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(LOOKS)
        look, wearer = package.look("fisherman-town"), package.wearer("fisherman-town")

        assert (look and look.hair, wearer and wearer.id) == ("combed back, no cap", "fisherman")

    def test_an_id_that_is_no_look_finds_no_look_and_no_wearer(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(LOOKS)

        assert (package.look("fisherman"), package.wearer("harbour")) == (None, None)

    def test_a_shot_puts_a_character_in_the_look_it_names(self, make_package: MakePackage) -> None:
        package = make_package(LOOKS)

        assert package.look_in(shot_of(package, "s02"), "fisherman") == package.look(
            "fisherman-dry"
        )

    @pytest.mark.parametrize(
        ("shot_id", "character_id"),
        [
            pytest.param("s03", "fisherman", id="a shot that names no look"),
            pytest.param("s02", "narrator", id="a character with no look"),
            pytest.param("s02", "nobody", id="an id that is no character"),
        ],
    )
    def test_otherwise_the_anchors_hold(
        self, make_package: MakePackage, shot_id: str, character_id: str
    ) -> None:
        package = make_package(LOOKS)

        assert package.look_in(shot_of(package, shot_id), character_id) is None


class TestTheBriefFlagAndAge:
    @pytest.mark.parametrize(
        ("value", "wordless"),
        [(True, True), (False, False), (None, False)],
        ids=["true", "false", "null"],
    )
    def test_wordless_is_a_flag_that_reads_as_false_when_it_is_not_set(
        self, make_package: MakePackage, value: object, wordless: bool
    ) -> None:
        assert make_package({"brief.wordless": value}).brief.wordless is wordless

    def test_a_brief_that_omits_wordless_is_not_wordless(self, make_package: MakePackage) -> None:
        assert make_package().brief.wordless is False

    @pytest.mark.parametrize(
        ("value", "age"),
        [(0, 0), (8, 8), (12, 12), (4.0, 4), (None, None)],
        ids=["newborn", "eight", "twelve", "written with a point", "null"],
    )
    def test_the_youngest_viewer_age_is_a_whole_number_or_not_set(
        self, make_package: MakePackage, value: object, age: int | None
    ) -> None:
        assert make_package({"brief.youngest_viewer_age": value}).brief.youngest_viewer_age == age

    def test_a_brief_that_omits_the_youngest_viewer_names_none(
        self, make_package: MakePackage
    ) -> None:
        assert make_package().brief.youngest_viewer_age is None


class TestTheProfilesAndFilesOfAGeneratedPiece:
    def test_the_picture_and_music_profiles_are_read_as_the_brief_writes_them(
        self, make_package: MakePackage
    ) -> None:
        brief = make_package().brief

        assert (brief.image_profile, brief.music_profile) == (
            "nano-banana-pro@1",
            "eleven_music_v2.5@1",
        )

    def test_a_brief_that_names_neither_reads_them_as_not_set(
        self, make_package: MakePackage
    ) -> None:
        brief = make_package(base="kitchen").brief

        assert (brief.image_profile, brief.music_profile) == (None, None)

    @pytest.mark.parametrize("member", ["image_profile", "music_profile"])
    def test_a_profile_written_as_null_is_not_set(
        self, make_package: MakePackage, member: str
    ) -> None:
        assert getattr(make_package({f"brief.{member}": None}).brief, member) is None

    def test_the_file_of_a_supplied_asset_is_read_as_written(
        self, make_package: MakePackage
    ) -> None:
        [asset] = make_package(base="kitchen").assets

        assert (asset.id, asset.source.value, asset.file) == (
            "after-photo",
            "user",
            "after-photo.jpg",
        )

    def test_an_asset_to_generate_has_no_file(self, make_package: MakePackage) -> None:
        assert [asset.file for asset in make_package().assets] == [None, None]

    def test_a_file_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert make_package({"assets[0].file": None}).assets[0].file is None

    def test_a_file_of_the_wrong_kind_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"assets[0].file": 5})

        with pytest.raises(PackageError, match=re.escape("assets[0].file")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("source", ["user", "library"])
    def test_the_file_of_a_supplied_cue_is_read_as_written(
        self, make_package: MakePackage, source: str
    ) -> None:
        edits = {"audio_cues[0].source": source, "audio_cues[0].file": "audio/morning bed.wav"}

        assert make_package(edits).audio_cues[0].file == "audio/morning bed.wav"

    def test_a_cue_to_generate_has_no_file(self, make_package: MakePackage) -> None:
        assert [cue.file for cue in make_package().audio_cues] == [None]

    def test_a_cue_file_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert make_package({"audio_cues[0].file": None}).audio_cues[0].file is None

    def test_a_cue_file_of_the_wrong_kind_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"audio_cues[0].file": ["bed.wav"]})

        with pytest.raises(PackageError, match=re.escape("audio_cues[0].file")):
            read_package(document, SOURCE)


def fisherman_of(package: Package) -> StagedSubject:
    """The fisherman as shot s02 stages him."""
    staging = shot_of(package, "s02").staging
    assert staging is not None
    return staging.subjects[0]


class TestTheTurnOfAStagedSubject:
    FISHERMAN = "shots[1].staging.subjects[0]"

    @pytest.mark.parametrize("turn", list(Turn))
    def test_a_turn_is_read_as_written(self, make_package: MakePackage, turn: Turn) -> None:
        # The fisherman of s02 faces right, which no turn refuses.
        package = make_package({f"{self.FISHERMAN}.turn": turn.value})

        assert fisherman_of(package).turn is turn

    def test_a_subject_that_names_no_turn_has_none(self, make_package: MakePackage) -> None:
        assert fisherman_of(make_package()).turn is None

    @pytest.mark.parametrize(
        ("facing", "implied"),
        [
            ("camera", Turn.FRONT),
            ("left", Turn.THREE_QUARTER),
            ("right", Turn.THREE_QUARTER),
            ("away", Turn.BACK),
        ],
    )
    def test_without_a_turn_the_facing_says_how_the_face_is_turned(
        self, make_package: MakePackage, facing: str, implied: Turn
    ) -> None:
        package = make_package({f"{self.FISHERMAN}.facing": facing})

        assert fisherman_of(package).turned is implied

    def test_a_named_turn_wins_over_the_one_the_facing_implies(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({f"{self.FISHERMAN}.turn": "profile"})

        assert fisherman_of(package).turned is Turn.PROFILE

    @pytest.mark.parametrize(
        ("facing", "turn"),
        [("away", "front"), ("camera", "back")],
        ids=["front-away", "back-camera"],
    )
    def test_a_turn_that_contradicts_the_facing_is_refused_with_its_place(
        self, make_document: MakeDocument, facing: str, turn: str
    ) -> None:
        document = make_document(
            {f"{self.FISHERMAN}.facing": facing, f"{self.FISHERMAN}.turn": turn}
        )

        place = re.escape(self.FISHERMAN)
        with pytest.raises(
            PackageError, match=rf"{place}: the turn '{turn}' cannot go with the facing '{facing}'"
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize(
        ("facing", "turn"),
        [
            ("camera", "front"),
            ("camera", "three_quarter"),
            ("camera", "profile"),
            ("left", "front"),
            ("left", "profile"),
            ("left", "back"),
            ("right", "three_quarter"),
            ("away", "back"),
            ("away", "profile"),
        ],
    )
    def test_every_other_pair_is_read(
        self, make_package: MakePackage, facing: str, turn: str
    ) -> None:
        edits = {f"{self.FISHERMAN}.facing": facing, f"{self.FISHERMAN}.turn": turn}

        assert make_package(edits).contract_version

    def test_a_turn_that_is_no_word_of_the_contract_is_refused_with_the_words(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{self.FISHERMAN}.turn": "sideways"})

        with pytest.raises(PackageError, match=r"turn must be one of \['front', 'three_quarter'"):
            read_package(document, SOURCE)

    def test_a_turn_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        package = make_package({f"{self.FISHERMAN}.turn": None})

        assert fisherman_of(package).turn is None


# The harbour boat without the size the example gives it.
NO_SIZE: Json = {"props[0].size_cm": None, "props[0].size_axis": None}


class TestHeightsAndSizes:
    FISHERMAN = "characters[0].height_cm"
    BOAT = "props[0]"

    def test_a_height_is_read_as_a_number_of_centimetres(self, make_package: MakePackage) -> None:
        package = make_package({self.FISHERMAN: 178})

        assert package.characters[0].height_cm == 178.0
        assert package.characters[0].has_height

    def test_a_character_that_names_no_height_has_none(self, make_package: MakePackage) -> None:
        character = make_package().characters[1]

        assert (character.height_cm, character.has_height) == (None, False)

    def test_a_height_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert make_package({self.FISHERMAN: None}).characters[0].height_cm is None

    @pytest.mark.parametrize("height", [0, -170, 0.0])
    def test_a_height_that_is_no_length_is_kept_but_gives_nothing_to_measure_by(
        self, make_package: MakePackage, height: float
    ) -> None:
        # The schema check reports it; the model only refuses to measure against it.
        character = make_package({self.FISHERMAN: height}).characters[0]

        assert character.height_cm == height
        assert not character.has_height

    @pytest.mark.parametrize("height", ["tall", [170], True])
    def test_a_height_of_the_wrong_kind_is_refused_with_its_place(
        self, make_document: MakeDocument, height: object
    ) -> None:
        with pytest.raises(PackageError, match=r"characters\[0\]\.height_cm must be a number"):
            read_package(make_document({self.FISHERMAN: height}), SOURCE)

    @pytest.mark.parametrize("axis", list(SizeAxis))
    def test_a_size_is_read_with_its_axis(self, make_package: MakePackage, axis: SizeAxis) -> None:
        package = make_package({f"{self.BOAT}.size_cm": 60, f"{self.BOAT}.size_axis": axis.value})

        boat = package.props[0]
        assert (boat.size_cm, boat.size_axis, boat.has_size) == (60.0, axis, True)

    def test_a_prop_that_names_no_size_has_none(self, make_package: MakePackage) -> None:
        boat = make_package(NO_SIZE).props[0]

        assert (boat.size_cm, boat.size_axis, boat.has_size) == (None, None, False)

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"props[0].size_axis": None}, id="a size with no axis"),
            pytest.param({"props[0].size_cm": None}, id="an axis with no size"),
            pytest.param({"props[0].size_cm": 0, "props[0].size_axis": "length"}, id="size zero"),
            pytest.param({"props[0].size_cm": -4, "props[0].size_axis": "width"}, id="negative"),
        ],
    )
    def test_a_prop_is_sized_only_when_it_has_a_positive_size_and_an_axis(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert not make_package(edits).props[0].has_size

    def test_an_axis_that_is_no_word_of_the_contract_is_refused_with_the_words(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{self.BOAT}.size_cm": 5, f"{self.BOAT}.size_axis": "depth"})

        with pytest.raises(PackageError, match=r"size_axis must be one of \['height', 'length'"):
            read_package(document, SOURCE)

    def test_a_size_of_the_wrong_kind_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document(
            {f"{self.BOAT}.size_cm": "long", f"{self.BOAT}.size_axis": "width"}
        )

        with pytest.raises(PackageError, match=r"props\[0\]\.size_cm must be a number"):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", ["0.1.0", "0.7.0", "0.8.0"])
    def test_a_package_of_any_minor_that_names_them_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package(
            {
                "contract_version": version,
                self.FISHERMAN: 178,
                f"{self.BOAT}.size_cm": 300,
                f"{self.BOAT}.size_axis": "length",
            }
        )

        assert (package.characters[0].height_cm, package.props[0].size_cm) == (178.0, 300.0)

    def test_the_model_holds_what_the_document_says_of_them_and_nothing_else(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        edits = {
            self.FISHERMAN: 178,
            f"{self.BOAT}.size_cm": 300,
            f"{self.BOAT}.size_axis": "length",
        }

        assert plain(make_package(edits)) == pruned(make_document(edits))


class TestTheFaceOfAStagedSubject:
    FISHERMAN = "shots[1].staging.subjects[0]"

    @pytest.mark.parametrize("face", list(Face))
    def test_a_face_ruling_is_read_as_written(self, make_package: MakePackage, face: Face) -> None:
        package = make_package({f"{self.FISHERMAN}.face": face.value})

        assert fisherman_of(package).face is face

    def test_a_subject_that_names_no_face_has_none_and_its_face_is_seen(
        self, make_package: MakePackage
    ) -> None:
        assert fisherman_of(make_package()).face is None

    def test_a_face_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert fisherman_of(make_package({f"{self.FISHERMAN}.face": None})).face is None

    def test_a_face_that_is_no_word_of_the_contract_is_refused_with_the_words(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{self.FISHERMAN}.face": "blurred"})

        with pytest.raises(PackageError, match=r"face must be one of \['out_of_frame', 'hidden'\]"):
            read_package(document, SOURCE)

    def test_a_ruling_does_not_change_the_turn_of_the_face(self, make_package: MakePackage) -> None:
        package = make_package(
            {f"{self.FISHERMAN}.face": "hidden", f"{self.FISHERMAN}.turn": "profile"}
        )

        assert fisherman_of(package).turned is Turn.PROFILE

    @pytest.mark.parametrize("facing", ["left", "right", "camera", "away"])
    def test_a_ruling_goes_with_every_facing(self, make_package: MakePackage, facing: str) -> None:
        edits = {f"{self.FISHERMAN}.face": "out_of_frame", f"{self.FISHERMAN}.facing": facing}

        assert fisherman_of(make_package(edits)).face is Face.OUT_OF_FRAME


class TestTheEyesOfAStagedSubject:
    FISHERMAN = "shots[1].staging.subjects[0]"

    def test_the_example_reads_off_the_lens_toward_the_boat(
        self, make_package: MakePackage
    ) -> None:
        staging = shot_of(make_package(), "s03").staging
        assert staging is not None

        fisherman = staging.subjects[0]

        assert (fisherman.eyes, fisherman.looks_at) == (Eyes.OFF_LENS, "boat")

    def test_a_subject_that_names_no_eyes_has_none(self, make_package: MakePackage) -> None:
        fisherman = fisherman_of(make_package())

        assert (fisherman.eyes, fisherman.looks_at) == (None, None)

    @pytest.mark.parametrize(
        ("edits", "refused"),
        [
            pytest.param(
                {"eyes": "lens", "looks_at": "boat"},
                "looks into the lens and at 'boat'; it can do one of them",
                id="lens and a target",
            ),
            pytest.param(
                {"eyes": "lens", "turn": "profile"},
                "is turned profile, so its eyes cannot meet the lens",
                id="lens from a profile",
            ),
            pytest.param(
                {"eyes": "lens", "facing": "away"},
                "is turned back, so its eyes cannot meet the lens",
                id="lens from a back",
            ),
            pytest.param({"looks_at": "fisherman"}, "cannot look at itself", id="itself"),
        ],
    )
    def test_eyes_that_cannot_be_drawn_are_refused_with_their_place(
        self, make_document: MakeDocument, edits: dict[str, str], refused: str
    ) -> None:
        document = make_document({f"{self.FISHERMAN}.{key}": value for key, value in edits.items()})

        with pytest.raises(PackageError, match=re.escape(f"{self.FISHERMAN}: fisherman {refused}")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("facing", ["camera", "left"])
    def test_a_face_turned_to_the_camera_can_meet_the_lens(
        self, make_package: MakePackage, facing: str
    ) -> None:
        edits = {f"{self.FISHERMAN}.eyes": "lens", f"{self.FISHERMAN}.facing": facing}

        fisherman = fisherman_of(make_package(edits))

        assert (fisherman.eyes, fisherman.eyes_to_lens) == (Eyes.LENS, True)

    @pytest.mark.parametrize(
        "edits",
        [{"turn": "profile"}, {"facing": "away"}, {"face": "hidden"}],
        ids=["profile", "back", "hidden"],
    )
    def test_a_face_that_cannot_meet_the_lens_is_told_so(
        self, make_package: MakePackage, edits: dict[str, str]
    ) -> None:
        package = make_package({f"{self.FISHERMAN}.{key}": value for key, value in edits.items()})

        assert not fisherman_of(package).eyes_to_lens


class TestTheViewOfAnAsset:
    @pytest.mark.parametrize("view", list(View))
    def test_a_view_is_read_as_written(self, make_package: MakePackage, view: View) -> None:
        assert make_package({"assets[1].view": view.value}).assets[1].view is view

    def test_a_view_makes_the_asset_a_face_view(self, make_package: MakePackage) -> None:
        package = make_package({"assets[1].view": "front"})

        assert [asset.is_face_view for asset in package.assets] == [False, True]

    def test_an_asset_with_no_view_is_no_face_view(self, make_package: MakePackage) -> None:
        assert make_package().assets[1].view is None

    def test_a_view_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert make_package({"assets[1].view": None}).assets[1].view is None

    def test_a_view_that_is_no_word_of_the_contract_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"assets[1].view": "top"})

        with pytest.raises(PackageError, match=re.escape("assets[1].view must be one of")):
            read_package(document, SOURCE)


class TestWhatThisReaderDoesNotKnow:
    @pytest.mark.parametrize(
        "path",
        [
            "future",
            "brief.future",
            "script.future",
            "script.beats[0].future",
            "scenes[0].transition",
            "shots[0].future",
            "shots[0].camera.future",
            "characters[0].identity_anchors.future",
            "characters[1].voice.future",
            "narration[0].future",
            "audio_cues[0].range_s.future",
            "tail.future",
            "tail.provenance.future",
            "tail.findings[0].waiver.future",
        ],
    )
    def test_a_member_it_does_not_know_is_ignored_at_any_depth(
        self, make_document: MakeDocument, path: str
    ) -> None:
        document = make_document({path: "later"})

        assert plain(read_package(document, SOURCE)) == pruned(make_document())

    @pytest.mark.parametrize(
        ("path", "member"),
        [
            ("brief.audience", lambda package: package.brief.audience),
            ("script.words", lambda package: package.script.words),
            ("shots[0].camera", lambda package: package.shots[0].camera),
            ("shots[0].beat_id", lambda package: package.shots[0].beat_id),
        ],
    )
    def test_a_member_that_is_null_is_read_as_not_set(
        self, make_package: MakePackage, path: str, member: Callable[[Package], object]
    ) -> None:
        assert member(make_package({path: None})) is None

    def test_a_whole_number_written_with_a_point_is_read_as_whole(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[0].planned_s": 4.0, "shots[0].order": 1.0})

        assert (package.shots[0].planned_s, package.shots[0].order) == (4, 1)
        assert isinstance(package.shots[0].planned_s, int)


ON_FRAMES: Json = {"shots[1].first_frame": "frame-1", "shots[1].last_frame": "frame-2"}


class TestTheLastFrameOfAShot:
    def test_a_last_frame_is_read_as_written(self, make_package: MakePackage) -> None:
        assert shot_of(make_package(ON_FRAMES), "s02").last_frame == "frame-2"

    def test_the_whole_shot_is_read_with_it(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        assert plain(make_package(ON_FRAMES)) == pruned(make_document(ON_FRAMES))

    def test_a_shot_that_names_none_has_none(self, make_package: MakePackage) -> None:
        assert [shot.last_frame for shot in make_package().shots] == [None] * 4

    def test_a_last_frame_written_as_null_is_not_set(self, make_package: MakePackage) -> None:
        assert shot_of(make_package({"shots[1].last_frame": None}), "s02").last_frame is None

    def test_a_last_frame_of_the_wrong_kind_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"shots[1].last_frame": 5})

        with pytest.raises(PackageError, match=re.escape("shots[1].last_frame")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", ["0.1.0", "0.6.0", "0.7.0", "0.8.0"])
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({**ON_FRAMES, "contract_version": version})

        assert shot_of(package, "s02").last_frame == "frame-2"

    def test_the_loader_does_not_judge_it(self, make_package: MakePackage) -> None:
        # A last frame with no first frame, or one that names no asset, is the business of a check.
        package = make_package({"shots[0].last_frame": "no-such-asset"})

        assert shot_of(package, "s01").last_frame == "no-such-asset"


class TestThePaletteOfTheBrief:
    def test_a_brief_that_says_nothing_is_in_colour(self, make_package: MakePackage) -> None:
        assert make_package().brief.palette is Palette.COLOUR

    @pytest.mark.parametrize("palette", list(Palette), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, palette: Palette
    ) -> None:
        assert make_package({"brief.palette": palette.value}).brief.palette is palette

    def test_the_whole_brief_is_read_with_it(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        edits = {"brief.palette": "monochrome"}

        assert plain(make_package(edits)) == pruned(make_document(edits))

    @pytest.mark.parametrize("version", ["0.1.0", "0.8.0"])
    def test_a_package_of_an_older_minor_is_in_colour(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({"contract_version": version})

        assert package.brief.palette is Palette.COLOUR

    def test_a_palette_written_as_null_is_in_colour(self, make_package: MakePackage) -> None:
        assert make_package({"brief.palette": None}).brief.palette is Palette.COLOUR

    @pytest.mark.parametrize("palette", ["sepia", "Monochrome", "", "  "])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, palette: str
    ) -> None:
        document = make_document({"brief.palette": palette})

        with pytest.raises(
            PackageError,
            match=re.escape("brief.palette must be one of ['colour', 'monochrome']"),
        ):
            read_package(document, SOURCE)

    def test_a_palette_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"brief.palette": 1})

        with pytest.raises(PackageError, match=re.escape("brief.palette must be text")):
            read_package(document, SOURCE)


WAIVER_BY = "tail.findings[0].waiver.by"


def waiver_of(package: Package) -> Waiver:
    waiver = package.tail.findings[0].waiver
    assert waiver is not None
    return waiver


class TestAResolvedFinding:
    def test_the_resolution_and_the_judged_digest_are_read(self, make_package: MakePackage) -> None:
        edits = {
            "tail.findings[0].resolution": {"note": "Inserts moved to 1.5 s.", "on": "2026-11-10"},
            "tail.findings[0].judged_sha256": "a" * 64,
        }

        [finding] = make_package(edits, base="plain").tail.findings

        assert finding.resolution == Resolution("Inserts moved to 1.5 s.", "2026-11-10")
        assert finding.judged_sha256 == "a" * 64

    def test_a_finding_without_them_has_neither(self, make_package: MakePackage) -> None:
        [finding] = make_package(base="plain").tail.findings

        assert (finding.resolution, finding.judged_sha256) == (None, None)


class TestTheDeciderOfAWaiver:
    @pytest.mark.parametrize("by", list(WaiverBy), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, by: WaiverBy
    ) -> None:
        assert waiver_of(make_package({WAIVER_BY: by.value})).by is by

    def test_the_whole_waiver_is_read_with_it(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        edits = {WAIVER_BY: "user"}

        assert plain(make_package(edits)) == pruned(make_document(edits))

    @pytest.mark.parametrize("edits", [{}, {WAIVER_BY: None}], ids=["absent", "null"])
    def test_a_waiver_that_names_nobody_is_the_waiver_of_an_agent(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert waiver_of(make_package(edits)).by is WaiverBy.AGENT

    @pytest.mark.parametrize("version", ["0.1.0", "0.8.0"])
    def test_a_waiver_of_an_older_minor_is_the_waiver_of_an_agent(
        self, make_package: MakePackage, version: str
    ) -> None:
        assert waiver_of(make_package({"contract_version": version})).by is WaiverBy.AGENT

    def test_a_waiver_that_names_nobody_is_logged_as_an_agents(
        self, make_package: MakePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dramakit.package_loader"):
            make_package()

        assert (
            "tail.findings[0].waiver names no decider, so it is read as the waiver of an agent"
            in caplog.messages
        )

    @pytest.mark.parametrize("by", ["the client", "User", "", "  "])
    def test_anyone_else_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, by: str
    ) -> None:
        document = make_document({WAIVER_BY: by})

        with pytest.raises(
            PackageError, match=re.escape(f"{WAIVER_BY} must be one of ['user', 'agent']")
        ):
            read_package(document, SOURCE)

    def test_a_decider_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({WAIVER_BY: 1})

        with pytest.raises(PackageError, match=re.escape(f"{WAIVER_BY} must be text")):
            read_package(document, SOURCE)


AS_INSERT: Json = {"shots[1].insert_over": "s01", "shots[1].at_s": 0.5}


class TestTheSoundOfAnInsert:
    @pytest.mark.parametrize("sound", [member.value for member in InsertSound])
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, sound: str
    ) -> None:
        package = make_package({**AS_INSERT, "shots[1].insert_sound": sound})

        assert shot_of(package, "s02").insert_sound is InsertSound(sound)

    def test_the_members_are_the_words_of_the_contract(self, package_schema: Json) -> None:
        listed = package_schema["$defs"]["shot"]["properties"]["insert_sound"]["enum"]

        assert listed == [member.value for member in InsertSound]

    @pytest.mark.parametrize("edits", [{}, {"shots[1].insert_sound": None}], ids=["absent", "null"])
    def test_an_insert_that_says_nothing_keeps_the_sound_under_it(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        package = make_package({**AS_INSERT, **edits})

        assert shot_of(package, "s02").insert_sound is InsertSound.UNDER

    @pytest.mark.parametrize("sound", ["mute", "Duck", "", "  "])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, sound: str
    ) -> None:
        document = make_document({**AS_INSERT, "shots[1].insert_sound": sound})

        with pytest.raises(
            PackageError,
            match=re.escape("shots[1].insert_sound must be one of ['under', 'add', 'own', 'duck']"),
        ):
            read_package(document, SOURCE)

    def test_a_sound_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({**AS_INSERT, "shots[1].insert_sound": 3})

        with pytest.raises(PackageError, match=re.escape("shots[1].insert_sound must be text")):
            read_package(document, SOURCE)


FILL: Json = {"shots[1].fills": {"after": "s01", "kind": "continue", "seconds": 1.5}}


class TestAShotThatFillsAGap:
    def test_the_parent_the_kind_and_the_seconds_are_read(self, make_package: MakePackage) -> None:
        package = make_package(FILL)

        assert shot_of(package, "s02").fills == ShotFill(
            after="s01", kind=FillKind.CONTINUE, seconds=1.5
        )
        assert shot_of(package, "s01").fills is None

    def test_the_kinds_are_the_words_of_the_contract(self, package_schema: Json) -> None:
        listed = package_schema["$defs"]["shot_fill"]["properties"]["kind"]["enum"]

        assert listed == [member.value for member in FillKind]

    @pytest.mark.parametrize(
        ("key", "value", "message"),
        [
            ("kind", "hold", "must be one of ['continue', 'cutback']"),
            ("after", None, "is missing"),
            ("seconds", "two", "must be a number"),
        ],
    )
    def test_a_fault_is_refused_with_its_place(
        self, make_document: MakeDocument, key: str, value: object, message: str
    ) -> None:
        document = make_document({"shots[1].fills": {**FILL["shots[1].fills"], key: value}})

        with pytest.raises(PackageError, match=re.escape(f"shots[1].fills.{key} {message}")):
            read_package(document, SOURCE)


SYNC_SOUND: Json = {"shots[2].audio_content": "sync_sfx", "shots[2].event_s": 1.5}
SONG: Json = {
    "file": "song.wav",
    "length_s": 60,
    "vocal_stem": {"file": "vocal.wav", "sha256": "a" * 64},
    "vocal_activity": [{"from_s": 4.0, "to_s": 18.5}, {"from_s": 21.0, "to_s": 40.0}],
    "downbeats_s": [0.5, 2.5, 4.5],
}
FACT: Json = {
    "id": "f1",
    "beat_id": "b1",
    "subject": "the fisherman",
    "subject_id": "fisherman",
    "kind": "holds",
    "value": "carries the coiled rope",
}
BED: Json = {"id": "bed_harbour", "kind": "ambience", "source": "generate", "bed": "harbour"}


def with_cue(cue: Json) -> Callable[[list[Json]], list[Json]]:
    return lambda cues: [*cues, cue]


class TestTheFieldsOfMinorEleven:
    """The 0.11 fields: the model mirrors them and the schema takes them."""

    @pytest.mark.parametrize(
        ("model", "path"),
        [
            pytest.param(Song, ("song",), id="song"),
            pytest.param(VocalStem, ("song", "properties", "vocal_stem"), id="vocal stem"),
            pytest.param(VocalSpan, ("vocal_span",), id="vocal span"),
            pytest.param(Fact, ("fact",), id="fact"),
        ],
    )
    def test_a_new_class_has_the_fields_of_its_definition_and_requires_what_it_requires(
        self, package_schema: Json, model: type, path: tuple[str, ...]
    ) -> None:
        node: Json = package_schema["$defs"]
        for step in path:
            node = node[step]
        required = {
            field.name
            for field in fields(model)
            if field.default is MISSING and field.default_factory is MISSING
        }

        assert ([field.name for field in fields(model)], required) == (
            list(node["properties"]),
            set(node["required"]),
        )

    @pytest.mark.parametrize(
        ("path", "terms"),
        [
            pytest.param(("shot", "properties", "audio_content"), AudioContent, id="sound"),
            pytest.param(("fact", "properties", "kind"), FactKind, id="fact kind"),
        ],
    )
    def test_an_enum_holds_the_words_of_the_schema_in_their_order(
        self, package_schema: Json, path: tuple[str, ...], terms: type[Enum]
    ) -> None:
        node: Json = package_schema["$defs"]
        for step in path:
            node = node[step]

        assert node["enum"] == [member.value for member in terms]

    def test_a_take_that_keeps_its_sync_sound_is_read(self, make_package: MakePackage) -> None:
        package = make_package(SYNC_SOUND)

        assert shot_of(package, "s03").audio_content is AudioContent.SYNC_SFX

    def test_a_package_that_writes_every_new_field_fits_the_schema_and_is_read(
        self,
        make_document: MakeDocument,
        package_errors: PackageErrors,
        make_package: MakePackage,
    ) -> None:
        edits = {
            **SYNC_SOUND,
            "brief.song": SONG,
            "script.facts": [FACT, {**FACT, "id": "f2", "kind": "free", "superseded_by": "f3"}],
            "audio_cues": with_cue(BED),
        }

        assert package_errors(make_document(edits)) == []
        assert make_package(edits).package_id == "harbour-morning"

    @pytest.mark.parametrize("kind", ["music", "sfx", "silence"])
    def test_only_an_ambience_cue_is_a_bed(
        self, make_document: MakeDocument, package_errors: PackageErrors, kind: str
    ) -> None:
        document = make_document({"audio_cues": with_cue({**BED, "kind": kind})})

        assert package_errors(document) == ["audio_cues/1/kind:const"]

    def test_a_cue_with_no_bed_still_needs_a_shot_or_a_range(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document({"audio_cues": with_cue({"id": "loose", "kind": "ambience"})})

        assert package_errors(document) == ["audio_cues/1:anyOf"]

    @pytest.mark.parametrize("kind", ["dead", "Holds", "", None])
    def test_a_fact_of_another_kind_is_refused(
        self, make_document: MakeDocument, package_errors: PackageErrors, kind: object
    ) -> None:
        document = make_document({"script.facts": [{**FACT, "kind": kind}]})

        assert package_errors(document) == ["script/facts/0/kind:enum"]


LYRICS: Json = {"file": "lyrics.lrc", "sha256": "b" * 64}
MINOR_TWELVE: Json = {
    "shots[0].key": "opening",
    "shots[3].key": "ending",
    "brief.register": "elegiac",
    "brief.song": {**SONG, "lyrics_file": LYRICS},
}


class TestTheFieldsOfMinorTwelve:
    """The 0.12 fields: the model mirrors them and the schema takes them."""

    def test_the_lyric_file_has_the_fields_of_its_definition_and_requires_both(
        self, package_schema: Json
    ) -> None:
        node = package_schema["$defs"]["song"]["properties"]["lyrics_file"]
        required = {
            field.name
            for field in fields(LyricsFile)
            if field.default is MISSING and field.default_factory is MISSING
        }

        assert ([field.name for field in fields(LyricsFile)], required) == (
            list(node["properties"]),
            set(node["required"]),
        )

    @pytest.mark.parametrize(
        ("definition", "member", "terms"),
        [
            pytest.param("shot", "key", ShotKey, id="key"),
            pytest.param("brief", "register", Register, id="register"),
        ],
    )
    def test_an_enum_holds_the_words_of_the_schema_in_their_order(
        self, package_schema: Json, definition: str, member: str, terms: type[Enum]
    ) -> None:
        listed = package_schema["$defs"][definition]["properties"][member]["enum"]

        assert listed == [each.value for each in terms]

    def test_a_package_that_writes_every_new_field_fits_the_schema_and_still_loads(
        self,
        make_document: MakeDocument,
        package_errors: PackageErrors,
        make_package: MakePackage,
    ) -> None:
        assert package_errors(make_document(MINOR_TWELVE)) == []
        assert make_package(MINOR_TWELVE).package_id == "harbour-morning"

    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param({"shots[0].key": "climax"}, "shots/0/key:enum", id="key"),
            pytest.param({"brief.register": "Wry"}, "brief/register:enum", id="register"),
            pytest.param(
                {"brief.song": {**SONG, "lyrics_file": {"file": "lyrics.lrc"}}},
                "brief/song/lyrics_file:required",
                id="lyrics without hash",
            ),
            pytest.param(
                {"brief.lyrics_file": LYRICS}, "brief:additionalProperties", id="lyrics, no song"
            ),
        ],
    )
    def test_a_field_outside_its_words_or_its_place_is_refused(
        self, make_document: MakeDocument, package_errors: PackageErrors, edits: Json, error: str
    ) -> None:
        assert package_errors(make_document(edits)) == [error]


SERIES: Json = {
    "series_id": "last-ferry",
    "episode": 3,
    "bible": "../../bible.json",
    "story_time": {"start": {"day": 3, "order": 1}, "end": {"day": 4}},
    "bible_sha": "c" * 64,
}
LOOP: Json = {
    "loop": "what-the-letter-says",
    "text": "What does the letter say?",
    "weight": "major",
    "window": {"first": 4, "last": 6},
    "at": "b2",
}
DELTA: Json = {
    "facts_established": [{"fact": "f1", "at": "b1"}],
    "facts_superseded": [{"fact": "ferry-runs-daily", "by": "f2", "at": "s02"}],
    "loops_opened": [LOOP],
    "loops_closed": [{"loop": "who-rang-the-bell", "at": "s04"}],
    "secrets_revealed": [{"secret": "line-closes", "to": ["fisherman"], "at": "s03"}],
    "states_started": [
        {
            "subject": "fisherman",
            "state": "fisherman-soaked",
            "parent": "fisherman-base",
            "changes": {
                "condition": "soaked to the skin",
                "base_expression": "gasping",
                "build": "hunched",
                "drops": ["outfit"],
            },
            "until": {"day": 5, "order": 1},
            "reason": "the wave over the bow",
            "at": "s03",
        }
    ],
    "exits": [{"subject": "harbour-master", "status": "exited", "fact": "f3", "at": "s04"}],
    "returns": [{"subject": "ferry-hand", "at": "s01"}],
}
CANON: Json = {"bible_sha": "c" * 64, "script_sha256": "d" * 64, "at": "2026-11-05T12:00:00Z"}
MINOR_THIRTEEN: Json = {
    "brief.series": SERIES,
    "assets[0].source": "library",
    "assets[0].plate_id": "harbour-plate-day",
    "series_delta": DELTA,
    "tail.canon": CANON,
}
DELTA_ITEM = ("properties", "series_delta", "properties")


class TestTheFieldsOfMinorThirteen:
    """The 0.13 fields of a series episode: the model mirrors them and the schema takes them."""

    @pytest.mark.parametrize(
        ("model", "path"),
        [
            pytest.param(SeriesLink, ("$defs", "brief", "properties", "series"), id="series"),
            pytest.param(
                StorySpan,
                ("$defs", "brief", "properties", "series", "properties", "story_time"),
                id="story span",
            ),
            pytest.param(StoryTime, ("$defs", "story_time"), id="story time"),
            pytest.param(CanonStamp, ("$defs", "tail", "properties", "canon"), id="canon"),
            pytest.param(SeriesDelta, ("properties", "series_delta"), id="delta"),
            pytest.param(FactEstablished, (*DELTA_ITEM, "facts_established", "items"), id="fact"),
            pytest.param(FactSuperseded, (*DELTA_ITEM, "facts_superseded", "items"), id="super"),
            pytest.param(LoopOpened, (*DELTA_ITEM, "loops_opened", "items"), id="opened"),
            pytest.param(
                EpisodeRange,
                (*DELTA_ITEM, "loops_opened", "items", "properties", "window"),
                id="window",
            ),
            pytest.param(LoopClosed, (*DELTA_ITEM, "loops_closed", "items"), id="closed"),
            pytest.param(SecretRevealed, (*DELTA_ITEM, "secrets_revealed", "items"), id="secret"),
            pytest.param(StateStarted, (*DELTA_ITEM, "states_started", "items"), id="state"),
            pytest.param(
                StateChanges,
                (*DELTA_ITEM, "states_started", "items", "properties", "changes"),
                id="changes",
            ),
            pytest.param(SeriesExit, (*DELTA_ITEM, "exits", "items"), id="exit"),
            pytest.param(SeriesReturn, (*DELTA_ITEM, "returns", "items"), id="return"),
        ],
    )
    def test_a_new_class_has_the_fields_of_its_definition_and_requires_what_it_requires(
        self, package_schema: Json, model: type, path: tuple[str, ...]
    ) -> None:
        node: Json = package_schema
        for step in path:
            node = node[step]
        required = {
            field.name
            for field in fields(model)
            if field.default is MISSING and field.default_factory is MISSING
        }

        assert ([field.name for field in fields(model)], required) == (
            list(node["properties"]),
            set(node.get("required", [])),
        )

    @pytest.mark.parametrize(
        ("member", "terms"),
        [
            pytest.param(("loops_opened", "weight"), LoopWeight, id="weight"),
            pytest.param(("exits", "status"), ExitStatus, id="exit"),
        ],
    )
    def test_an_enum_holds_the_words_of_the_schema_in_their_order(
        self, package_schema: Json, member: tuple[str, str], terms: type[Enum]
    ) -> None:
        entries, name = member
        node = package_schema["properties"]["series_delta"]["properties"][entries]["items"]

        assert node["properties"][name]["enum"] == [each.value for each in terms]

    def test_a_package_that_writes_every_new_field_fits_the_schema_and_is_read_as_written(
        self,
        make_document: MakeDocument,
        package_errors: PackageErrors,
        make_package: MakePackage,
    ) -> None:
        document = make_document(MINOR_THIRTEEN)
        package = make_package(MINOR_THIRTEEN)

        assert package_errors(document) == []
        assert (
            plain(package.brief.series),
            package.assets[0].plate_id,
            plain(package.series_delta),
            plain(package.tail.canon),
        ) == (
            pruned(document["brief"]["series"]),
            "harbour-plate-day",
            pruned(document["series_delta"]),
            pruned(document["tail"]["canon"]),
        )

    @pytest.mark.parametrize("base", BASES)
    def test_a_package_that_stands_alone_holds_none_of_them(
        self, make_package: MakePackage, base: str
    ) -> None:
        package = make_package(base=base)

        assert (
            package.brief.series,
            {asset.plate_id for asset in package.assets},
            package.series_delta,
            package.tail.canon,
        ) == (None, {None}, None, None)

    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param(
                {"assets[0].plate_id": "harbour-plate-day"},
                "assets/0/source:const",
                id="plate of a generated asset",
            ),
            pytest.param(
                {
                    "brief.series": {
                        key: value for key, value in SERIES.items() if key != "bible_sha"
                    }
                },
                "brief/series:required",
                id="series without the sha of its bible",
            ),
            pytest.param(
                {"series_delta": {"facts_established": [{"fact": "f1"}]}},
                "series_delta/facts_established/0:required",
                id="entry without its beat or shot",
            ),
            pytest.param(
                {"series_delta": {"exits": [{"subject": "bo", "status": "gone", "at": "s04"}]}},
                "series_delta/exits/0/status:enum",
                id="exit status",
            ),
            pytest.param(
                {
                    "series_delta": {
                        "states_started": [
                            {"subject": "bo", "state": "x", "changes": {}, "at": "s01"}
                        ]
                    }
                },
                "series_delta/states_started/0/changes:minProperties",
                id="empty changes",
            ),
            pytest.param(
                {"tail.canon": {**CANON, "at": "yesterday"}},
                "tail/canon/at:pattern",
                id="canon time",
            ),
        ],
    )
    def test_a_field_outside_its_words_or_its_place_is_refused(
        self, make_document: MakeDocument, package_errors: PackageErrors, edits: Json, error: str
    ) -> None:
        assert package_errors(make_document(edits)) == [error]


def with_song(**members: object) -> Json:
    return {"brief.song": {**SONG, **members}}


def song_of(package: Package) -> Song:
    song = package.brief.song
    assert song is not None
    return song


class TestTheRegisterAndTheLyricFile:
    def test_the_model_holds_every_new_field_as_written(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        assert plain(make_package(MINOR_TWELVE)) == pruned(make_document(MINOR_TWELVE))

    @pytest.mark.parametrize("register", list(Register), ids=lambda member: member.value)
    def test_every_register_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, register: Register
    ) -> None:
        assert make_package({"brief.register": register.value}).brief.register is register

    def test_a_brief_that_names_none_has_no_register(self, make_package: MakePackage) -> None:
        assert make_package().brief.register is None

    @pytest.mark.parametrize("word", ["Wry", "tense", ""])
    def test_another_register_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({"brief.register": word})

        with pytest.raises(
            PackageError,
            match=re.escape(
                "brief.register must be one of ['elegiac', 'reverent', 'dreamlike', 'wry', "
                f"'urgent'], got {word!r}"
            ),
        ):
            read_package(document, SOURCE)

    def test_the_lyric_file_is_read_with_its_song(self, make_package: MakePackage) -> None:
        package = make_package(with_song(lyrics_file=LYRICS))

        assert song_of(package).lyrics_file == LyricsFile(file="lyrics.lrc", sha256="b" * 64)

    @pytest.mark.parametrize(
        "edits",
        [{"brief.lyrics_file": LYRICS}, {"brief.lyrics_file": LYRICS, "brief.song": SONG}],
        ids=["no song", "beside the song"],
    )
    def test_a_lyric_file_outside_a_song_is_refused(
        self, make_document: MakeDocument, edits: Json
    ) -> None:
        with pytest.raises(
            PackageError,
            match=re.escape(
                "brief.lyrics_file is no member of the brief: the words belong to the song, as "
                "brief.song.lyrics_file, and a brief without a song has none"
            ),
        ):
            read_package(make_document(edits), SOURCE)

    def test_a_lyric_file_without_its_hash_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document(with_song(lyrics_file={"file": "lyrics.lrc"}))

        with pytest.raises(PackageError, match=re.escape("brief.song.lyrics_file.sha256")):
            read_package(document, SOURCE)


WORDS = b"[00:04.00] first line\n[00:09.50] second line\n"


class TestTheLyricFileOnDisk:
    """The film lies in `film/`, the package in `film/drama/`, as the skills lay them out."""

    @pytest.fixture
    def package_file(self, tmp_path: Path) -> Path:
        (tmp_path / "film" / "drama").mkdir(parents=True)
        (tmp_path / "film" / "media").mkdir()
        return tmp_path / "film" / "drama" / "package.json"

    @staticmethod
    def with_lyrics(make_package: MakePackage, file: str, brief: Json | None = None) -> Package:
        recorded = {"file": file, "sha256": hashlib.sha256(WORDS).hexdigest()}
        edits = {**with_song(lyrics_file=recorded), "brief.film_folder": "..", **(brief or {})}
        return make_package(edits)

    @pytest.mark.parametrize("file", ["../media/lyrics.lrc", "lyrics.lrc"])
    def test_a_file_inside_the_film_folder_is_read_while_it_matches_its_hash(
        self, make_package: MakePackage, package_file: Path, file: str
    ) -> None:
        (package_file.parent / file).write_bytes(WORDS)
        package = self.with_lyrics(make_package, file)

        assert read_lyrics(package_file, package.brief) == WORDS.decode()

    def test_a_file_named_by_its_absolute_path_inside_the_film_is_read(
        self, make_package: MakePackage, package_file: Path
    ) -> None:
        where = package_file.parents[1] / "media" / "lyrics.lrc"
        where.write_bytes(WORDS)

        assert read_lyrics(package_file, self.with_lyrics(make_package, str(where)).brief)

    @pytest.mark.parametrize(
        "file", ["../../lyrics.lrc", "/etc/hostname"], ids=["climbs out", "elsewhere"]
    )
    def test_a_file_outside_the_film_folder_is_refused_before_it_is_read(
        self, make_package: MakePackage, package_file: Path, file: str
    ) -> None:
        package = self.with_lyrics(make_package, file)

        with pytest.raises(DramaError, match=r"outside the film folder .*/film: put the lyric"):
            read_lyrics(package_file, package.brief)

    def test_without_a_film_folder_the_folder_of_the_package_file_bounds_it(
        self, make_package: MakePackage, package_file: Path
    ) -> None:
        package = self.with_lyrics(make_package, "../media/lyrics.lrc", {"brief.film_folder": None})

        with pytest.raises(DramaError, match="outside the film folder"):
            lyrics_path(package_file, package.brief)

    def test_a_file_changed_since_its_hash_was_recorded_is_refused_with_both_hashes(
        self, make_package: MakePackage, package_file: Path
    ) -> None:
        package = self.with_lyrics(make_package, "lyrics.lrc")
        changed = WORDS + b"[00:14.00] a third line\n"
        (package_file.parent / "lyrics.lrc").write_bytes(changed)

        with pytest.raises(
            DramaError,
            match=re.escape(
                f"has changed since brief.song.lyrics_file.sha256 recorded it: its bytes hash to "
                f"{hashlib.sha256(changed).hexdigest()}, and the brief records "
                f"{hashlib.sha256(WORDS).hexdigest()}"
            ),
        ):
            read_lyrics(package_file, package.brief)

    def test_a_missing_file_is_named(self, make_package: MakePackage, package_file: Path) -> None:
        package = self.with_lyrics(make_package, "lyrics.lrc")

        with pytest.raises(FileNotFoundError, match=r"the lyric file not found: .*/lyrics\.lrc$"):
            read_lyrics(package_file, package.brief)

    @pytest.mark.parametrize("edits", [{}, with_song()], ids=["no song", "song without words"])
    def test_a_brief_that_records_no_lyric_file_has_none_to_read(
        self, make_package: MakePackage, package_file: Path, edits: Json
    ) -> None:
        with pytest.raises(
            DramaError, match=re.escape("the brief records no lyric file (brief.song.lyrics_file)")
        ):
            read_lyrics(package_file, make_package(edits).brief)


class TestTheSongAsMeasured:
    def test_the_model_holds_the_vocal_stem_and_the_measures_as_written(
        self, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        assert plain(make_package(with_song())) == pruned(make_document(with_song()))

    def test_the_measures_are_read_as_their_types(self, make_package: MakePackage) -> None:
        song = song_of(make_package(with_song()))

        assert (song.vocal_stem, song.vocal_activity, song.downbeats_s) == (
            VocalStem(file="vocal.wav", sha256="a" * 64),
            (VocalSpan(from_s=4.0, to_s=18.5), VocalSpan(from_s=21.0, to_s=40.0)),
            (0.5, 2.5, 4.5),
        )

    @pytest.mark.parametrize("unset", [{}, {"vocal_activity": None}], ids=["absent", "null"])
    def test_a_song_nobody_measured_has_no_vocal_activity(
        self, make_package: MakePackage, unset: Json
    ) -> None:
        bare = {name: value for name, value in SONG.items() if name != "vocal_activity"}
        song = song_of(make_package({"brief.song": {**bare, **unset}}))

        assert (song.vocal_activity, song.downbeats_s) == (None, (0.5, 2.5, 4.5))

    def test_an_empty_list_is_a_song_with_no_voice(self, make_package: MakePackage) -> None:
        assert song_of(make_package(with_song(vocal_activity=[]))).vocal_activity == ()

    def test_a_span_that_ends_on_the_last_second_within_float_noise_is_read(
        self, make_package: MakePackage
    ) -> None:
        song = song_of(make_package(with_song(vocal_activity=[{"from_s": 50, "to_s": 60.0000004}])))

        assert song.vocal_activity == (VocalSpan(from_s=50, to_s=60.0000004),)

    @pytest.mark.parametrize(
        ("members", "message"),
        [
            pytest.param(
                {"vocal_activity": [{"from_s": 5, "to_s": 5}]},
                "brief.song.vocal_activity[0].to_s must be after its from_s 5, got 5",
                id="empty span",
            ),
            pytest.param(
                {"vocal_activity": [{"from_s": 4, "to_s": 18.5}, {"from_s": 18, "to_s": 40}]},
                "brief.song.vocal_activity[1].from_s must be after "
                "brief.song.vocal_activity[0].to_s 18.5, got 18: the spans go in playing order "
                "and apart",
                id="overlap",
            ),
            pytest.param(
                {"vocal_activity": [{"from_s": 4, "to_s": 18.5}, {"from_s": 18.5, "to_s": 40}]},
                "brief.song.vocal_activity[1].from_s must be after "
                "brief.song.vocal_activity[0].to_s 18.5, got 18.5",
                id="touching",
            ),
            pytest.param(
                {"vocal_activity": [{"from_s": 21, "to_s": 40}, {"from_s": 4, "to_s": 18.5}]},
                "brief.song.vocal_activity[1].from_s must be after "
                "brief.song.vocal_activity[0].to_s 40, got 4",
                id="out of order",
            ),
            pytest.param(
                {"vocal_activity": [{"from_s": 50, "to_s": 61}]},
                "brief.song.vocal_activity[0].to_s must be inside the 60 s of the song, got 61",
                id="past the end",
            ),
            pytest.param(
                {"downbeats_s": [0.5, 2.5, 2]},
                "brief.song.downbeats_s[2] must be after brief.song.downbeats_s[1] 2.5, got 2: "
                "the downbeats rise",
                id="falling downbeat",
            ),
            pytest.param(
                {"downbeats_s": [0.5, 0.5]},
                "brief.song.downbeats_s[1] must be after brief.song.downbeats_s[0] 0.5, got 0.5",
                id="repeated downbeat",
            ),
            pytest.param(
                {"downbeats_s": [0.5, "2.5"]},
                "brief.song.downbeats_s[1] must be a number, got text",
                id="downbeat no number",
            ),
            pytest.param(
                {"vocal_stem": {"file": "vocal.wav"}},
                "brief.song.vocal_stem.sha256 is missing",
                id="stem without hash",
            ),
        ],
    )
    def test_a_measure_out_of_order_is_refused_with_its_place(
        self, make_package: MakePackage, members: Json, message: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: {re.escape(message)}"):
            make_package(with_song(**members))

    @pytest.mark.parametrize("version", ["0.4.0", "0.10.0"])
    def test_a_song_of_an_older_minor_is_read_without_them(
        self, make_package: MakePackage, version: str
    ) -> None:
        bare = {"file": "song.wav", "length_s": 60}
        song = song_of(make_package({"brief.song": bare, "contract_version": version}))

        assert (song.vocal_stem, song.vocal_activity, song.downbeats_s) == (None, None, ())


def asset_of_kind(kind: str) -> Asset:
    return Asset(id="picture", kind=kind, source=Provision.GENERATE)


class TestTheKindOfAFrame:
    @pytest.mark.parametrize("kind", ["last frame", "Last Frame", "  last   frame ", "LAST FRAME"])
    def test_a_last_frame_is_found_whatever_the_case_and_spacing(self, kind: str) -> None:
        asset = asset_of_kind(kind)

        assert (asset.is_last_frame, asset.is_first_frame, asset.is_frame) == (True, False, True)

    @pytest.mark.parametrize("kind", ["first frame", "First  Frame", " FIRST FRAME"])
    def test_a_first_frame_is_found_whatever_the_case_and_spacing(self, kind: str) -> None:
        asset = asset_of_kind(kind)

        assert (asset.is_first_frame, asset.is_last_frame, asset.is_frame) == (True, False, True)

    @pytest.mark.parametrize(
        "kind", ["location plate", "face view", "frame", "last", "last frames", "the last frame"]
    )
    def test_any_other_kind_is_no_frame(self, kind: str) -> None:
        asset = asset_of_kind(kind)

        assert (asset.is_first_frame, asset.is_last_frame, asset.is_frame) == (False, False, False)


class TestTheContractVersion:
    def test_the_minor_that_is_read_is_the_one_of_the_bundled_schema(
        self, package_schema: Json
    ) -> None:
        major, minor, _ = package_schema["properties"]["contract_version"]["const"].split(".")

        assert (int(major), int(minor)) == SUPPORTED_CONTRACTS[-1]

    @pytest.mark.parametrize(
        "version",
        [
            *(f"0.{minor}.{patch}" for minor in range(1, BUNDLED_MINOR + 1) for patch in (0, 3)),
            "0.1.100",
        ],
    )
    def test_a_patch_of_a_known_minor_is_read(
        self, make_package: MakePackage, version: str
    ) -> None:
        assert make_package({"contract_version": version}).contract_version == version

    @pytest.mark.parametrize("version", ["0.0.9", f"0.{BUNDLED_MINOR + 1}.0", "1.0.0", "1.1.0"])
    def test_another_minor_or_major_is_refused_with_the_ones_that_are_read(
        self, make_package: MakePackage, version: str
    ) -> None:
        earlier = ", ".join(rf"0\.{minor}\.x" for minor in range(1, BUNDLED_MINOR))
        with pytest.raises(
            PackageError,
            match=rf"contract_version {re.escape(version)} is not one .* {earlier} and "
            rf"0\.{BUNDLED_MINOR}\.x",
        ):
            make_package({"contract_version": version})

    def test_the_refusal_names_the_minor_this_reader_knows(
        self, make_package: MakePackage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        unknown = BUNDLED_MINOR + 1
        monkeypatch.setattr("dramakit.package_loader.SUPPORTED_CONTRACTS", ((0, unknown),))

        with pytest.raises(PackageError, match=rf"it reads 0\.{unknown}\.x"):
            make_package({"contract_version": "0.1.0"})

    @pytest.mark.parametrize("version", ["0.1", "v0.1.0", "0.1.0-rc1", "", "one"])
    def test_a_version_that_is_not_three_numbers_is_refused(
        self, make_package: MakePackage, version: str
    ) -> None:
        with pytest.raises(PackageError, match=r"three numbers such as 0\.1\.0"):
            make_package({"contract_version": version})


class TestWhatIsRefused:
    @pytest.mark.parametrize("document", [None, [], "package", 3])
    def test_a_document_that_is_no_object_is_refused(self, document: object) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: the document must be an object"):
            read_package(document, SOURCE)

    @pytest.mark.parametrize(
        "path",
        [
            "contract_version",
            "package_id",
            "brief",
            "script",
            "tail",
            "brief.mode",
            "brief.family",
            "brief.runtime_s",
            "brief.text_mode",
            "script.file",
            "script.beats[0].id",
            "shots[0].id",
            "shots[0].planned_s",
            "shots[0].origin",
            "shots[0].fallback",
            "narration[0].text",
            "narration[0].delivery_mode",
            "tail.provenance",
        ],
    )
    def test_a_member_the_checks_cannot_do_without_is_missing(
        self, make_package: MakePackage, path: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: {re.escape(path)} is missing$"):
            make_package({path: None})

    @pytest.mark.parametrize(
        ("path", "value", "message"),
        [
            ("shots[1].planned_s", "four", r"shots\[1\]\.planned_s must be a number, got text"),
            ("brief.runtime_s", "16", r"brief\.runtime_s must be a number, got text"),
            ("brief.wordless", "yes", r"brief\.wordless must be true or false, got text"),
            ("brief.wordless", 1, r"brief\.wordless must be true or false, got a number"),
            (
                "brief.youngest_viewer_age",
                8.5,
                r"brief\.youngest_viewer_age must be a whole number, got a number",
            ),
            (
                "brief.youngest_viewer_age",
                "eight",
                r"brief\.youngest_viewer_age must be a whole number, got text",
            ),
            (
                "brief.youngest_viewer_age",
                True,
                r"brief\.youngest_viewer_age must be a whole number, got true or false",
            ),
            ("brief.family", 3, r"brief\.family must be text, got a number"),
            ("brief.claims", "one", r"brief\.claims must be a list, got text"),
            ("brief.claims", [1], r"brief\.claims\[0\] must be text, got a number"),
            ("shots", {}, r"shots must be a list, got an object"),
            ("shots[0]", "s01", r"shots\[0\] must be an object, got text"),
            ("shots[0].camera", [], r"shots\[0\]\.camera must be an object, got a list"),
            ("shots[0].origin", "hologram", r"shots\[0\]\.origin must be one of .* got 'hologram'"),
            ("brief.mode", "live", r"brief\.mode must be one of .* got 'live'"),
            (
                "props",
                [{"id": "rope", "name": "Rope", "independent": "yes"}],
                r"props\[0\]\.independent must be true or false",
            ),
            (
                "tail.provenance.tool_versions",
                {"dramakit": 1},
                r"tail\.provenance\.tool_versions\.dramakit must be text",
            ),
            (
                "tail.findings[0].waiver",
                {"reason": "go", "on": "yesterday"},
                r"tail\.findings\[0\]\.waiver: .*YYYY-MM-DD",
            ),
        ],
    )
    def test_a_member_of_the_wrong_kind_is_refused_with_its_place(
        self, make_package: MakePackage, path: str, value: object, message: str
    ) -> None:
        with pytest.raises(PackageError, match=rf"^{SOURCE}: {message}"):
            make_package({path: value})


class TestLoadingAFile:
    @pytest.fixture
    def package_file(self, tmp_path: Path, make_document: MakeDocument) -> Path:
        path = tmp_path / "harbour.json"
        path.write_text(json.dumps(make_document()), encoding="utf-8")
        return path

    def test_a_package_file_is_read_and_its_errors_name_the_file(
        self, package_file: Path, make_document: MakeDocument
    ) -> None:
        assert plain(load_package(package_file)) == pruned(make_document())

    def test_the_source_of_an_error_is_the_path_of_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text(json.dumps({"contract_version": "0.1.0"}), encoding="utf-8")

        with pytest.raises(PackageError, match=rf"^{re.escape(str(path))}: package_id is missing$"):
            load_package(path)

    def test_a_file_that_is_not_there_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(PackageError, match="the package file not found"):
            load_package(tmp_path / "nowhere.json")

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("{", "is not valid JSON"),
            ('{"a": 1, "a": 2}', "the key 'a' appears twice"),
            ('{"a": NaN}', "not a finite JSON number"),
            ("[]", "the document must be an object"),
        ],
    )
    def test_text_that_is_no_package_is_refused_with_the_reason(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        path = tmp_path / "bad.json"
        path.write_text(text, encoding="utf-8")

        with pytest.raises(PackageError, match=message):
            load_package(path)

    def test_a_file_that_is_not_utf8_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_bytes(b'{"a": "\xff"}')

        with pytest.raises(PackageError, match="not UTF-8 text"):
            load_package(path)

    def test_the_read_is_logged_with_the_size_of_the_package(
        self, tmp_path: Path, make_document: MakeDocument, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = tmp_path / "three-scenes.json"
        path.write_text(
            json.dumps(make_document({"scenes": lambda old: [*old, {"id": "sc3"}]})),
            encoding="utf-8",
        )

        with caplog.at_level(logging.INFO, logger="dramakit.package_loader"):
            load_package(path)

        assert [record.getMessage() for record in caplog.records] == [
            "read package harbour-morning: 2 beats, 3 scenes, 4 shots"
        ]


AD = {
    "brief.call_to_action": {"text": "Book a table tonight", "link": "harbourcafe.example"},
    "brief.legal": [{"id": "terms", "text": "Tables subject to availability."}],
    "brief.brand": {
        "name": "Harbour Cafe",
        "logo": "brand/logo.png",
        "colours": ["#0B3D5C", "#F2C14E"],
        "font": "brand/sign.ttf",
    },
    "brief.versions": [{"id": "v6", "runtime_s": 6}],
    "brief.aspects": ["9:16", "1:1"],
    "props[0].product": True,
    "shots[3].packshot": True,
    "versions": [{"id": "v6", "shots": [{"shot_id": "s01", "in_s": 0.5}, {"shot_id": "s04"}]}],
    "overlays": lambda overlays: [
        *overlays,
        {"id": "card", "kind": "end_card", "shot_id": "s04", "version": "v6"},
        {"id": "terms-s04", "kind": "legal", "legal_id": "terms", "shot_id": "s04"},
        {
            "id": "mark",
            "kind": "logo",
            "range_s": {"start_s": 0, "end_s": 2},
            "logo": {"brand": True, "position": "top_right", "size": 0.12},
        },
    ],
}


class TestTheAskOfAnAd:
    """The 0.24 fields of an ad: the schema takes them and the model holds them as written."""

    def test_the_model_holds_the_ad_as_the_document_says(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document(AD)

        assert package_errors(document) == []
        assert plain(read_package(document, SOURCE)) == pruned(document)

    def test_a_package_that_sells_nothing_holds_none_of_it(self, make_package: MakePackage) -> None:
        package = make_package()
        brief = package.brief

        assert (brief.call_to_action, brief.legal, brief.brand, brief.versions, brief.aspects) == (
            None,
            (),
            None,
            (),
            (),
        )
        assert (package.props[0].product, package.versions) == (False, ())
        assert not any(shot.packshot for shot in package.shots)

    def test_a_brand_reads_its_clear_zone_and_says_nothing_where_it_gives_none(
        self, make_package: MakePackage
    ) -> None:
        zoned = make_package({"brief.brand": {"name": "Cafe", "logo": "l.png", "clear_zone": 0.5}})
        plain = make_package(AD)

        assert (zoned.brief.brand and zoned.brief.brand.clear_zone) == 0.5
        assert (plain.brief.brand and plain.brief.brand.clear_zone) is None

    def test_a_brand_logo_names_no_library_item(self, make_package: MakePackage) -> None:
        logo = make_package(AD).overlays[-1].logo
        assert logo is not None

        assert (logo.library_id, logo.brand) == (None, True)

    @pytest.mark.parametrize(
        ("overlay", "error"),
        [
            pytest.param(
                {"kind": "end_card", "text": "Book now"},
                "overlays/1:not",
                id="end card with words of its own",
            ),
            pytest.param({"kind": "legal"}, "overlays/1:required", id="legal without its line"),
            pytest.param(
                {"kind": "legal", "legal_id": "terms", "text": "Terms apply."},
                "overlays/1:not",
                id="legal with words of its own",
            ),
            pytest.param(
                {"kind": "caption", "text": "Hi", "legal_id": "terms"},
                "overlays/1:not",
                id="caption naming a legal line",
            ),
            pytest.param(
                {
                    "kind": "logo",
                    "logo": {
                        "library_id": "mark",
                        "brand": True,
                        "position": "center",
                        "size": 0.2,
                    },
                },
                "overlays/1/logo:not",
                id="logo of the library and the brand",
            ),
            pytest.param(
                {"kind": "logo", "logo": {"position": "center", "size": 0.2}},
                "overlays/1/logo:anyOf",
                id="logo of nothing",
            ),
        ],
    )
    def test_an_overlay_that_says_what_its_kind_cannot_is_refused(
        self,
        make_document: MakeDocument,
        package_errors: PackageErrors,
        overlay: Json,
        error: str,
    ) -> None:
        added = {"id": "o", "shot_id": "s04", **overlay}
        document = make_document({**AD, "overlays": lambda overlays: [overlays[0], added]})

        assert error in package_errors(document)

    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param(
                {"brief.call_to_action": {"link": "harbourcafe.example"}},
                "brief/call_to_action:required",
                id="call to action without its words",
            ),
            pytest.param(
                {"brief.brand": {"name": "Cafe", "colours": ["navy"]}},
                "brief/brand/colours/0:pattern",
                id="colour by name",
            ),
            pytest.param(
                {"brief.brand": {"name": "Cafe", "logo": "brand/logo.png", "clear_zone": -1}},
                "brief/brand/clear_zone:minimum",
                id="negative clear zone",
            ),
            pytest.param({"brief.aspects": ["vertical"]}, "brief/aspects/0:pattern", id="aspect"),
            pytest.param({"versions": [{"id": "v6", "shots": []}]}, "versions/0/shots:minItems"),
        ],
    )
    def test_an_ask_outside_its_shape_is_refused(
        self, make_document: MakeDocument, package_errors: PackageErrors, edits: Json, error: str
    ) -> None:
        assert package_errors(make_document(edits)) == [error]

    @pytest.mark.parametrize(
        ("model", "path"),
        [
            pytest.param(
                CallToAction, ("$defs", "brief", "properties", "call_to_action"), id="action"
            ),
            pytest.param(LegalLine, ("$defs", "brief", "properties", "legal", "items"), id="legal"),
            pytest.param(Brand, ("$defs", "brief", "properties", "brand"), id="brand"),
            pytest.param(
                VersionAsk, ("$defs", "brief", "properties", "versions", "items"), id="ask"
            ),
            pytest.param(VersionCut, ("$defs", "version_cut"), id="cut"),
            pytest.param(
                VersionShot,
                ("$defs", "version_cut", "properties", "shots", "items"),
                id="kept shot",
            ),
        ],
    )
    def test_a_new_class_has_the_fields_of_its_definition(
        self, package_schema: Json, model: type, path: tuple[str, ...]
    ) -> None:
        node: Json = package_schema
        for step in path:
            node = node[step]
        required = {
            field.name
            for field in fields(model)
            if field.default is MISSING and field.default_factory is MISSING
        }

        assert ([field.name for field in fields(model)], required) == (
            list(node["properties"]),
            set(node["required"]),
        )


ANIMATED = {
    "shots[1].engine": "animated",
    "shots[1].animation": {"technique": "cutout"},
    "characters[0].rig": {"palette": ["#2D3142", "#EF8354"], "mouths": "extended"},
}


class TestAnAnimatedShot:
    """The 0.25 fields: a shot animkit animates, and the puppet of a character."""

    def test_the_model_holds_the_engine_and_the_rig_as_written(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document(ANIMATED)

        assert package_errors(document) == []
        assert plain(read_package(document, SOURCE)) == pruned(document)

    def test_a_shot_without_an_engine_is_made_on_fal(self, make_package: MakePackage) -> None:
        package = make_package()

        assert {(shot.engine, shot.animation) for shot in package.shots} == {(Engine.FAL, None)}
        assert all(character.rig is None for character in package.characters)

    @pytest.mark.parametrize(
        ("edits", "error"),
        [
            pytest.param({"shots[1].engine": "animated"}, "shots/1:required", id="no technique"),
            pytest.param(
                {"shots[1].animation": {"technique": "cutout"}},
                "shots/1:required",
                id="technique without the engine",
            ),
            pytest.param(
                {**ANIMATED, "shots[1].first_frame": "harbour-plate"},
                "shots/1:not",
                id="a fal first frame",
            ),
            pytest.param(
                {"shots[1].animation": {"technique": "clay"}, "shots[1].engine": "animated"},
                "shots/1/animation/technique:enum",
                id="unknown technique",
            ),
            pytest.param(
                {"characters[0].rig": {"palette": ["navy"]}},
                "characters/0/rig/palette/0:pattern",
                id="colour by name",
            ),
        ],
    )
    def test_an_animated_shot_that_breaks_the_contract_is_refused(
        self,
        make_document: MakeDocument,
        package_errors: PackageErrors,
        edits: Json,
        error: str,
    ) -> None:
        assert error in package_errors(make_document(edits))
