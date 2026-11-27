"""What the vocabulary checks share: the texts a shot says of itself, and the ids it shows."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.package import Package
from dramakit.shot_list import ListedShot
from dramakit.vocab_shared import ShotText, prompt_texts, shot_texts, shown_as
from look_docs import LOOKS

MakePackage = Callable[..., Package]


class TestShownAs:
    def test_a_character_is_shown_by_its_own_id_when_its_shot_names_no_look(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(LOOKS)

        assert shown_as(package, package.shots[1], "fisherman") == ("fisherman",)

    def test_a_character_is_shown_by_its_id_and_that_of_the_look_the_shot_names(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({**LOOKS, "shots[1].looks": ["fisherman-town"]})

        assert shown_as(package, package.shots[1], "fisherman") == ("fisherman", "fisherman-town")

    def test_the_look_of_another_character_is_not_its_own(self, make_package: MakePackage) -> None:
        package = make_package({**LOOKS, "shots[1].looks": ["fisherman-town"]})

        assert shown_as(package, package.shots[1], "narrator") == ("narrator",)

    def test_a_character_the_package_lacks_is_shown_by_its_id_alone(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({**LOOKS, "shots[1].looks": ["fisherman-town"]})

        assert shown_as(package, package.shots[1], "ghost") == ("ghost",)


class TestPromptTexts:
    def test_the_action_and_the_two_states_are_what_the_prompt_says_and_no_beat_is(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {
                "shots[1].action": "Acts.",
                "shots[1].start_state": "Starts.",
                "shots[1].end_state": "Ends.",
                "shots[1].causal_beats": ["First."],
            }
        )

        assert prompt_texts(ListedShot(1, package.shots[1])) == [
            ShotText("shots[1].action", "Acts."),
            ShotText("shots[1].start_state", "Starts."),
            ShotText("shots[1].end_state", "Ends."),
        ]

    def test_a_field_that_is_not_written_or_only_spaces_is_left_out(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[1].action": None, "shots[1].start_state": "  "})

        assert [text.path for text in prompt_texts(ListedShot(1, package.shots[1]))] == [
            "shots[1].end_state"
        ]


class TestShotTexts:
    def test_the_action_the_two_states_and_the_beats_come_in_that_order_with_their_paths(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {
                "shots[1].action": "Acts.",
                "shots[1].start_state": "Starts.",
                "shots[1].end_state": "Ends.",
                "shots[1].causal_beats": ["First.", "Second."],
            }
        )

        assert shot_texts(ListedShot(1, package.shots[1])) == [
            ShotText("shots[1].action", "Acts."),
            ShotText("shots[1].start_state", "Starts."),
            ShotText("shots[1].end_state", "Ends."),
            ShotText("shots[1].causal_beats[0]", "First."),
            ShotText("shots[1].causal_beats[1]", "Second."),
        ]

    def test_a_field_that_is_not_written_or_only_spaces_is_left_out_and_the_beat_keeps_its_place(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {
                "shots[1].action": None,
                "shots[1].start_state": "  ",
                "shots[1].end_state": "Ends.",
                "shots[1].causal_beats": [" ", "Second."],
            }
        )

        assert shot_texts(ListedShot(1, package.shots[1])) == [
            ShotText("shots[1].end_state", "Ends."),
            ShotText("shots[1].causal_beats[1]", "Second."),
        ]

    def test_the_camera_note_is_no_part_of_what_the_shot_says_about_itself(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert [text.path for text in shot_texts(ListedShot(0, package.shots[0]))] == [
            "shots[0].action",
            "shots[0].start_state",
            "shots[0].end_state",
            "shots[0].causal_beats[0]",
        ]
