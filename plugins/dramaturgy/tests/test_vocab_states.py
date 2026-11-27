"""CHR-019: the description of a character, look, place or prop names no state a shot changes."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.vocab_states import names_a_state, passing_states
from frame_docs import FRAME_ASSET
from issue_docs import one, paths, skipped
from look_docs import DRY, LOOKS, TOWN, looks_of, with_plate
from package_docs import MakeSubject, boat_plate

NO_TEXT = "no character, look, location, prop or plate brief carries a description to read"
HAIR = "characters[0].identity_anchors.hair"
OUTFIT = "characters[0].identity_anchors.outfit"
EXPRESSION = "characters[0].identity_anchors.base_expression"
HOOK = "characters[0].silhouette_hook"
LOOK_OUTFIT = "characters[0].looks[1].outfit"
LOOK_HAIR = "characters[0].looks[1].hair"
PLACE = "locations[0].spec"
TIME_OF_DAY = "locations[0].time_of_day"
LIGHTING = "locations[0].lighting"
PROP = "props[0].spec"
PLACE_PLATE = "assets[0].brief"
HARBOUR = "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour mouth"
FISHERMAN_PLATE = "assets[1].brief"
BOAT_PLATE = "assets[2].brief"

# The records of the state test of the bible stage: what fails it, and what the writer made of it.
BEFORE_PLACE = "small bakery kitchen with a brick oven, an empty iron hook on the brick wall"
AFTER_PLACE = (
    "small bakery kitchen with a wide brick oven with a dial timer, a floury wooden bench, "
    "an iron hook on the brick wall and one hanging lamp"
)
BEFORE_PEEL = "long ash-wood bread peel, grey with dust, hung on an iron hook on the wall"
AFTER_PEEL = "long ash-wood bread peel"

PASSES = [
    pytest.param(PLACE, AFTER_PLACE, id="a place without a state"),
    pytest.param(PROP, AFTER_PEEL, id="a prop without a state"),
    pytest.param(OUTFIT, "flour-white apron over a grey shirt", id="a colour with a hyphen"),
    pytest.param(EXPRESSION, "guarded and tired", id="a base expression at rest"),
    pytest.param(HOOK, "flour-white apron against the dark", id="a hook made of the outfit"),
    pytest.param(PLACE, "a well-lit hall with little furniture", id="words that hold a state"),
    pytest.param(PROP, "weathered and faded, worn at the edges", id="wear that no beat changes"),
    pytest.param(HAIR, "dirty blond hair under a flat cap", id="dirty blond"),
    pytest.param(PLACE, "a chapel with stained glass windows", id="stained glass"),
    pytest.param(PLACE, "tall shelves filled with jars", id="shelves filled with"),
    pytest.param(PROP, "a rope wound tight around the post", id="a verb for winding"),
    pytest.param(PROP, "a shelf that holds the jars", id="a shelf that holds"),
    pytest.param(OUTFIT, "a coat with tears in the sleeve", id="tears in cloth"),
    pytest.param(EXPRESSION, "muddy brown eyes, a guarded look", id="a colour called muddy"),
    pytest.param(TIME_OF_DAY, "dawn", id="a time of day"),
    pytest.param(LIGHTING, "low sun through thin mist, cool shadows", id="light that holds"),
    pytest.param(LIGHTING, "candle-lit and warm, a well-lit stage", id="hyphenated light"),
    pytest.param(FISHERMAN_PLATE, "The fisherman, full figure: male, late 50s.", id="a plate"),
    pytest.param(PLACE_PLATE, "Wide view of the empty harbour, flat water.", id="an empty place"),
]

# Each text names states: the field, the text and the words of it that name them, in list order.
FAILS = [
    pytest.param(PLACE, BEFORE_PLACE, ["empty"], id="empty"),
    pytest.param(PROP, BEFORE_PEEL, ["hung", "dust"], id="a position and dust"),
    pytest.param(OUTFIT, "white apron, holding the peel", ["holding"], id="a held object"),
    pytest.param(EXPRESSION, "crying", ["crying"], id="a mood of one moment"),
    pytest.param(HOOK, "a lit lantern in his hand", ["lit"], id="light of one moment"),
    pytest.param(OUTFIT, "a coat with a lantern in his hands", ["in his hands"], id="a phrase"),
    pytest.param(PROP, "a door left open", ["open"], id="open"),
    pytest.param(PROP, "a door, locked", ["locked"], id="locked"),
    pytest.param(PLACE, "a street, wet after the rain", ["wet"], id="wet"),
    pytest.param(OUTFIT, "a shirt covered in flour", ["covered in"], id="covered in"),
    pytest.param(PROP, "a knife lying on the bench", ["lying"], id="lying"),
    pytest.param(OUTFIT, "a bleeding cut on the arm", ["bleeding"], id="a wound"),
    pytest.param(PLACE, "a candle burning on the shelf", ["burning"], id="burning"),
    pytest.param(PROP, "a bucket, emptied", ["emptied"], id="emptied"),
    pytest.param(
        LIGHTING, "one lit lantern on the pier, the door open", ["open", "lit"], id="light"
    ),
    pytest.param(TIME_OF_DAY, "dawn, right after the rain, everything wet", ["wet"], id="wet dawn"),
    pytest.param(
        FISHERMAN_PLATE, "The fisherman holding a wet rope", ["holding", "wet"], id="plate"
    ),
]


class TestRecordsThatNameNoState:
    def test_the_harbour_example_describes_its_cast_places_and_props_without_a_state(
        self, make_subject: MakeSubject
    ) -> None:
        assert passing_states(make_subject()) == []

    def test_the_kitchen_example_has_no_record_to_read_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: passing_states(make_subject(base="kitchen"))) == NO_TEXT

    def test_a_package_with_no_bible_is_skipped_too(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: passing_states(make_subject(BARE))) == NO_TEXT

    @pytest.mark.parametrize(("path", "text"), PASSES)
    def test_a_description_without_a_state_passes(
        self, make_subject: MakeSubject, path: str, text: str
    ) -> None:
        assert passing_states(make_subject({path: text})) == []

    def test_a_record_with_no_description_is_not_read(self, make_subject: MakeSubject) -> None:
        subject = make_subject({PROP: None, PLACE: "  "})

        assert passing_states(subject) == []


class TestAStateInADescription:
    @pytest.mark.parametrize(("path", "text", "named"), FAILS)
    def test_it_is_a_finding_at_the_field_and_names_the_words(
        self, make_subject: MakeSubject, path: str, text: str, named: list[str]
    ) -> None:
        issue = one(passing_states(make_subject({path: text})))

        assert issue.path == path
        assert [word for word in named if f"'{word}'" in issue.message] == named

    def test_the_message_names_the_record_the_kind_of_state_and_the_words(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(passing_states(make_subject({PROP: BEFORE_PEEL})))

        assert issue.message == (
            "The spec of the prop 'boat' holds words for a state that a shot can change: "
            "'hung' (a position), 'dust' (wear that a beat changes)."
        )

    def test_the_quote_gives_the_description(self, make_subject: MakeSubject) -> None:
        issue = one(passing_states(make_subject({PROP: "grey with dust"})))

        assert issue.quote == "props[0].spec is 'grey with dust'"

    def test_the_fix_hands_the_state_to_the_shots(self, make_subject: MakeSubject) -> None:
        issue = one(passing_states(make_subject({PROP: BEFORE_PEEL})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Move the state to the shots that show it (start_state, end_state or tracked); a word "
            "that is true in every shot of the subject stays, with a waiver on record.",
        )

    def test_the_message_says_which_field_of_the_character_it_read(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(passing_states(make_subject({EXPRESSION: "crying"})))

        assert issue.message == (
            "The base expression of the character 'fisherman' holds words for a state that a "
            "shot can change: 'crying' (a mood of one moment)."
        )

    def test_every_field_that_fails_is_a_finding_the_cast_first_then_places_then_props(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({PROP: BEFORE_PEEL, PLACE: BEFORE_PLACE, EXPRESSION: "crying"})

        assert paths(passing_states(subject)) == [EXPRESSION, PLACE, PROP]

    def test_case_does_not_hide_a_state(self, make_subject: MakeSubject) -> None:
        assert paths(passing_states(make_subject({EXPRESSION: "CRYING"}))) == [EXPRESSION]

    def test_a_state_is_a_whole_word(self, make_subject: MakeSubject) -> None:
        assert passing_states(make_subject({PROP: "a litre of oil and a holdall"})) == []

    def test_a_hyphen_joins_words_so_a_compound_is_not_its_part(
        self, make_subject: MakeSubject
    ) -> None:
        assert passing_states(make_subject({PLACE: "an open-plan hall, a dust-grey floor"})) == []

    def test_the_description_of_a_character_is_read_field_by_field(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({OUTFIT: "carrying a lantern", HOOK: "a lit lantern"})

        assert paths(passing_states(subject)) == [OUTFIT, HOOK]


class TestTheLooksOfACharacter:
    def test_looks_that_name_no_state_pass(self, make_subject: MakeSubject) -> None:
        assert passing_states(make_subject(LOOKS)) == []

    def test_a_state_in_the_outfit_of_a_look_is_a_finding_at_the_outfit(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            passing_states(make_subject({**LOOKS, LOOK_OUTFIT: "a dark suit, holding a hat"}))
        )

        assert (issue.path, issue.message) == (
            LOOK_OUTFIT,
            "The outfit of the look 'fisherman-town' holds words for a state that a shot can "
            "change: 'holding' (a held object).",
        )

    def test_a_state_in_the_hair_of_a_look_is_a_finding_at_the_hair(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            passing_states(make_subject({**LOOKS, LOOK_HAIR: "combed back, wet from the rain"}))
        )

        assert (issue.path, issue.message) == (
            LOOK_HAIR,
            "The hair of the look 'fisherman-town' holds words for a state that a shot can "
            "change: 'wet' (wet or dirty).",
        )

    def test_the_quote_gives_the_text_of_the_look(self, make_subject: MakeSubject) -> None:
        issue = one(passing_states(make_subject({**LOOKS, LOOK_OUTFIT: "a dark suit, soaked"})))

        assert issue.quote == f"{LOOK_OUTFIT} is 'a dark suit, soaked'"

    def test_a_look_that_sets_no_hair_has_none_to_read(self, make_subject: MakeSubject) -> None:
        assert passing_states(make_subject(looks_of(DRY))) == []

    def test_a_blank_look_hair_is_not_read(self, make_subject: MakeSubject) -> None:
        assert passing_states(make_subject(looks_of({**TOWN, "hair": "  "}))) == []

    def test_the_looks_are_read_after_the_hook_of_their_character_and_before_the_places(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **LOOKS,
                LOOK_OUTFIT: "a dark suit, soaked",
                "characters[0].looks[0].outfit": "a jumper, dusty",
                HOOK: "a lit lantern",
                PLACE: BEFORE_PLACE,
            }
        )

        assert paths(passing_states(subject)) == [
            HOOK,
            "characters[0].looks[0].outfit",
            LOOK_OUTFIT,
            PLACE,
        ]

    def test_looks_alone_are_enough_to_judge_a_package(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {
                "characters": [
                    {"id": "ben", "name": "Ben", "looks": [{"id": "ben-coat", "outfit": "a coat"}]}
                ],
                "locations": [],
                "props": [],
            }
        )

        assert passing_states(subject) == []


class TestWhetherATextNamesAState:
    @pytest.mark.parametrize(
        "text", [BEFORE_PLACE, BEFORE_PEEL, "A DOOR LEFT OPEN", "a lantern in his hands"]
    )
    def test_a_text_with_the_words_of_a_state_names_one(self, text: str) -> None:
        assert names_a_state(text) is True

    @pytest.mark.parametrize("text", [AFTER_PLACE, AFTER_PEEL, "a well-lit hall", "", "  "])
    def test_a_text_without_them_names_none(self, text: str) -> None:
        assert names_a_state(text) is False

    @pytest.mark.parametrize("value", [None, 7, b"bytes", ["open"]])
    def test_only_text_is_read(self, value: object) -> None:
        with pytest.raises(ValueError, match="the text to read for states must be a string"):
            names_a_state(value)  # type: ignore[arg-type]


class TestThePlaceItIsTimedAndLit:
    def test_the_message_says_which_field_of_the_place_it_read(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(passing_states(make_subject({LIGHTING: "a lit lantern on the pier"})))

        assert issue.message == (
            "The lighting of the place 'harbour' holds words for a state that a shot can "
            "change: 'lit' (lit or unlit)."
        )

    def test_the_time_of_day_has_its_name_in_the_message(self, make_subject: MakeSubject) -> None:
        issue = one(passing_states(make_subject({TIME_OF_DAY: "dawn, everything wet"})))

        assert issue.message == (
            "The time of day of the place 'harbour' holds words for a state that a shot can "
            "change: 'wet' (wet or dirty)."
        )

    def test_the_fields_of_a_place_are_told_in_the_order_the_exporter_writes_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {LIGHTING: "a lit lantern", TIME_OF_DAY: "wet dawn", PLACE: BEFORE_PLACE}

        assert paths(passing_states(make_subject(edits))) == [PLACE, TIME_OF_DAY, LIGHTING]

    def test_a_place_that_sets_neither_is_read_by_its_spec_alone(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {TIME_OF_DAY: None, LIGHTING: "  "}

        assert passing_states(make_subject(edits)) == []


class TestAStateInAPlateBrief:
    BRIEF = "The fisherman on the same pier, holding a wet rope: male, late 50s."

    def test_it_is_a_finding_at_the_brief_that_names_the_asset_and_the_words(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(passing_states(make_subject({FISHERMAN_PLATE: self.BRIEF})))

        assert (issue.path, issue.message) == (
            FISHERMAN_PLATE,
            "The brief of the asset 'fisherman-ref' holds words for a state that a shot can "
            "change: 'holding' (a held object), 'wet' (wet or dirty).",
        )

    def test_the_quote_gives_the_brief_and_the_fix_takes_the_state_out_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(passing_states(make_subject({FISHERMAN_PLATE: self.BRIEF})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            f"{FISHERMAN_PLATE} is '{self.BRIEF}'",
            FixKind.CREATIVE,
            "Take the state out of the brief and write it where a shot shows it (start_state, "
            "end_state or tracked); a word that is true in every shot of the subject stays, "
            "with a waiver on record.",
        )

    def test_the_brief_of_a_first_frame_holds_the_moment_and_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        frame = {**FRAME_ASSET, "brief": self.BRIEF}

        assert passing_states(make_subject({"assets": lambda old: [*old, frame]})) == []

    def test_a_long_brief_is_quoted_as_far_as_the_brief_checks_quote_it(
        self, make_subject: MakeSubject
    ) -> None:
        brief = f"The fisherman, holding a rope: {'male, late 50s, ' * 12}calm."

        issue = one(passing_states(make_subject({FISHERMAN_PLATE: brief})))

        assert issue.quote == f"{FISHERMAN_PLATE} is '{brief[:97]}...'"

    def test_a_brief_is_read_after_the_records_in_the_order_of_the_assets(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            FISHERMAN_PLATE: self.BRIEF,
            PLACE_PLATE: "A harbour with a lit lantern.",
            PROP: BEFORE_PEEL,
        }

        assert paths(passing_states(make_subject(edits))) == [PROP, PLACE_PLATE, FISHERMAN_PLATE]

    def test_a_plate_with_no_subject_is_read_in_full(self, make_subject: MakeSubject) -> None:
        edits = {FISHERMAN_PLATE: self.BRIEF, "assets[1].subject_id": None}

        assert paths(passing_states(make_subject(edits))) == [FISHERMAN_PLATE]

    def test_briefs_alone_are_enough_to_judge_a_package(self, make_subject: MakeSubject) -> None:
        edits = {"characters": [], "locations": [], "props": [], FISHERMAN_PLATE: self.BRIEF}

        assert paths(passing_states(make_subject(edits))) == [FISHERMAN_PLATE]


class TestWhatAPlateBriefDoesNotTellAgain:
    SPEC = f"{HARBOUR}, an open gate"

    def test_a_state_of_the_record_is_told_at_the_record_and_not_again_in_its_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {PLACE: self.SPEC, PLACE_PLATE: f"Wide view of the harbour: {self.SPEC}."}

        assert paths(passing_states(make_subject(edits))) == [PLACE]

    def test_a_state_the_record_does_not_hold_is_told_in_the_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {PLACE: self.SPEC, PLACE_PLATE: f"A wet view of the harbour: {self.SPEC}."}

        issues = passing_states(make_subject(edits))

        assert [
            (issue.path, "'wet'" in issue.message, "'open'" in issue.message) for issue in issues
        ] == [
            (PLACE, False, True),
            (PLACE_PLATE, True, False),
        ]

    def test_the_plate_of_a_character_repeats_the_anchors_it_is_not_told_for(
        self, make_subject: MakeSubject
    ) -> None:
        outfit = "yellow oilskin coat, holding a net, rubber boots"
        edits = {OUTFIT: outfit, FISHERMAN_PLATE: f"The fisherman on the pier: {outfit}."}

        assert paths(passing_states(make_subject(edits))) == [OUTFIT]

    def test_the_plate_of_a_look_repeats_the_anchors_and_the_outfit_of_the_look(
        self, make_subject: MakeSubject
    ) -> None:
        town = {**TOWN, "outfit": "dark wool suit, holding a hat"}
        brief = "The fisherman: yellow oilskin coat, holding a net; dark wool suit, holding a hat."
        edits = {
            OUTFIT: "yellow oilskin coat, holding a net",
            **looks_of(DRY, town),
            **with_plate(town, brief=brief),
        }

        assert paths(passing_states(make_subject(edits))) == [
            OUTFIT,
            "characters[0].looks[1].outfit",
        ]

    def test_a_state_of_another_subject_does_not_cover_the_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            PROP: "a rope lying in the bow",
            FISHERMAN_PLATE: "The fisherman, lying on a bench.",
        }

        assert paths(passing_states(make_subject(edits))) == [PROP, FISHERMAN_PLATE]

    def test_empty_frames_the_picture_in_any_plate_and_emptied_does_not(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            PLACE_PLATE: "The empty harbour at dawn.",
            FISHERMAN_PLATE: "The fisherman on an empty plain ground, an emptied bucket by him.",
        }

        issue = one(passing_states(make_subject(edits)))

        assert (issue.path, "'emptied'" in issue.message, "'empty'" in issue.message) == (
            FISHERMAN_PLATE,
            True,
            False,
        )


class TestTheFrameOfAPlate:
    def test_the_object_of_a_prop_plate_may_lie_alone_on_its_ground(
        self, make_subject: MakeSubject
    ) -> None:
        brief = "One small rowing boat, lying alone and centred on a plain grey ground."

        assert passing_states(make_subject(boat_plate(brief))) == []

    def test_lying_is_a_pose_in_the_plate_of_a_character(self, make_subject: MakeSubject) -> None:
        edits = {FISHERMAN_PLATE: "The fisherman lying on a plain grey ground: male, late 50s."}

        assert paths(passing_states(make_subject(edits))) == [FISHERMAN_PLATE]

    def test_a_state_other_than_the_frame_is_told_in_a_prop_plate(
        self, make_subject: MakeSubject
    ) -> None:
        brief = "One small rowing boat, lying alone on a plain ground, a wet net in the bow."

        issue = one(passing_states(make_subject(boat_plate(brief))))

        assert (issue.path, "'wet'" in issue.message, "'lying'" in issue.message) == (
            BOAT_PLATE,
            True,
            False,
        )


class TestBriefsThatAreNotPrompts:
    def test_an_asset_that_is_supplied_has_no_prompt_to_read(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {FISHERMAN_PLATE: "A photo of him holding a rope.", "assets[1].source": "user"}

        assert passing_states(make_subject(edits)) == []

    def test_a_blank_brief_is_not_read(self, make_subject: MakeSubject) -> None:
        assert passing_states(make_subject({FISHERMAN_PLATE: "   "})) == []
