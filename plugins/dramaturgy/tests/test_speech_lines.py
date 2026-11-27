"""The voiced lines of a package and the shots they sit in, as the shot checks read them."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from dramakit.package import Package
from dramakit.speech_lines import PlacedShot, ShotIndex, voiced_lines
from speech_docs import Json, line, narration

MakePackage = Callable[..., Package]


class TestVoicedLine:
    def test_the_voice_reads_the_text_made_for_speech(self, make_package: MakePackage) -> None:
        package = make_package(narration(line("[calm] Go home.")))

        (voiced,) = voiced_lines(package)

        assert (voiced.field, voiced.text, voiced.path) == (
            "tts_text",
            "[calm] Go home.",
            "narration[0].tts_text",
        )

    def test_without_it_the_voice_reads_the_plain_text(self, make_package: MakePackage) -> None:
        package = make_package(narration(line("Go home.", plain=True)))

        (voiced,) = voiced_lines(package)

        assert (voiced.field, voiced.text, voiced.path) == (
            "text",
            "Go home.",
            "narration[0].text",
        )

    def test_the_two_texts_may_differ(self, make_package: MakePackage) -> None:
        entry: Json = {**line("1993"), "tts_text": "[dry] nineteen ninety-three"}
        package = make_package(narration(entry))

        (voiced,) = voiced_lines(package)

        assert (voiced.text, voiced.words) == ("[dry] nineteen ninety-three", 2)

    @pytest.mark.parametrize(
        ("text", "words"),
        [
            ("[sighs]", 0),
            ("[calm] Six weeks, one wall.", 4),
            ("Wait -- what?", 2),
        ],
    )
    def test_the_words_are_those_a_voice_says(
        self, make_package: MakePackage, text: str, words: int
    ) -> None:
        package = make_package(narration(line(text)))

        (voiced,) = voiced_lines(package)

        assert voiced.words == words

    @pytest.mark.parametrize(("mode", "lip_sync"), [("voice_over", False), ("lip_sync", True)])
    def test_a_line_is_lip_sync_by_its_delivery_mode(
        self, make_package: MakePackage, mode: str, lip_sync: bool
    ) -> None:
        package = make_package(narration(line("Hi.", mode=mode)))

        (voiced,) = voiced_lines(package)

        assert voiced.is_lip_sync is lip_sync

    def test_the_lines_come_in_package_order_with_their_index(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            narration(
                line("One.", ident="a", shot="s01"),
                line("Two.", ident="b", shot="s02"),
                line("Three.", ident="c", shot="s03"),
            )
        )

        found = voiced_lines(package)

        assert [(v.index, v.line.id) for v in found] == [(0, "a"), (1, "b"), (2, "c")]

    def test_a_package_without_narration_has_no_voiced_lines(
        self, make_package: MakePackage
    ) -> None:
        assert voiced_lines(make_package({"narration": []})) == ()


class TestShotIndex:
    def test_a_line_finds_the_shot_it_names_and_the_place_of_that_shot(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(narration(line("Hi.", shot="s03")))
        (voiced,) = voiced_lines(package)

        placed = ShotIndex(package).of(voiced)

        assert placed is not None
        assert (placed.index, placed.shot.id, placed.path("planned_s")) == (
            2,
            "s03",
            "shots[2].planned_s",
        )

    def test_a_shot_that_the_package_lacks_is_none_and_the_warning_names_both(
        self, make_package: MakePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        package = make_package(narration(line("Hi.", ident="narration_x", shot="s99")))
        (voiced,) = voiced_lines(package)

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_lines"):
            placed = ShotIndex(package).of(voiced)

        assert placed is None
        assert "narration_x" in caplog.text
        assert "s99" in caplog.text

    def test_a_shot_that_is_found_logs_nothing(
        self, make_package: MakePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        package = make_package()
        (voiced,) = voiced_lines(package)

        with caplog.at_level(logging.DEBUG, logger="dramakit.speech_lines"):
            ShotIndex(package).of(voiced)

        assert caplog.text == ""

    def test_when_an_id_is_used_twice_the_first_shot_counts(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[1].id": "s01"})
        (voiced,) = voiced_lines(package)

        placed = ShotIndex(package).of(voiced)

        assert placed is not None
        assert placed.index == 0

    def test_a_shot_is_found_by_its_id_without_a_warning(
        self, make_package: MakePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        index = ShotIndex(make_package())

        with caplog.at_level(logging.DEBUG, logger="dramakit.speech_lines"):
            found = index.named("s02")
            lost = index.named("s99")

        assert found is not None
        assert (found.index, found.shot.id) == (1, "s02")
        assert lost is None
        assert caplog.text == ""

    def test_a_placed_shot_names_any_field(self, make_package: MakePackage) -> None:
        shot = make_package().shots[1]

        assert PlacedShot(1, shot).path("characters") == "shots[1].characters"


class TestLinesSittingInShots:
    def test_each_line_comes_with_its_shot_in_the_order_given(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            narration(
                line("One.", ident="a", shot="s03"),
                line("Two.", ident="b", shot="s01"),
            )
        )

        found = ShotIndex(package).sitting(voiced_lines(package))

        assert [(voiced.line.id, placed.shot.id) for voiced, placed in found] == [
            ("a", "s03"),
            ("b", "s01"),
        ]

    def test_a_line_whose_shot_is_missing_is_left_out_with_a_warning(
        self, make_package: MakePackage, caplog: pytest.LogCaptureFixture
    ) -> None:
        package = make_package(
            narration(
                line("One.", ident="a", shot="s01"),
                line("Two.", ident="lost", shot="s99"),
                line("Three.", ident="c", shot="s02"),
            )
        )

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_lines"):
            found = ShotIndex(package).sitting(voiced_lines(package))

        assert [voiced.line.id for voiced, _ in found] == ["a", "c"]
        assert "lost" in caplog.text

    def test_only_the_lines_given_are_looked_at(self, make_package: MakePackage) -> None:
        package = make_package(
            narration(
                line("One.", ident="a", shot="s01"),
                line("Two.", ident="b", shot="s02", mode="lip_sync"),
            )
        )
        lip_sync = [voiced for voiced in voiced_lines(package) if voiced.is_lip_sync]

        found = ShotIndex(package).sitting(lip_sync)

        assert [voiced.line.id for voiced, _ in found] == ["b"]

    def test_no_lines_sit_nowhere(self, make_package: MakePackage) -> None:
        assert ShotIndex(make_package()).sitting([]) == []
