"""SCR-004: what the camera check finds in action lines, and what it leaves to the scene."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import FixKind
from dramakit.fountain import DEFAULT_SOURCE, Element, Kind, Script
from dramakit.fountain_camera import FIX, camera_words
from dramakit.fountain_parser import parse

MakeScript = Callable[..., Script]

PREFIX = "An action line gives a camera direction: "
APOSTROPHE = "\N{RIGHT SINGLE QUOTATION MARK}"

# Terms of the trade that mean the camera wherever they stand in an action line, in any case.
TRADE_TERMS = [
    "extreme close-up",
    "extreme closeup",
    "extreme wide shot",
    "wide shot",
    "medium shot",
    "medium close-up",
    "close-up",
    "closeup",
    "two-shot",
    "two shot",
    "establishing shot",
    "insert shot",
    "reaction shot",
    "over-the-shoulder shot",
    "over the shoulder shot",
    "tracking shot",
    "dolly shot",
    "crane shot",
    "aerial shot",
    "drone shot",
    "overhead shot",
    "pov shot",
    "handheld camera",
    "handheld shot",
    "dutch angle",
    "rack focus",
    "pull focus",
    "shallow focus",
    "deep focus",
    "depth of field",
    "wide-angle lens",
    "wide angle lens",
    "telephoto lens",
    "long lens",
    "fisheye lens",
    "anamorphic",
    "slow motion",
    "slow-motion",
    "time-lapse",
    "time lapse",
    "timelapse",
    "freeze frame",
    "split screen",
    "smash cut",
    "jump cut",
    "match cut",
    "whip pan",
    "slow pan",
    "quick pan",
    "crash zoom",
    "slow zoom",
    "dolly zoom",
    "push-in",
]
CAMERA_ACTS = [
    "pans",
    "tilts",
    "pushes",
    "pulls",
    "tracks",
    "follows",
    "moves",
    "dollies",
    "cranes",
    "zooms",
    "holds",
    "lingers",
    "circles",
    "orbits",
    "drifts",
    "rises",
    "descends",
    "reveals",
    "cuts",
    "stays",
    "focuses",
    "glides",
    "sweeps",
    "retreats",
    "approaches",
    "peers",
    "finds",
]
WE_VERBS = [
    "see",
    "watch",
    "follow",
    "cut",
    "pull",
    "push",
    "move",
    "pan",
    "stay",
    "focus",
    "notice",
    "observe",
    "view",
]
# Directions that a screenplay shouts; the same words in lower case are the scene's own.
SHOUTED = [
    "ANGLE ON",
    "CLOSE ON",
    "CLOSE UP",
    "WIDE ON",
    "TIGHT ON",
    "PAN TO",
    "PAN ACROSS",
    "PAN UP",
    "PAN DOWN",
    "PAN LEFT",
    "PAN RIGHT",
    "TILT UP",
    "TILT DOWN",
    "TRACK WITH",
    "TRACK IN",
    "ZOOM IN",
    "ZOOM OUT",
    "PUSH IN",
    "PULL BACK",
    "PULL OUT",
    "DOLLY IN",
    "DOLLY OUT",
    "CRANE UP",
    "CRANE DOWN",
    "CUT TO",
    "DISSOLVE TO",
    "FADE IN",
    "FADE OUT",
    "FADE TO",
    "INTERCUT",
    "POV",
    "ECU",
    "MCU",
    "OTS",
]


def said(*terms: str) -> str:
    return PREFIX + ", ".join(f'"{term}"' for term in terms)


def messages(text: str) -> list[str]:
    return [issue.message for issue in camera_words(parse(text))]


class TestTradeTerms:
    @pytest.mark.parametrize("term", TRADE_TERMS)
    def test_a_term_of_the_trade_is_found_as_written(self, term: str) -> None:
        assert messages(f"Mara studies the {term} on the wall.") == [said(term)]

    @pytest.mark.parametrize("term", ["Wide Shot", "WIDE SHOT", "wIdE sHoT", "Slow-Motion"])
    def test_case_makes_no_difference(self, term: str) -> None:
        assert messages(f"Mara studies the {term} on the wall.") == [said(term)]

    @pytest.mark.parametrize(
        ("row", "term"),
        [
            ("Mara studies the wide  shot on the wall.", "wide shot"),
            ("Mara studies the wide\tshot on the wall.", "wide shot"),
            ("*Mara* studies the _wide shot_ on the wall.", "wide shot"),
            ("Mara studies the **WIDE SHOT** on the wall.", "WIDE SHOT"),
        ],
    )
    def test_spacing_and_emphasis_do_not_hide_a_term(self, row: str, term: str) -> None:
        assert messages(row) == [said(term)]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara studies the wideshot on the wall.",
            "Mara studies the widest shot on the wall.",
            "Mara studies the closeups on the wall.",
            "Mara studies the anamorphics on the wall.",
            "Mara studies the supercloseup on the wall.",
            "Mara studies the microanamorphic on the wall.",
        ],
    )
    def test_a_term_inside_a_longer_word_is_not_found(self, row: str) -> None:
        assert messages(row) == []


class TestCameraActs:
    @pytest.mark.parametrize("act", CAMERA_ACTS)
    def test_the_camera_does_something(self, act: str) -> None:
        assert messages(f"The camera {act} on Joe.") == [said(f"camera {act}")]

    @pytest.mark.parametrize(
        ("row", "term"),
        [
            ("Camera follows Mara.", "Camera follows"),
            ("The camera follows Mara.", "camera follows"),
            ("Mara waits. Camera follows her.", "Camera follows"),
            ("Mara waits! Camera follows her.", "Camera follows"),
            ("Mara waits? Camera follows her.", "Camera follows"),
            ("Then: camera follows her.", "camera follows"),
            ("Mara waits. THE CAMERA FOLLOWS her.", "CAMERA FOLLOWS"),
        ],
    )
    def test_it_is_the_camera_of_the_film_when_it_starts_a_sentence_or_follows_the(
        self, row: str, term: str
    ) -> None:
        assert messages(row) == [said(term)]

    @pytest.mark.parametrize(
        "row",
        [
            "Joe's camera follows the gull.",
            "A security camera stays on the door.",
            "A camera pans slowly over the town.",
            "Mara waits. A camera holds on her.",
            "She aims the camera at Joe and holds still.",
            "The old camera sits on the shelf.",
            "The camera in her hands finds the gull.",
        ],
    )
    def test_a_camera_in_the_scene_is_left_alone(self, row: str) -> None:
        assert messages(row) == []

    @pytest.mark.parametrize("phrase", ["angle", "shot", "move", "movement"])
    def test_a_camera_angle_shot_or_move_is_named(self, phrase: str) -> None:
        assert messages(f"Mara waits. A strange camera {phrase} follows.") == [
            said(f"camera {phrase}")
        ]


class TestWe:
    @pytest.mark.parametrize("verb", WE_VERBS)
    def test_we_do_what_only_a_viewer_does(self, verb: str) -> None:
        assert messages(f"Then we {verb} Mara.") == [said(f"we {verb}")]

    def test_a_sentence_may_begin_with_we(self) -> None:
        assert messages("We see the pier.") == [said("We see")]

    @pytest.mark.parametrize(
        "row", ["We hear the radio.", "We were here first.", "Mara and Joe see the pier."]
    )
    def test_we_and_other_verbs_are_the_scene_s_own(self, row: str) -> None:
        assert messages(row) == []


class TestPhrases:
    @pytest.mark.parametrize(
        ("row", "term"),
        [
            ("A high-angle shot of the pier.", "high-angle shot"),
            ("A low angle view of the pier.", "low angle view"),
            ("A High-Angle Camera looks down.", "High-Angle Camera"),
            ("A low-angle shot of the pier.", "low-angle shot"),
            ("A bird's-eye view of the pier.", "bird's-eye view"),
            ("A bird's eye view of the pier.", "bird's eye view"),
            ("A birds-eye view of the pier.", "birds-eye view"),
            ("A birds eye view of the pier.", "birds eye view"),
            ("A bird-eye view of the pier.", "bird-eye view"),
            (f"A bird{APOSTROPHE}s-eye view of the pier.", f"bird{APOSTROPHE}s-eye view"),
            ("Mara waits in a close up on her hands.", "close up on"),
            ("Mara waits in a close up of her hands.", "close up of"),
            ("It pulls back to reveal the pier.", "pulls back to reveal"),
            ("It pull back to reveal the pier.", "pull back to reveal"),
            ("It is pulling back to reveal the pier.", "pulling back to reveal"),
            ("Joe enters the frame.", "enters the frame"),
            ("Joe enters frame.", "enters frame"),
            ("Joe exits the frame.", "exits the frame"),
            ("Joe leaves the frame.", "leaves the frame"),
            ("Joe crosses the frame.", "crosses the frame"),
            ("Joe fills the frame.", "fills the frame"),
            ("Joe and Mara enter the frame.", "enter the frame"),
            ("Joe and Mara exit the frame.", "exit the frame"),
            ("Joe and Mara leave the frame.", "leave the frame"),
            ("Joe and Mara cross the frame.", "cross the frame"),
            ("Two shapes fill the frame.", "fill the frame"),
            ("Joe walks into frame.", "into frame"),
            ("Joe walks out of frame.", "out of frame"),
        ],
    )
    def test_a_phrase_that_places_or_moves_the_view_is_found(self, row: str, term: str) -> None:
        assert messages(row) == [said(term)]

    @pytest.mark.parametrize(
        "row",
        [
            "Low-angle sunlight crosses the pier.",
            "The low angle of the winter sun lights the pier.",
            "A high angle of attack for the gull.",
            "She stands close up against the glass.",
            "She pulls back the curtain to reveal the pier.",
            "He puts the photo into the frame.",
            "The bird's nest sits above the eye of the storm.",
            "The frame of the door is wet.",
        ],
    )
    def test_the_same_words_in_another_sense_are_left_alone(self, row: str) -> None:
        assert messages(row) == []


class TestShoutedDirections:
    @pytest.mark.parametrize("term", SHOUTED)
    def test_a_direction_in_capitals_is_found(self, term: str) -> None:
        assert messages(f"Mara waits. {term} the wall.") == [said(term)]

    @pytest.mark.parametrize("term", SHOUTED)
    def test_the_same_words_in_lower_case_are_the_scene_s_own(self, term: str) -> None:
        assert messages(f"Mara waits. {term.lower()} the wall.") == []

    @pytest.mark.parametrize(
        "row",
        [
            "She puts the pan down.",
            "Her head tilts up and she smiles.",
            "He pushes in the lever.",
            "The kid zooms in on the photo.",
            "They cut to the chase.",
            "Dolly in the kitchen stirs the pot.",
            "She pulls back the curtain.",
            "The track runs past the pier.",
            "A gull circles in the orbit of the storm.",
            "Mara fades out of the crowd.",
        ],
    )
    def test_everyday_use_of_the_verbs_is_left_alone(self, row: str) -> None:
        assert messages(row) == []

    @pytest.mark.parametrize("row", ["SPAN TOWER", "CUT TOWN", "COVE", "PANTO", "FADE INTO"])
    def test_capitals_inside_a_longer_word_are_not_a_direction(self, row: str) -> None:
        assert messages(f"Mara waits. {row} the wall.") == []


class TestWhatIsLeftAlone:
    def test_a_quotation_is_speech_or_a_sign_and_not_a_direction(self) -> None:
        assert messages('A sign reads "CLOSE UP" and Joe says "we see".') == []

    def test_a_transition_a_heading_and_a_speaker_are_not_action(self) -> None:
        text = (
            "INT. CLOSE-UP LAB - DAY\n\nMara waits.\n\nMARA\nWe see the pier.\n\n"
            "CUT TO:\n\n> FADE OUT. <\n\n~We see the pier"
        )

        assert messages(text) == []

    def test_a_plain_scene_has_nothing_to_report(self) -> None:
        assert messages("Mist lies on flat water. Mara coils a wet rope on the pier.") == []


class TestIssues:
    def test_an_issue_places_the_row_and_gives_the_fix(self) -> None:
        script = parse("Mara waits.\n\nWIDE SHOT of the pier.", "pier.fountain")

        [issue] = camera_words(script)

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "pier.fountain:3",
            said("WIDE SHOT"),
            "pier.fountain: an action line names no shot, move or lens",
            FixKind.CREATIVE,
            FIX,
        )

    def test_each_row_of_a_paragraph_is_its_own_issue(self) -> None:
        text = "WIDE SHOT of the pier.\nMara waits.\nWe see her hands."

        assert [(i.path, i.message) for i in camera_words(parse(text))] == [
            (f"{DEFAULT_SOURCE}:1", said("WIDE SHOT")),
            (f"{DEFAULT_SOURCE}:3", said("We see")),
        ]

    def test_a_row_names_its_terms_once_each_in_order(self) -> None:
        row = "WIDE SHOT. We see Mara. Wide shot. The camera pans. We see Joe."

        assert messages(row) == [said("WIDE SHOT", "We see", "camera pans")]

    def test_a_dense_row_names_four_terms_and_counts_the_rest(self) -> None:
        row = "WIDE SHOT, close-up, slow motion, split screen, jump cut and match cut."

        assert messages(row) == [
            PREFIX + '"WIDE SHOT", "close-up", "slow motion", "split screen" and 2 more'
        ]

    def test_a_script_made_by_code_is_placed_by_its_file_alone(
        self, make_script: MakeScript
    ) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "WIDE SHOT of the pier."),))

        assert [i.path for i in camera_words(script)] == [DEFAULT_SOURCE]

    def test_an_empty_script_has_no_issue(self) -> None:
        assert camera_words(Script()) == []


class TestHostileText:
    @pytest.mark.parametrize(
        "row",
        [
            "the camera " * 20_000,
            "camera " + "x" * 100_000,
            "we " * 50_000,
            "close up " * 20_000,
            "pull back to reveal " * 5_000,
            "bird's " * 20_000,
            "high " * 50_000 + "angle",
            "enters " * 20_000,
            "A" * 100_000,
            " " * 100_000 + "x",
            "WIDE SHOT " * 10_000,
        ],
    )
    def test_a_long_row_is_read_in_reasonable_time(self, row: str) -> None:
        assert all(isinstance(i.message, str) for i in camera_words(parse(f"Mara waits. {row}")))

    @pytest.mark.parametrize("seed", range(100))
    def test_scripts_of_odd_lines_never_crash_the_check(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        script = parse(odd_text(seed))

        assert all(i.path.startswith(script.source) for i in camera_words(script))
