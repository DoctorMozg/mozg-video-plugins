"""The 0.16 fields of a package read into the model: the inserts a brief asks for, the views of a
place, the positions of subjects, and the hits of a song."""

from __future__ import annotations

import re

import pytest
from document_edits import Json
from dramakit.errors import PackageError
from dramakit.package import Package, Position, Shot, Song
from dramakit.package_loader import read_package
from dramakit.package_terms import CameraSide, Inserts
from dramakit.place_view import PlaceAngle, PlaceSize, PlaceView
from fixtures_package import MakeDocument, MakePackage, PackageErrors

SOURCE = "the harbour package"
VIEW = {"side": "b", "size": "wide", "angle": "eye", "faces": "the pier end"}
WITH_VIEW = {"assets[0].place_view": VIEW}
BOOTH = [{"id": "fisherman", "at": "inside the boat", "by": "boat"}]


def shot_of(package: Package, shot_id: str) -> Shot:
    return next(shot for shot in package.shots if shot.id == shot_id)


def song_of(package: Package) -> Song:
    song = package.brief.song
    assert song is not None
    return song


class TestTheInsertsOfTheBrief:
    def test_a_brief_that_says_nothing_asks_for_key_moments(
        self, make_package: MakePackage
    ) -> None:
        brief = make_package({"brief.inserts": None}).brief

        assert brief.inserts is Inserts.KEY_MOMENTS

    @pytest.mark.parametrize("inserts", list(Inserts), ids=lambda member: member.value)
    def test_every_word_the_contract_lists_is_read_as_its_member(
        self, make_package: MakePackage, inserts: Inserts
    ) -> None:
        assert make_package({"brief.inserts": inserts.value}).brief.inserts is inserts

    @pytest.mark.parametrize("version", ["0.1.0", "0.15.0"])
    def test_a_package_of_an_older_minor_asks_for_key_moments(
        self, make_package: MakePackage, version: str
    ) -> None:
        package = make_package({"contract_version": version, "brief.inserts": None})

        assert package.brief.inserts is Inserts.KEY_MOMENTS

    def test_another_word_is_refused_with_its_place_and_the_words_there_are(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"brief.inserts": "many"})

        with pytest.raises(PackageError) as refusal:
            read_package(document, SOURCE)

        assert "brief.inserts must be one of ['none', 'key_moments', 'dense'], got 'many'" in str(
            refusal.value
        )


class TestTheViewOfAPlace:
    def test_a_view_is_read_with_its_side_size_angle_and_target(
        self, make_package: MakePackage
    ) -> None:
        asset = make_package(WITH_VIEW).assets[0]

        assert asset.place_view == PlaceView(
            side=CameraSide.B, size=PlaceSize.WIDE, angle=PlaceAngle.EYE, faces="the pier end"
        )

    def test_a_view_may_say_its_own_light(self, make_package: MakePackage) -> None:
        lit = make_package({"assets[0].place_view": {**VIEW, "light": "flat daylight"}})
        bare = make_package(WITH_VIEW)

        views = [lit.assets[0].place_view, bare.assets[0].place_view]
        assert [each.light for each in views if each is not None] == ["flat daylight", None]

    def test_a_light_that_is_no_text_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"assets[0].place_view": {**VIEW, "light": 3}})

        with pytest.raises(PackageError, match=re.escape("assets[0].place_view.light must be")):
            read_package(document, SOURCE)

    def test_an_asset_without_one_has_none(self, make_package: MakePackage) -> None:
        assert {asset.place_view for asset in make_package().assets} == {None}

    @pytest.mark.parametrize(
        ("member", "value"),
        [("side", "c"), ("size", "huge"), ("angle", "dutch"), ("faces", 3)],
    )
    def test_a_member_outside_the_contract_is_refused_with_its_place(
        self, make_document: MakeDocument, member: str, value: object
    ) -> None:
        document = make_document({"assets[0].place_view": {**VIEW, member: value}})

        with pytest.raises(PackageError, match=re.escape(f"assets[0].place_view.{member} must be")):
            read_package(document, SOURCE)

    def test_a_view_missing_its_target_is_refused(self, make_document: MakeDocument) -> None:
        bare = {name: value for name, value in VIEW.items() if name != "faces"}
        document = make_document({"assets[0].place_view": bare})

        with pytest.raises(PackageError, match=re.escape("assets[0].place_view.faces is missing")):
            read_package(document, SOURCE)

    def test_a_shot_names_the_view_it_is_staged_from(self, make_package: MakePackage) -> None:
        package = make_package({"shots[3].place_view": "harbour-plate"})

        assert shot_of(package, "s04").place_view == "harbour-plate"
        assert shot_of(package, "s01").place_view is None


class TestThePositionsOfASubject:
    def test_a_position_is_read_with_its_holder(self, make_package: MakePackage) -> None:
        package = make_package({"shots[2].positions": BOOTH})

        assert shot_of(package, "s03").positions == (
            Position(id="fisherman", at="inside the boat", by="boat"),
        )

    def test_a_position_that_clears_says_so(self, make_package: MakePackage) -> None:
        cleared = [{"id": "fisherman", "at": "on the pier", "by": "boat", "clears": True}]

        position = shot_of(make_package({"shots[2].positions": cleared}), "s03").positions[0]

        assert position.clears is True

    def test_a_position_that_does_not_say_clears_keeps_the_subject(
        self, make_package: MakePackage
    ) -> None:
        assert (
            shot_of(make_package({"shots[2].positions": BOOTH}), "s03").positions[0].clears is False
        )

    def test_a_shot_without_positions_has_none(self, make_package: MakePackage) -> None:
        assert [shot.positions for shot in make_package().shots[2:]] == [(), ()]

    def test_a_position_without_its_words_is_refused_with_its_place(
        self, make_document: MakeDocument
    ) -> None:
        document = make_document({"shots[2].positions": [{"id": "fisherman"}]})

        with pytest.raises(PackageError, match=re.escape("shots[2].positions[0].at is missing")):
            read_package(document, SOURCE)


SONG_WITH_BARS: Json = {"file": "song.wav", "length_s": 60, "downbeats_s": [0.5, 2.5, 4.5, 6.5]}


class TestTheHitsOfASong:
    def test_hits_are_read_in_order(self, make_package: MakePackage) -> None:
        song = {**SONG_WITH_BARS, "hits_s": [2.5, 6.5]}

        assert song_of(make_package({"brief.song": song})).hits_s == (2.5, 6.5)

    def test_a_song_without_hits_has_none(self, make_package: MakePackage) -> None:
        assert song_of(make_package({"brief.song": SONG_WITH_BARS})).hits_s == ()

    def test_hits_that_do_not_rise_are_refused_with_their_place(
        self, make_document: MakeDocument
    ) -> None:
        song = {**SONG_WITH_BARS, "hits_s": [6.5, 2.5]}

        with pytest.raises(PackageError) as refusal:
            read_package(make_document({"brief.song": song}), SOURCE)

        assert (
            "brief.song.hits_s[1] must be after brief.song.hits_s[0] 6.5, got 2.5: the hits rise"
            in str(refusal.value)
        )


class TestTheSchemaOfThe016Fields:
    def test_the_fields_fit_when_they_are_whole(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document(
            {**WITH_VIEW, "shots[2].positions": BOOTH, "brief.inserts": "dense"}
        )

        assert package_errors(document) == []

    def test_a_view_needs_the_place_it_shows(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document(WITH_VIEW)
        del document["assets"][0]["subject_id"]

        assert package_errors(document) == ["assets/0:required"]

    def test_a_view_of_a_place_is_no_face_view(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document({**WITH_VIEW, "assets[0].view": "front"})

        assert package_errors(document) == ["assets/0:not"]

    def test_a_position_knows_only_its_four_members(
        self, make_document: MakeDocument, package_errors: PackageErrors
    ) -> None:
        document = make_document({"shots[2].positions": [{**BOOTH[0], "inside": True}]})

        assert package_errors(document) == ["shots/2/positions/0:additionalProperties"]
