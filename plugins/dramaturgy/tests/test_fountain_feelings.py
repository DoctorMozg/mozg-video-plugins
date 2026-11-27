"""SCR-003: what the inner-state check finds in action lines, and what it leaves to the scene."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import FixKind
from dramakit.fountain import DEFAULT_SOURCE, Element, Kind, Script
from dramakit.fountain_feelings import FIX, inner_states
from dramakit.fountain_parser import parse

MakeScript = Callable[..., Script]

PREFIX = "An action line names an inner state: "

MIND_VERBS = [
    "thinks",
    "wonders",
    "realizes",
    "realises",
    "remembers",
    "recalls",
    "knows",
    "believes",
    "suspects",
    "imagines",
    "understands",
    "decides",
    "assumes",
    "regrets",
    "resents",
    "yearns",
    "longs",
    "doubts",
    "wants",
    "hopes",
    "fears",
    "wishes",
]
PROGRESSIVE = [
    "is thinking",
    "is wondering",
    "is remembering",
    "is realizing",
    "is realising",
    "is imagining",
    "is hoping",
    "is fearing",
    "is worrying",
    "are thinking",
    "was thinking",
    "were thinking",
]
LINKING_VERBS = [
    "feel",
    "feels",
    "feeling",
    "seem",
    "seems",
    "look",
    "looks",
    "sound",
    "sounds",
    "appear",
    "appears",
    "is",
    "are",
    "was",
    "were",
    "become",
    "becomes",
    "turn",
    "turns",
    "grow",
    "grows",
    "get",
    "gets",
    "stay",
    "stays",
    "remain",
    "remains",
]
INTENSIFIERS = [
    "very",
    "so",
    "too",
    "quite",
    "rather",
    "really",
    "still",
    "just",
    "almost",
    "a little",
    "a bit",
    "slightly",
    "visibly",
    "deeply",
    "extremely",
    "clearly",
    "completely",
    "utterly",
    "obviously",
]
ADJECTIVES = [
    "sad",
    "happy",
    "angry",
    "afraid",
    "scared",
    "frightened",
    "terrified",
    "nervous",
    "anxious",
    "worried",
    "guilty",
    "ashamed",
    "embarrassed",
    "jealous",
    "lonely",
    "relieved",
    "proud",
    "hopeful",
    "hopeless",
    "confused",
    "uneasy",
    "upset",
    "furious",
    "excited",
    "bored",
    "heartbroken",
    "devastated",
    "miserable",
    "grateful",
    "resentful",
    "depressed",
    "delighted",
    "disappointed",
    "disgusted",
    "horrified",
    "irritated",
    "annoyed",
    "panicked",
    "overwhelmed",
    "conflicted",
    "nostalgic",
    "wistful",
    "sorry",
    "glad",
    "shy",
    "suspicious",
]
ADVERBS = [
    "sadly",
    "angrily",
    "nervously",
    "anxiously",
    "happily",
    "proudly",
    "guiltily",
    "jealously",
    "wistfully",
    "resentfully",
    "fearfully",
    "miserably",
    "lovingly",
    "joyfully",
    "gloomily",
    "sullenly",
    "uneasily",
    "sheepishly",
    "longingly",
]
NOUNS = [
    "guilt",
    "shame",
    "grief",
    "sorrow",
    "sadness",
    "happiness",
    "anger",
    "rage",
    "fury",
    "fear",
    "terror",
    "dread",
    "anxiety",
    "worry",
    "relief",
    "pride",
    "jealousy",
    "envy",
    "loneliness",
    "despair",
    "hopelessness",
    "regret",
    "longing",
    "nostalgia",
    "hatred",
    "disgust",
    "embarrassment",
    "confusion",
    "suspicion",
    "excitement",
    "boredom",
    "contempt",
    "resentment",
    "bitterness",
    "joy",
]
PREPOSITIONS = ["of", "with", "in", "from", "by"]
DETERMINERS = ["a", "an", "the", "his", "her", "their", "its"]
FEELING_WORDS = ["emotion", "emotions", "emotional", "emotionally", "feelings"]


def said(*terms: str) -> str:
    return PREFIX + ", ".join(f'"{term}"' for term in terms)


def messages(text: str) -> list[str]:
    return [issue.message for issue in inner_states(parse(text))]


class TestMindVerbs:
    @pytest.mark.parametrize("verb", MIND_VERBS)
    def test_a_verb_of_the_mind_is_found(self, verb: str) -> None:
        assert messages(f"Mara {verb} the answer.") == [said(verb)]

    @pytest.mark.parametrize("phrase", PROGRESSIVE)
    def test_the_progressive_form_is_found_whole(self, phrase: str) -> None:
        assert messages(f"Mara {phrase} about it.") == [said(phrase)]

    @pytest.mark.parametrize("verb", ["Thinks", "WONDERS", "Is Thinking"])
    def test_case_makes_no_difference(self, verb: str) -> None:
        assert messages(f"Mara {verb} about it.") == [said(verb)]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara thinkers at the bench.",
            "Mara rethinks the plan.",
            "The Knowsley road runs to the pier.",
            "The Hopeswell pier is wet.",
            "Mara is thinkingly slow.",
            "Mara thought about it.",
            "Mara and Joe think about it.",
            "Mara is not thinking.",
        ],
    )
    def test_a_word_that_only_looks_like_a_verb_of_the_mind_is_left_alone(self, row: str) -> None:
        assert messages(row) == []


class TestNamedFeelings:
    @pytest.mark.parametrize("verb", LINKING_VERBS)
    def test_a_feeling_attached_to_someone_by_a_linking_verb_is_found(self, verb: str) -> None:
        assert messages(f"Mara {verb} sad.") == [said(f"{verb} sad")]

    @pytest.mark.parametrize("adjective", ADJECTIVES)
    def test_an_adjective_of_feeling_is_found(self, adjective: str) -> None:
        assert messages(f"Mara is {adjective}.") == [said(f"is {adjective}")]

    @pytest.mark.parametrize("word", INTENSIFIERS)
    def test_an_intensifier_between_is_part_of_the_find(self, word: str) -> None:
        assert messages(f"Mara feels {word} sad.") == [said(f"feels {word} sad")]

    @pytest.mark.parametrize("adverb", ADVERBS)
    def test_an_adverb_of_feeling_is_found(self, adverb: str) -> None:
        assert messages(f"Mara waits {adverb}.") == [said(adverb)]

    @pytest.mark.parametrize("word", FEELING_WORDS)
    def test_the_word_for_feeling_itself_is_found(self, word: str) -> None:
        assert messages(f"An {word} goodbye.") == [said(word)]

    @pytest.mark.parametrize("row", ["Mara FEELS VERY SAD.", "Mara Is Angry.", "Mara waits SADLY."])
    def test_case_makes_no_difference_for_a_feeling(self, row: str) -> None:
        assert len(messages(row)) == 1

    @pytest.mark.parametrize(
        "row",
        [
            "Mara feels the cold.",
            "Mara looks up at the sky.",
            "Mara is calm.",
            "Mara is tired.",
            "Mara is curious.",
            "Mara is tense.",
            "Mara is lost.",
            "Mara is hurt.",
            "Mara is mad.",
            "Mara is content.",
            "Mara is bitter.",
            "Mara is sadder than Joe.",
            "Mara isn't sad.",
            "A sad smile crosses her face.",
            "An angry red mark spreads on his arm.",
            "Mara emotes.",
            "Mara has no feeling in her hands.",
        ],
    )
    def test_a_state_of_the_body_or_a_look_is_left_alone(self, row: str) -> None:
        assert messages(row) == []


class TestFeelingsAfterAPreposition:
    @pytest.mark.parametrize("noun", NOUNS)
    def test_a_noun_of_feeling_after_a_preposition_is_found(self, noun: str) -> None:
        assert messages(f"Mara stares with {noun}.") == [said(f"with {noun}")]

    @pytest.mark.parametrize("preposition", PREPOSITIONS)
    def test_each_preposition_counts(self, preposition: str) -> None:
        assert messages(f"Mara stares {preposition} grief.") == [said(f"{preposition} grief")]

    @pytest.mark.parametrize("determiner", DETERMINERS)
    def test_a_determiner_between_is_part_of_the_find(self, determiner: str) -> None:
        assert messages(f"Mara stares with {determiner} sorrow.") == [
            said(f"with {determiner} sorrow")
        ]

    @pytest.mark.parametrize("determiner", DETERMINERS)
    def test_a_determiner_and_an_adjective_between_are_part_of_the_find(
        self, determiner: str
    ) -> None:
        assert messages(f"Mara stares with {determiner} quiet sorrow.") == [
            said(f"with {determiner} quiet sorrow")
        ]

    @pytest.mark.parametrize(
        ("row", "term"),
        [
            ("Mara stares in a quiet rage.", "in a quiet rage"),
            ("Mara stares in quiet rage.", "in quiet rage"),
            ("Mara stares With joy.", "With joy"),
            ("Mara stares IN despair.", "IN despair"),
            ("Mara stares of her sorrow.", "of her sorrow"),
            ("Mara stares of HER sorrow.", "of HER sorrow"),
        ],
    )
    def test_an_adjective_may_stand_before_the_noun_and_case_of_the_preposition_is_free(
        self, row: str, term: str
    ) -> None:
        assert messages(row) == [said(term)]

    @pytest.mark.parametrize(
        "row",
        [
            "Mara sits with Joy.",
            "Mara sits with Joy by the door.",
            "Mara sits near joy.",
            "Her grief grows.",
            "Mara hides her anger.",
            "Mara sits with joyful friends.",
            "Mara sits with joys and cares.",
            "Mara sits with a lot of old rope.",
            "Mara sits in the fearful dark.",
        ],
    )
    def test_a_name_or_a_noun_without_a_preposition_is_left_alone(self, row: str) -> None:
        assert messages(row) == []


class TestWhatIsLeftAlone:
    def test_what_is_said_in_quotes_is_not_the_narrator_s_naming(self) -> None:
        assert messages('Joe says "I feel sad" and "I think so".') == []

    def test_a_note_on_delivery_and_dialogue_are_not_action(self) -> None:
        text = (
            "INT. SAD HOUSE - DAY\n\nMara waits.\n\nMARA\n(sadly)\nI feel so sad.\n\n"
            "CUT TO:\n\n> THE END, SADLY <\n\n~I feel sad"
        )

        assert messages(text) == []

    def test_a_plain_scene_has_nothing_to_report(self) -> None:
        assert (
            messages("Mist lies on flat water. Mara coils a wet rope; her knuckles whiten.") == []
        )


class TestIssues:
    def test_an_issue_places_the_row_and_gives_the_fix(self) -> None:
        script = parse("Mara waits.\n\nShe feels guilty.", "pier.fountain")

        [issue] = inner_states(script)

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "pier.fountain:3",
            said("feels guilty"),
            "pier.fountain: an action line names no feeling or thought",
            FixKind.CREATIVE,
            FIX,
        )

    def test_each_row_of_a_paragraph_is_its_own_issue(self) -> None:
        text = "Mara knows.\nShe waits.\nShe looks sad."

        assert [(i.path, i.message) for i in inner_states(parse(text))] == [
            (f"{DEFAULT_SOURCE}:1", said("knows")),
            (f"{DEFAULT_SOURCE}:3", said("looks sad")),
        ]

    def test_a_row_names_its_terms_once_each_in_order(self) -> None:
        row = "Mara knows it, wonders, and knows it again, then wonders."

        assert messages(row) == [said("knows", "wonders")]

    def test_a_dense_row_names_four_terms_and_counts_the_rest(self) -> None:
        row = "Mara thinks, wonders, knows, hopes, fears and wishes."

        assert messages(row) == [PREFIX + '"thinks", "wonders", "knows", "hopes" and 2 more']

    def test_a_script_made_by_code_is_placed_by_its_file_alone(
        self, make_script: MakeScript
    ) -> None:
        script = make_script(elements=(Element(Kind.ACTION, "Mara knows."),))

        assert [i.path for i in inner_states(script)] == [DEFAULT_SOURCE]

    def test_an_empty_script_has_no_issue(self) -> None:
        assert inner_states(Script()) == []


class TestHostileText:
    @pytest.mark.parametrize(
        "row",
        [
            "is " * 50_000,
            "feels very " * 20_000,
            "in " * 50_000,
            "with a quiet " * 20_000,
            "a " * 50_000 + "joy",
            "A" * 100_000,
            " " * 100_000 + "x",
            "is " * 50_000 + "sad",
            "of the " * 30_000,
        ],
    )
    def test_a_long_row_is_read_in_reasonable_time(self, row: str) -> None:
        assert all(isinstance(i.message, str) for i in inner_states(parse(f"Mara waits. {row}")))

    @pytest.mark.parametrize("seed", range(100))
    def test_scripts_of_odd_lines_never_crash_the_check(
        self, odd_text: Callable[[int], str], seed: int
    ) -> None:
        script = parse(odd_text(seed))

        assert all(i.path.startswith(script.source) for i in inner_states(script))
