"""Reading the shot fields of 0.10.0 to 0.12.0: the source of a first frame, premise breaks,
state scope, the moment of a sync sound and the key shots."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from dramakit.errors import PackageError
from dramakit.package import Package, Shot, TrackedState
from dramakit.package_loader import read_package
from dramakit.package_terms import AudioContent, FirstFrameSource, Premise, ShotKey, StateScope

Json = dict[str, Any]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]

SOURCE = "the harbour package"
# s03 continues s02 across the cut into sc2 and tracks the boat's condition.
CONTINUING = "shots[2]"
TRACKED = f"{CONTINUING}.tracked[0]"
OLDER_MINORS = ["0.1.0", "0.9.0"]


def continuing(package: Package) -> Shot:
    return package.shots[2]


def boat_condition(package: Package) -> TrackedState:
    return continuing(package).tracked[0]


class TestTheSourceOfAFirstFrame:
    def test_the_end_of_a_take_is_read_as_its_member(self, make_package: MakePackage) -> None:
        package = make_package({f"{CONTINUING}.first_frame_source": "take_end"})

        assert continuing(package).first_frame_source is FirstFrameSource.TAKE_END

    @pytest.mark.parametrize("edits", [{}, {f"{CONTINUING}.first_frame_source": None}])
    def test_a_shot_that_names_none_has_none(self, make_package: MakePackage, edits: Json) -> None:
        assert [shot.first_frame_source for shot in make_package(edits).shots] == [None] * 4

    @pytest.mark.parametrize("word", ["take", "Take_End", "take end", "", "first_frame"])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({f"{CONTINUING}.first_frame_source": word})

        with pytest.raises(
            PackageError,
            match=re.escape(f"{CONTINUING}.first_frame_source must be one of ['take_end']"),
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("value", [1, True, ["take_end"]])
    def test_a_source_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument, value: object
    ) -> None:
        document = make_document({f"{CONTINUING}.first_frame_source": value})

        with pytest.raises(
            PackageError, match=re.escape(f"{CONTINUING}.first_frame_source must be text")
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", OLDER_MINORS)
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package(
            {f"{CONTINUING}.first_frame_source": "take_end", "contract_version": version}
        )

        assert continuing(package).first_frame_source is FirstFrameSource.TAKE_END

    def test_the_loader_does_not_judge_it(self, make_package: MakePackage) -> None:
        # Both sources at once, or one on the first shot, is the business of PKG-001 and SHT-056.
        package = make_package(
            {"shots[0].first_frame_source": "take_end", "shots[0].first_frame": "frame-1"}
        )

        assert (package.shots[0].first_frame_source, package.shots[0].first_frame) == (
            FirstFrameSource.TAKE_END,
            "frame-1",
        )


class TestThePremiseOfAShot:
    @pytest.mark.parametrize("premise", list(Premise), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, premise: Premise
    ) -> None:
        package = make_package({f"{CONTINUING}.premise": [premise.value]})

        assert continuing(package).premise == (premise,)

    def test_several_are_read_in_the_order_written(self, make_package: MakePackage) -> None:
        package = make_package({f"{CONTINUING}.premise": ["strike_break", "reflection"]})

        assert continuing(package).premise == (Premise.STRIKE_BREAK, Premise.REFLECTION)

    @pytest.mark.parametrize(
        "edits",
        [{}, {f"{CONTINUING}.premise": None}, {f"{CONTINUING}.premise": []}],
        ids=["absent", "null", "empty"],
    )
    def test_a_shot_that_names_none_holds_no_premise_break(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert continuing(make_package(edits)).premise == ()

    def test_a_word_written_twice_is_kept_for_pkg_001_to_report(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({f"{CONTINUING}.premise": ["reflection", "reflection"]})

        assert continuing(package).premise == (Premise.REFLECTION, Premise.REFLECTION)

    @pytest.mark.parametrize("word", ["mirror", "Reflection", "strike break", ""])
    def test_another_word_is_refused_with_its_index_and_the_words_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({f"{CONTINUING}.premise": ["reflection", word]})

        with pytest.raises(
            PackageError,
            match=re.escape(
                f"{CONTINUING}.premise[1] must be one of ['reflection', 'one_becomes_many', "
                f"'strike_break', 'body_part_closeup'], got {word!r}"
            ),
        ):
            read_package(document, SOURCE)

    def test_a_single_word_that_is_no_list_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{CONTINUING}.premise": "reflection"})

        with pytest.raises(
            PackageError, match=re.escape(f"{CONTINUING}.premise must be a list, got text")
        ):
            read_package(document, SOURCE)

    def test_an_item_that_is_no_text_is_refused_with_its_index(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{CONTINUING}.premise": [{"id": "reflection"}]})

        with pytest.raises(PackageError, match=re.escape(f"{CONTINUING}.premise[0] must be text")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", OLDER_MINORS)
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package(
            {f"{CONTINUING}.premise": ["reflection"], "contract_version": version}
        )

        assert continuing(package).premise == (Premise.REFLECTION,)


class TestTheScopeOfATrackedState:
    @pytest.mark.parametrize("scope", list(StateScope), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, scope: StateScope
    ) -> None:
        assert boat_condition(make_package({f"{TRACKED}.scope": scope.value})).scope is scope

    def test_each_state_keeps_the_scope_it_names(self, make_package: MakePackage) -> None:
        package = make_package({f"{TRACKED}.scope": "scene", "shots[3].tracked[0].scope": "film"})

        assert [shot.tracked[0].scope for shot in package.shots[2:]] == [
            StateScope.SCENE,
            StateScope.FILM,
        ]

    @pytest.mark.parametrize("edits", [{}, {f"{TRACKED}.scope": None}], ids=["absent", "null"])
    def test_a_state_that_names_none_leaves_it_to_the_name_of_the_state(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert boat_condition(make_package(edits)).scope is None

    @pytest.mark.parametrize("word", ["shot", "Scene", "global", ""])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({f"{TRACKED}.scope": word})

        with pytest.raises(
            PackageError,
            match=re.escape(f"{TRACKED}.scope must be one of ['scene', 'film'], got {word!r}"),
        ):
            read_package(document, SOURCE)

    def test_a_scope_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({f"{TRACKED}.scope": 1})

        with pytest.raises(PackageError, match=re.escape(f"{TRACKED}.scope must be text")):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", OLDER_MINORS)
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({f"{TRACKED}.scope": "scene", "contract_version": version})

        assert boat_condition(package).scope is StateScope.SCENE


class TestTheMomentOfASyncSound:
    def test_the_second_of_the_event_is_read_with_its_sound(
        self, make_package: MakePackage
    ) -> None:
        shot = continuing(
            make_package({f"{CONTINUING}.audio_content": "sync_sfx", f"{CONTINUING}.event_s": 1.25})
        )

        assert (shot.audio_content, shot.event_s) == (AudioContent.SYNC_SFX, 1.25)

    @pytest.mark.parametrize("edits", [{}, {f"{CONTINUING}.event_s": None}], ids=["absent", "null"])
    def test_a_shot_that_names_none_has_none(self, make_package: MakePackage, edits: Json) -> None:
        assert [shot.event_s for shot in make_package(edits).shots] == [None] * 4

    @pytest.mark.parametrize("value", ["1.5", True, [1.5]])
    def test_a_second_that_is_no_number_is_refused_with_its_place(
        self, make_document: MakeDocument, value: object
    ) -> None:
        document = make_document({f"{CONTINUING}.event_s": value})

        with pytest.raises(PackageError, match=re.escape(f"{CONTINUING}.event_s must be a number")):
            read_package(document, SOURCE)

    def test_the_loader_does_not_judge_it(self, make_package: MakePackage) -> None:
        # A second on a shot without sync sound, or past its take, is the business of SND-016.
        package = make_package({"shots[0].event_s": 99})

        assert (package.shots[0].audio_content, package.shots[0].event_s) == (
            AudioContent.AMBIENCE,
            99,
        )


class TestTheKeyShots:
    @pytest.mark.parametrize("key", list(ShotKey), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, key: ShotKey
    ) -> None:
        assert continuing(make_package({f"{CONTINUING}.key": key.value})).key is key

    def test_one_shot_of_each_key_is_read(self, make_package: MakePackage) -> None:
        package = make_package(
            {"shots[0].key": "opening", "shots[2].key": "turn", "shots[3].key": "ending"}
        )

        assert [shot.key for shot in package.shots] == [
            ShotKey.OPENING,
            None,
            ShotKey.TURN,
            ShotKey.ENDING,
        ]

    @pytest.mark.parametrize("edits", [{}, {f"{CONTINUING}.key": None}], ids=["absent", "null"])
    def test_a_shot_that_names_none_is_no_key_shot(
        self, make_package: MakePackage, edits: Json
    ) -> None:
        assert [shot.key for shot in make_package(edits).shots] == [None] * 4

    @pytest.mark.parametrize("key", list(ShotKey), ids=lambda member: member.value)
    def test_two_shots_of_one_key_are_refused_with_both_places(
        self, make_document: MakeDocument, key: ShotKey
    ) -> None:
        document = make_document({"shots[1].key": key.value, "shots[3].key": key.value})

        with pytest.raises(
            PackageError,
            match=re.escape(
                f"shots[3].key is {key.value}, and so is shots[1].key: a piece has at most one "
                "shot of each key"
            ),
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("word", ["climax", "Opening", "midpoint", ""])
    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument, word: str
    ) -> None:
        document = make_document({f"{CONTINUING}.key": word})

        with pytest.raises(
            PackageError,
            match=re.escape(
                f"{CONTINUING}.key must be one of ['opening', 'turn', 'ending'], got {word!r}"
            ),
        ):
            read_package(document, SOURCE)

    @pytest.mark.parametrize("version", OLDER_MINORS)
    def test_a_package_of_an_older_minor_that_names_one_is_read_as_it_stands(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({f"{CONTINUING}.key": "turn", "contract_version": version})

        assert continuing(package).key is ShotKey.TURN
