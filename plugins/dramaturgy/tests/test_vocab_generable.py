"""SHT-020: what the action of a generated shot asks for that generators fail at."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from dramakit.findings import FixKind, Issue
from issue_docs import one, paths, skipped
from vocab_docs import MakeSubject, found

GENERABILITY = "vocab.generability"
GENERATOR = "brief.generator_profile"
NO_GENERATED_SHOT = "no shot of the package is generated"
CURLY_APOSTROPHE = chr(0x2019)
LEFT_QUOTE = chr(0x201C)
RIGHT_QUOTE = chr(0x201D)
KNIFE_WORK = "He picks up the knife, slices the rope, ties it and lifts the coil."
FEELINGS = """
    nervous anxious sad happy afraid scared guilty lonely hopeful relieved jealous proud ashamed
    confident uneasy tense melancholy nostalgic angry excited bored worried desperate
"""
QUOTED_FIELDS = re.compile(r"\S+ holds (?P<phrase>.+), which is (?P<what>.+)")
ReadAction = Callable[[str], list[Issue]]
ReadStrike = Callable[..., list[Issue]]
SWING_AND_BURST = "She pivots and swings the bat into the window, and the glass bursts."
STRIKE_KIND = "a spin into a strike that breaks something, in a wide take"


@pytest.fixture
def read_action(make_subject: MakeSubject) -> ReadAction:
    """What the check finds when the second shot of the example has this action."""

    def read(text: str) -> list[Issue]:
        return found(GENERABILITY, make_subject({"shots[1].action": text}))

    return read


def quoted(issue: Issue, part: str) -> str:
    """One part of what a finding quotes: the `phrase` it holds or the kind it is (`what`)."""
    match = QUOTED_FIELDS.fullmatch(issue.quote)
    assert match is not None, issue.quote
    return match[part]


def phrases(issues: list[Issue]) -> list[str]:
    return [quoted(issue, "phrase") for issue in issues]


def kinds(issues: list[Issue]) -> list[str]:
    return [quoted(issue, "what") for issue in issues]


class TestTheExamples:
    def test_the_example_asks_for_nothing_generators_fail_at(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(GENERABILITY, make_subject()) == []

    def test_the_footage_example_has_no_generated_shot_to_read_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: found(GENERABILITY, subject)) == NO_GENERATED_SHOT

    def test_the_check_needs_no_generator_profile(self, make_subject: MakeSubject) -> None:
        assert found(GENERABILITY, make_subject({GENERATOR: None})) == []


class TestWhatAFindingSays:
    def test_a_negated_action_is_named_with_its_words_and_a_fix_to_write(
        self, read_action: ReadAction
    ) -> None:
        [issue] = read_action("He does not open the door.")

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].action",
            "Shot 's02' asks for a negated action ('does not open'), and generators fail at it.",
            "shots[1].action holds 'does not open', which is a negated action",
            FixKind.CREATIVE,
            "Say what the character does instead, as an action someone could mime at once.",
        )

    @pytest.mark.parametrize(
        ("text", "what", "fix"),
        [
            pytest.param(
                "She is nervous.",
                "an invisible state",
                "Show it through something the camera can see: a posture, a glance or a gesture.",
                id="invisible state",
            ),
            pytest.param(
                "He catches the thrown rope.",
                "a precise interception",
                "Use a common whole-body action in its place, such as reaching, stepping or "
                "turning.",
                id="interception",
            ),
            pytest.param(
                KNIFE_WORK,
                "hand work in many steps",
                "Keep one or two visible hand steps in the shot and give the rest to other shots.",
                id="hand work",
            ),
            pytest.param(
                "A rapid montage of faces.",
                "a rapid-cut montage inside one clip",
                "Keep one continuous action in the clip and put the cuts between separate shots.",
                id="montage",
            ),
        ],
    )
    def test_each_kind_of_finding_names_what_it_is_and_what_to_do(
        self, read_action: ReadAction, text: str, what: str, fix: str
    ) -> None:
        [issue] = read_action(text)

        assert (issue.fix_kind, issue.suggested_fix) == (FixKind.CREATIVE, fix)
        assert kinds([issue]) == [what]
        assert f"asks for {what} (" in issue.message


class TestNegatedActions:
    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("He does not open the door.", "does not open"),
            ("HE DOES NOT OPEN THE DOOR.", "DOES NOT OPEN"),
            ("She doesn't look back.", "doesn't look"),
            (f"She doesn{CURLY_APOSTROPHE}t look back.", f"doesn{CURLY_APOSTROPHE}t look"),
            ("They don't speak.", "don't speak"),
            ("He didn't move.", "didn't move"),
            ("He will not move.", "will not move"),
            ("He would not wait.", "would not wait"),
            ("He could not see.", "could not see"),
            ("She must not look.", "must not look"),
            ("It may not open.", "may not open"),
            ("It might not hold.", "might not hold"),
            ("We shall not move.", "shall not move"),
            ("She shouldn't go.", "shouldn't go"),
            ("He won't move.", "won't move"),
            (f"He won{CURLY_APOSTROPHE}t move.", f"won{CURLY_APOSTROPHE}t move"),
            ("She can't reach it.", "can't reach"),
            (f"She can{CURLY_APOSTROPHE}t reach it.", f"can{CURLY_APOSTROPHE}t reach"),
            ("He cannot see.", "cannot see"),
            ("The boat has not moved.", "has not moved"),
            ("The boat hasn't moved.", "hasn't moved"),
            ("They have not left.", "have not left"),
            ("He had not spoken.", "had not spoken"),
            ("The man is not looking at her.", "is not looking"),
            ("The boats are not moving.", "are not moving"),
            ("He was not looking.", "was not looking"),
            ("The men weren't talking.", "weren't talking"),
            ("She never looks up.", "never looks"),
            ("He refuses to answer.", "refuses to answer"),
            ("He refused to answer.", "refused to answer"),
            ("She fails to catch it.", "fails to catch"),
            ("She failed to catch it.", "failed to catch"),
            ("They refuse to answer.", "refuse to answer"),
            ("She is refusing to answer.", "refusing to answer"),
            ("They fail to catch it.", "fail to catch"),
            ("He keeps failing to catch it.", "failing to catch"),
            ("No longer smiling, he waits.", "No longer smiling"),
            ("He leaves without speaking.", "without speaking"),
            ("He leaves without quietly speaking.", "without quietly"),
        ],
    )
    def test_a_negated_action_is_found_by_the_words_that_negate_it(
        self, read_action: ReadAction, text: str, phrase: str
    ) -> None:
        assert phrases(read_action(text)) == [repr(phrase)]

    @pytest.mark.parametrize(
        "text",
        [
            "Nobody in frame.",
            "No one speaks.",
            "Nothing moves.",
            "He is not grey.",
            "The water is not grey.",
            "He leaves without a word.",
            "He walks on.",
            "Not a sound.",
            "Whenever he looks up, the gulls leave.",
            "A never-ending line of boats.",
            "He knots the rope.",
        ],
    )
    def test_an_empty_frame_or_a_state_that_is_negated_is_no_negated_action(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []

    @pytest.mark.parametrize(
        "text",
        [
            "The camera does not move.",
            "A locked camera never drifts.",
            "The lens never blinks.",
            "A handheld shot that does not settle.",
            "The framing does not settle.",
            "The dolly can't stop.",
            "The zoom doesn't reach him.",
            "The CAMERA does not move.",
        ],
    )
    def test_a_negated_camera_phrase_is_not_flagged(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []

    @pytest.mark.parametrize("separator", [",", ";", ":", ".", "!", "?", "\n"])
    def test_a_camera_word_spares_its_own_clause_and_no_other(
        self, read_action: ReadAction, separator: str
    ) -> None:
        text = f"The camera holds on the pier{separator} the fisherman does not look up."

        assert phrases(read_action(text)) == [repr("does not look")]

    def test_a_cameraman_is_not_the_camera(self, read_action: ReadAction) -> None:
        assert phrases(read_action("The cameraman does not look up.")) == [repr("does not look")]

    def test_a_negation_after_a_clause_without_one_is_found(self, read_action: ReadAction) -> None:
        assert phrases(read_action("He waits, then he does not look up.")) == [
            repr("does not look")
        ]

    def test_a_negation_in_a_later_clause_is_found_after_a_camera_clause_with_one(
        self, read_action: ReadAction
    ) -> None:
        text = "A locked camera never drifts; the boat does not rock."

        assert phrases(read_action(text)) == [repr("does not rock")]

    def test_only_the_first_negation_of_a_field_is_quoted(self, read_action: ReadAction) -> None:
        assert phrases(read_action("He does not look and never speaks.")) == [repr("does not look")]


class TestInvisibleStates:
    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("He thinks about home.", "thinks"),
            ("She was thinking of him.", "thinking"),
            ("He thought of her.", "thought"),
            ("He wonders why.", "wonders"),
            ("He remembers the day.", "remembers"),
            ("She recalled the night.", "recalled"),
            ("He decides to go.", "decides"),
            ("He realised it was late.", "realised"),
            ("He realizes it was late.", "realizes"),
            ("She knows the answer.", "knows"),
            ("She understands him.", "understands"),
            ("He knew the harbour.", "knew"),
            ("She understood him.", "understood"),
            ("He believes her.", "believes"),
            ("She hopes for news.", "hopes"),
            ("He wished for rain.", "wished"),
            ("She imagines the sea.", "imagines"),
            ("He suspects a lie.", "suspects"),
            ("She doubts it.", "doubts"),
            ("He worries about the nets.", "worries"),
            ("She is nervous.", "is nervous"),
            ("He feels guilty about it.", "feels guilty"),
            ("She seems visibly anxious.", "seems visibly anxious"),
            ("He is very sad.", "is very sad"),
            ("The boy becomes afraid.", "becomes afraid"),
            ("They were happy.", "were happy"),
            ("They are happy.", "are happy"),
            ("She is feeling lonely.", "feeling lonely"),
            ("He is quite tense.", "is quite tense"),
            ("He is rather bored.", "is rather bored"),
            ("He is really angry.", "is really angry"),
            ("He is so proud.", "is so proud"),
            ("He is too jealous.", "is too jealous"),
            ("He WAS HAPPY.", "WAS HAPPY"),
        ],
    )
    def test_a_thought_or_a_feeling_nobody_can_film_is_found(
        self, read_action: ReadAction, text: str, phrase: str
    ) -> None:
        assert phrases(read_action(text)) == [repr(phrase)]

    @pytest.mark.parametrize("feeling", FEELINGS.split())
    def test_each_feeling_the_check_knows_is_found_after_a_linking_verb(
        self, read_action: ReadAction, feeling: str
    ) -> None:
        assert phrases(read_action(f"She is {feeling}.")) == [repr(f"is {feeling}")]

    @pytest.mark.parametrize(
        "text",
        [
            "A happy dog runs along the pier.",
            "The fisherman is calm and weathered.",
            "He sits on the pier.",
            "She smiles and waves.",
            "He is the sad owner of a boat.",
            "A well-known pier.",
            "Hopeless weather.",
            "A stone redoubt guards the harbour.",
            "The rope is not springy.",
            "He knots the net.",
        ],
    )
    def test_a_visible_state_or_a_word_that_only_looks_like_one_is_left_alone(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []


class TestPreciseInterceptions:
    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("He catches the thrown rope.", "catches the thrown"),
            ("He caught the tossed line.", "caught the tossed"),
            ("He is catching flying fish.", "catching flying"),
            ("He catches falling cup.", "catches falling"),
            ("She intercepts the ball.", "intercepts"),
            ("In a split second the door shuts.", "split second"),
            ("In a split-second decision.", "split-second"),
            ("He juggles three apples.", "juggles"),
            ("He jumps just in time.", "just in time"),
            ("It lands at the exact moment he looks up.", "at the exact moment"),
            ("It lands the exact moment he looks up.", "the exact moment"),
            ("He grabs it in mid-air.", "mid-air"),
            ("The gull hangs in midair.", "midair"),
            ("A cup in mid-flight.", "mid-flight"),
            ("A cup in midflight.", "midflight"),
            ("He plucks it out of the air.", "out of the air"),
        ],
    )
    def test_an_exact_catch_or_a_timed_moment_is_found(
        self, read_action: ReadAction, text: str, phrase: str
    ) -> None:
        assert phrases(read_action(text)) == [repr(phrase)]

    @pytest.mark.parametrize(
        "text",
        [
            "He catches a breath.",
            "He catches the rope.",
            "A gull flies past.",
            "He airs the coat.",
            "A flying fish.",
            "The exact spot.",
        ],
    )
    def test_an_ordinary_catch_or_flight_is_left_alone(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []


class TestHandChoreography:
    @pytest.mark.parametrize(
        ("text", "steps"),
        [
            (KNIFE_WORK, "pick, slice, tie, lift"),
            ("They pick, fold and pour it.", "pick, fold, pour"),
            ("He picks up the knife, cuts the rope and ties it.", "pick, cut, tie"),
            ("She takes the cup, pours the tea and wipes the rim.", "take, pour, wipe"),
            ("She tears the page, folds it and ties it.", "tear, fold, tie"),
            ("She tore the page, folded it and tied it with string.", "tear, fold, tie"),
            ("He took the cup, poured the tea and untied the knot.", "take, pour, untie"),
            ("The page was torn, folded and tied.", "tear, fold, tie"),
            ("Taken, poured and wiped.", "take, pour, wipe"),
            ("He is untying it, taking it and tying it again.", "untie, take, tie"),
            ("He is taking the cup, putting it down and lifting it.", "take, put, lift"),
            ("She opened the box, stirred it and wrapped it.", "open, stir, wrap"),
            ("He is tying a knot, flipping the lid and chopping the rope.", "tie, flip, chop"),
            ("She placed the cup, poured the tea and unlocked the door.", "place, pour, unlock"),
            ("He removed it, inserted it and turned it.", "remove, insert, turn"),
            ("He grabs it, lowers it and twists the cap.", "grab, lower, twist"),
            ("He grabbed, stirred and chopped it.", "grab, stir, chop"),
            ("He is grabbing, stirring and chopping.", "grab, stir, chop"),
            (
                "He shuffles the deck, unscrews the lid and unloads the crate.",
                "shuffle, unscrew, unload",
            ),
            ("He PICKS the knife, SLICES the rope and TIES it.", "pick, slice, tie"),
            ("He wipes, wipes and wipes, then takes it and turns it.", "wipe, take, turn"),
        ],
    )
    def test_three_different_hand_steps_in_one_sentence_are_found_with_their_verbs(
        self, read_action: ReadAction, text: str, steps: str
    ) -> None:
        assert phrases(read_action(text)) == [repr(steps)]

    @pytest.mark.parametrize(
        "text",
        [
            "He lifts the lid and lowers the cup.",
            "He picks up the knife. He slices the rope. He ties it.",
            "He lifts the box, lifts the lid and lifts the cup.",
            "He ties the rope, tied it again and ties it once more.",
            "He wipes, wipes and wipes.",
            "He walks, runs and jumps.",
            "A close shot of his hands turning the key and opening the door.",
            "The taker, the tier and the wiper.",
            "A picket fence, a putt and a turnip.",
        ],
    )
    def test_fewer_than_three_different_steps_or_steps_in_separate_sentences_pass(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []

    @pytest.mark.parametrize("separator", [". ", "! ", "? ", "; ", ";", "\n"])
    def test_steps_in_separate_sentences_are_not_added_up(
        self, read_action: ReadAction, separator: str
    ) -> None:
        text = f"He picks the knife and slices the rope{separator}He ties it."

        assert read_action(text) == []

    def test_two_steps_in_each_of_two_sentences_are_not_four(self, read_action: ReadAction) -> None:
        assert read_action("He lifts the lid and pours the tea. He wipes the rim and turns.") == []


class TestRapidCutMontage:
    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("A rapid montage of faces.", "rapid montage"),
            ("Quick cuts between the boats.", "Quick cuts"),
            ("A quick cut to the boats.", "quick cut"),
            ("fast-cutting between rooms", "fast-cutting"),
            ("Flash cuts of the storm.", "Flash cuts"),
            ("It cuts rapidly between three men.", "cuts rapidly"),
            ("It is cutting quickly from face to face.", "cutting quickly"),
            ("A cut rapidly follows.", "cut rapidly"),
            ("A montage of the day.", "montage"),
            ("Staccato editing of fists.", "Staccato editing"),
            ("Fast edit of the crowd.", "Fast edit"),
            ("Fast edits of the crowd.", "Fast edits"),
            ("Rapid cutting of the crowd.", "Rapid cutting"),
        ],
    )
    def test_rapid_cutting_inside_one_clip_is_found(
        self, read_action: ReadAction, text: str, phrase: str
    ) -> None:
        assert phrases(read_action(text)) == [repr(phrase)]

    @pytest.mark.parametrize(
        "text",
        [
            "The sun clears the mist.",
            "He cuts the rope.",
            "A quick glance at the boat.",
            "A fast boat leaves the pier.",
            "She cut her hair.",
            "A rapid river runs under the pier.",
        ],
    )
    def test_cutting_a_rope_or_a_fast_boat_is_no_montage(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []


class TestAStrikeWithASpinInAWideTake:
    @pytest.fixture
    def read_strike(self, make_subject: MakeSubject) -> ReadStrike:
        """What the check finds when the second shot of the example acts this at this size."""

        def read(text: str, size: str | None = "wide") -> list[Issue]:
            edits = {"shots[1].action": text, "shots[1].camera.size": size}
            return found(GENERABILITY, make_subject(edits))

        return read

    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            (SWING_AND_BURST, "swings, bursts, pivots"),
            ("He spun round and struck the vase, which shattered.", "struck, shattered, spun"),
            ("She twirls and kicks the door until it cracks.", "kicks, cracks, twirls"),
            ("A spin, then a hit that breaks the lamp.", "hit, breaks, spin"),
        ],
    )
    def test_a_strike_that_breaks_something_with_a_spin_in_a_wide_take_is_found(
        self, read_strike: ReadStrike, text: str, phrase: str
    ) -> None:
        issues = read_strike(text)

        assert (phrases(issues), kinds(issues)) == ([repr(phrase)], [STRIKE_KIND])

    def test_the_fix_puts_the_contact_in_an_insert_and_the_spin_outside_the_strike(
        self, read_strike: ReadStrike
    ) -> None:
        issue = one(read_strike(SWING_AND_BURST))

        assert (issue.path, issue.fix_kind) == ("shots[1].action", FixKind.CREATIVE)
        assert issue.suggested_fix == (
            "End the shot at the top of the backswing and put the contact in a close insert, or "
            "stage the strike at medium size with a sentence on where it meets its target; a spin "
            "goes before the wind-up or after the impact."
        )

    def test_an_extreme_wide_take_is_a_wide_one(self, read_strike: ReadStrike) -> None:
        assert kinds(read_strike(SWING_AND_BURST, "extreme wide")) == [STRIKE_KIND]

    @pytest.mark.parametrize("size", ["medium", "close-up", None])
    def test_a_closer_size_or_no_size_is_spared(
        self, read_strike: ReadStrike, size: str | None
    ) -> None:
        assert read_strike(SWING_AND_BURST, size) == []

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("She swings the bat into the window, and the glass bursts.", id="no spin"),
            pytest.param("She pivots and swings the bat at the window.", id="nothing breaks"),
            pytest.param("She spins as the window bursts behind her.", id="no strike"),
            pytest.param(
                "She spins past the swingset into an outburst of applause.", id="longer words"
            ),
        ],
    )
    def test_all_three_are_needed(self, read_strike: ReadStrike, text: str) -> None:
        assert read_strike(text) == []

    def test_a_quoted_sign_is_no_strike(self, read_strike: ReadStrike) -> None:
        assert read_strike('A sign reads "spin, hit, break".') == []


class TestQuotedText:
    @pytest.mark.parametrize(
        "text",
        [
            'A sign reads "Do not enter".',
            f"A sign reads {LEFT_QUOTE}Do not enter{RIGHT_QUOTE}.",
            'He mouths "I do not know" and looks away.',
            'A banner reads "Quick cuts" over the door.',
            'A sign reads "Do not enter" and "Never mind".',
        ],
    )
    def test_what_a_sign_or_a_voice_says_is_not_an_action(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert read_action(text) == []

    @pytest.mark.parametrize(
        "text",
        [
            'A sign reads "Closed" and he does not look up.',
            'The sign reads "Closed" and he does not look up, the other reads "Open".',
            f"The sign reads {LEFT_QUOTE}Closed{RIGHT_QUOTE} and he does not look up, "
            f"the other reads {LEFT_QUOTE}Open{RIGHT_QUOTE}.",
        ],
    )
    def test_what_stands_outside_the_quotes_is_still_read(
        self, read_action: ReadAction, text: str
    ) -> None:
        assert phrases(read_action(text)) == [repr("does not look")]

    def test_a_quote_that_is_never_closed_hides_nothing(self, read_action: ReadAction) -> None:
        assert phrases(read_action('He says "do not look.')) == [repr("do not look")]

    def test_the_curly_quotes_must_be_a_pair_too(self, read_action: ReadAction) -> None:
        text = f"He says {LEFT_QUOTE}do not look."

        assert phrases(read_action(text)) == [repr("do not look")]


class TestWhereAndInWhatOrder:
    @pytest.mark.parametrize(
        ("edited", "value", "path"),
        [
            ("action", "He does not look up.", "shots[1].action"),
            ("start_state", "He does not look up.", "shots[1].start_state"),
            ("end_state", "He does not look up.", "shots[1].end_state"),
            ("causal_beats", ["He does not look up."], "shots[1].causal_beats[0]"),
        ],
    )
    def test_a_finding_in_any_description_of_the_shot_is_at_that_field(
        self, make_subject: MakeSubject, edited: str, value: object, path: str
    ) -> None:
        subject = make_subject({f"shots[1].{edited}": value})

        assert paths(found(GENERABILITY, subject)) == [path]

    def test_the_camera_note_is_not_read(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].camera.note": "he does not look up, rapid montage"})

        assert found(GENERABILITY, subject) == []

    def test_the_fields_of_a_shot_are_read_in_the_order_the_package_gives(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[1].causal_beats": ["He never waits."],
                "shots[1].end_state": "She is nervous.",
                "shots[1].start_state": "A rapid montage of faces.",
                "shots[1].action": "He does not look up.",
            }
        )

        assert paths(found(GENERABILITY, subject)) == [
            "shots[1].action",
            "shots[1].start_state",
            "shots[1].end_state",
            "shots[1].causal_beats[0]",
        ]

    def test_each_beat_is_read_on_its_own(self, make_subject: MakeSubject) -> None:
        beats = ["The net falls.", "She is nervous.", "", "He never waits."]
        subject = make_subject({"shots[1].causal_beats": beats})

        assert paths(found(GENERABILITY, subject)) == [
            "shots[1].causal_beats[1]",
            "shots[1].causal_beats[3]",
        ]

    def test_one_field_that_asks_for_several_kinds_is_flagged_once_for_each_in_a_fixed_order(
        self, read_action: ReadAction
    ) -> None:
        text = "A rapid montage: she is nervous and does not speak."

        assert kinds(read_action(text)) == [
            "a negated action",
            "an invisible state",
            "a rapid-cut montage inside one clip",
        ]

    def test_every_shot_is_read_in_list_order(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {"shots[3].action": "She never smiles.", "shots[0].action": "He does not look."}
        )

        assert paths(found(GENERABILITY, subject)) == ["shots[0].action", "shots[3].action"]

    def test_a_shot_the_generator_does_not_make_is_not_read_and_leaves_the_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[2].action": "He does not look up."}, base="kitchen")

        assert skipped(lambda: found(GENERABILITY, subject)) == NO_GENERATED_SHOT

    def test_a_shot_the_generator_does_not_make_is_left_alone_beside_a_generated_one(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].origin": "footage", "shots[0].action": "He does not look up."}

        assert found(GENERABILITY, make_subject(edits)) == []
