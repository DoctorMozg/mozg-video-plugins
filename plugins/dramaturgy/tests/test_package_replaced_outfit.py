"""SHT-049: a shot that dresses a character in a look does not word the clothes it replaces."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_OK
from dramakit.findings import FixKind, Issue
from dramakit.package_replaced_outfit import replaced_outfit
from issue_docs import one, paths, skipped
from look_docs import LOOKS, TOWN, Edits, Json, looks_of
from package_docs import MakeSubject
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NO_GENERATED_SHOT = "no shot of the package is generated"
NO_DRESSING = "no generated shot dresses a character that has an anchor outfit in a look"
# The second shot of the example lists the fisherman and words his anchor coat in its action.
SECOND_SHOT = 1
CLEAN_ACTION = "A fisherman in a dark suit coils a wet rope on the pier."
NARRATOR_COAT: Json = {"id": "narrator-coat", "outfit": "a long grey coat"}


def in_town(**texts: str) -> Edits:
    """The fisherman with his looks and the town look named in his shot; `texts` set its texts."""
    written: Edits = {f"shots[{SECOND_SHOT}].{field}": text for field, text in texts.items()}
    return {**LOOKS, f"shots[{SECOND_SHOT}].looks": ["fisherman-town"], **written}


def anchored(outfit: str | None) -> Edits:
    return {"characters[0].identity_anchors.outfit": outfit}


def named_in(issue: Issue) -> str:
    """The clothes a finding names, as it quotes them."""
    return issue.message.partition(" names ")[2].partition(", clothes")[0]


class TestAShotThatWordsTheOldClothes:
    def test_it_is_a_finding_at_the_text_that_words_them(self, make_subject: MakeSubject) -> None:
        issue = one(replaced_outfit(make_subject(in_town())))

        assert (issue.path, issue.message) == (
            "shots[1].action",
            "The action of shot 's02' names 'yellow oilskin coat', clothes of the anchor outfit "
            "of 'fisherman', who wears the look 'fisherman-town' in it, so its prompt holds two "
            "sets of clothes.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, make_subject: MakeSubject) -> None:
        issue = one(replaced_outfit(make_subject(in_town())))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].action holds 'yellow oilskin coat'; characters[0].identity_anchors.outfit "
            "is 'yellow oilskin coat, dark trousers, rubber boots' and shots[1].looks names "
            "'fisherman-town'",
            FixKind.CREATIVE,
            "Write the clothes of the look 'fisherman-town' in shots[1].action in place of "
            "'yellow oilskin coat', or leave clothes out of the text; if the old clothes really "
            "are in the frame, as an object or on someone else, waive this with that reason.",
        )

    @pytest.mark.parametrize(
        ("field", "label"), [("start_state", "start state"), ("end_state", "end state")]
    )
    def test_the_states_are_read_as_the_action_is(
        self, make_subject: MakeSubject, field: str, label: str
    ) -> None:
        edits = in_town(action=CLEAN_ACTION, **{field: "He wears the yellow oilskin coat."})

        issue = one(replaced_outfit(make_subject(edits)))

        assert (issue.path, issue.message.startswith(f"The {label} of shot 's02' names")) == (
            f"shots[1].{field}",
            True,
        )

    def test_each_text_is_told_at_its_own_path_in_the_order_the_prompt_says_them(
        self, make_subject: MakeSubject
    ) -> None:
        coat = "He wears the yellow oilskin coat."
        edits = in_town(end_state=coat, start_state=coat)

        assert paths(replaced_outfit(make_subject(edits))) == [
            "shots[1].action",
            "shots[1].start_state",
            "shots[1].end_state",
        ]

    def test_several_garments_of_one_text_are_told_together(
        self, make_subject: MakeSubject
    ) -> None:
        action = "A fisherman in a yellow oilskin coat and rubber boots coils a wet rope."

        issue = one(replaced_outfit(make_subject(in_town(action=action))))

        assert "names 'yellow oilskin coat' and 'rubber boots', clothes" in issue.message

    @pytest.mark.parametrize(
        "action",
        [
            "A fisherman in a YELLOW OILSKIN COAT coils a wet rope.",
            "A fisherman in a yellow\n   oilskin coat coils a wet rope.",
            "A fisherman in a yellow oilskin-coat coils a wet rope.",
            "The yellow oilskin coat, soaked, hangs on him.",
        ],
    )
    def test_case_spacing_and_punctuation_make_no_difference(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        assert paths(replaced_outfit(make_subject(in_town(action=action)))) == ["shots[1].action"]


class TestWhatTheCheckLeavesToTheJudge:
    @pytest.mark.parametrize(
        "action",
        [
            CLEAN_ACTION,
            "A fisherman in a bright yellow waterproof slicker coils a wet rope.",
            "A fisherman in an oilskin coat coils a wet rope.",
            "A fisherman in a yellow coat made of oilskin coils a wet rope.",
            "A coat of fresh paint dries on the pier rail.",
        ],
    )
    def test_clothes_that_are_not_worded_as_the_outfit_words_them_are_not_read(
        self, make_subject: MakeSubject, action: str
    ) -> None:
        assert replaced_outfit(make_subject(in_town(action=action))) == []

    def test_a_causal_beat_is_not_read_since_the_prompt_does_not_say_it(
        self, make_subject: MakeSubject
    ) -> None:
        beats = ["the fisherman in the yellow oilskin coat finishes coiling the rope"]
        edits = in_town(action=CLEAN_ACTION) | {f"shots[{SECOND_SHOT}].causal_beats": beats}

        assert replaced_outfit(make_subject(edits)) == []

    def test_the_anchor_outfit_may_be_worded_while_the_shot_names_no_look(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(LOOKS)

        assert skipped(lambda: replaced_outfit(subject)) == NO_DRESSING


class TestGarmentsTheLookKeeps:
    def test_a_garment_the_look_wears_too_is_no_fault(self, make_subject: MakeSubject) -> None:
        action = "A fisherman in dark trousers coils a wet rope on the pier."
        edits = in_town(action=action) | {f"shots[{SECOND_SHOT}].looks": ["fisherman-dry"]}

        assert replaced_outfit(make_subject(edits)) == []

    def test_only_the_garments_the_look_replaces_are_named(self, make_subject: MakeSubject) -> None:
        action = "A fisherman in a yellow oilskin coat and dark trousers coils a wet rope."
        edits = in_town(action=action) | {f"shots[{SECOND_SHOT}].looks": ["fisherman-dry"]}

        issue = one(replaced_outfit(make_subject(edits)))

        assert "names 'yellow oilskin coat', clothes" in issue.message

    def test_a_garment_inside_a_longer_phrase_of_the_look_is_kept(
        self, make_subject: MakeSubject
    ) -> None:
        look: Json = {"id": "fisherman-town", "outfit": "dark wool suit with rubber boots"}
        edits = in_town(action="A fisherman in rubber boots coils a wet rope.") | looks_of(look)

        assert replaced_outfit(make_subject(edits)) == []

    def test_a_look_that_says_nothing_replaces_nothing(self, make_subject: MakeSubject) -> None:
        # The export falls back to the anchor outfit for a look with a blank one.
        edits = in_town() | looks_of({"id": "fisherman-town", "outfit": "   "})

        assert replaced_outfit(make_subject(edits)) == []


class TestWhichCharactersAreRead:
    def test_each_dressed_character_is_held_to_the_anchors_of_their_own(
        self, make_subject: MakeSubject
    ) -> None:
        action = (
            "A fisherman in a yellow oilskin coat coils a wet rope while the narrator, in a "
            "brown cardigan, watches."
        )
        edits = (
            in_town(action=action)
            | looks_of(TOWN, character=0)
            | looks_of(NARRATOR_COAT, character=1)
            | {
                "characters[1].identity_anchors": {"outfit": "brown cardigan, grey scarf"},
                f"shots[{SECOND_SHOT}].characters": ["fisherman", "narrator"],
                f"shots[{SECOND_SHOT}].looks": ["fisherman-town", "narrator-coat"],
            }
        )

        issues = replaced_outfit(make_subject(edits))

        assert [(issue.path, named_in(issue)) for issue in issues] == [
            ("shots[1].action", "'yellow oilskin coat'"),
            ("shots[1].action", "'brown cardigan'"),
        ]

    def test_a_character_listed_twice_is_told_once(self, make_subject: MakeSubject) -> None:
        edits = in_town() | {f"shots[{SECOND_SHOT}].characters": ["fisherman", "fisherman"]}

        assert paths(replaced_outfit(make_subject(edits))) == ["shots[1].action"]

    def test_a_shot_is_read_beside_a_shot_that_is_not_dressed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = in_town() | {"shots[2].action": "The fisherman, in his yellow oilskin coat, rows."}

        assert paths(replaced_outfit(make_subject(edits))) == ["shots[1].action"]


class TestTheGarmentsOfAnOutfit:
    @pytest.mark.parametrize(
        ("outfit", "text", "named"),
        [
            (
                "yellow oilskin coat, dark trousers",
                "He pulls up his dark trousers.",
                "dark trousers",
            ),
            ("a yellow coat; the green hat", "He wears the green hat.", "green hat"),
            ("grey shirt and blue jeans", "She tugs at her blue jeans.", "blue jeans"),
            (
                "flour-white apron over a grey shirt",
                "He ties a flour white apron.",
                "flour-white apron",
            ),
            ("dark suit with a red tie", "He straightens the red tie.", "red tie"),
            ("sandals, handkerchief", "He drops a handkerchief.", "handkerchief"),
            ("overalls", "He wears overalls.", "overalls"),
            ("yellow coat, the yellow coat", "He wears a yellow coat.", "yellow coat"),
        ],
    )
    def test_an_outfit_is_read_as_the_garments_it_lists(
        self, make_subject: MakeSubject, outfit: str, text: str, named: str
    ) -> None:
        edits = in_town(action=text) | anchored(outfit)

        issue = one(replaced_outfit(make_subject(edits)))

        assert f"names '{named}', clothes of the anchor outfit" in issue.message

    @pytest.mark.parametrize(
        ("outfit", "text"),
        [
            ("sandals", "He wears sand colored shoes."),
            ("overalls", "He stands over all of it."),
            ("straw hat", "A hat of straw lies on the pier."),
        ],
    )
    def test_a_word_inside_another_or_a_garment_said_in_pieces_is_not_the_garment(
        self, make_subject: MakeSubject, outfit: str, text: str
    ) -> None:
        edits = in_town(action=text) | anchored(outfit)

        assert replaced_outfit(make_subject(edits)) == []


class TestWhenThereIsNothingToRead:
    def test_a_package_with_no_generated_shot_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: replaced_outfit(make_subject(base="kitchen"))) == NO_GENERATED_SHOT

    def test_the_example_names_no_look_so_the_check_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: replaced_outfit(make_subject())) == NO_DRESSING

    def test_a_look_for_a_character_the_shot_does_not_list_is_left_to_the_look_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = LOOKS | {"shots[3].looks": ["fisherman-town"]}

        assert skipped(lambda: replaced_outfit(make_subject(edits))) == NO_DRESSING

    @pytest.mark.parametrize("outfit", [None, "", "   "])
    def test_a_character_whose_anchors_hold_no_outfit_has_nothing_to_compare(
        self, make_subject: MakeSubject, outfit: str | None
    ) -> None:
        edits = in_town() | anchored(outfit)

        assert skipped(lambda: replaced_outfit(make_subject(edits))) == NO_DRESSING

    @pytest.mark.parametrize("origin", ["footage", "still", "title"])
    def test_a_shot_that_is_not_generated_has_no_prompt_to_hold_two_outfits(
        self, make_subject: MakeSubject, origin: str
    ) -> None:
        edits = in_town() | {f"shots[{SECOND_SHOT}].origin": origin}

        assert skipped(lambda: replaced_outfit(make_subject(edits))) == NO_DRESSING


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_shots_warns_and_does_not_block(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=in_town())

        status, report, _ = check_at(package, "--stage", "shots")

        assert (status, findings_of(report, "SHT-049")) == (
            EXIT_OK,
            [("shots[1].action", "warning")],
        )

    def test_the_whole_package_is_told_the_same_once(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut(None, edits=in_town()))

        assert findings_of(report, "SHT-049") == [("shots[1].action", "warning")]

    def test_a_package_that_words_the_look_passes_the_stage_and_the_rule_ran(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("shots", edits=in_town(action=CLEAN_ACTION))

        _, report, _ = check_at(package, "--stage", "shots")

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, "SHT-049"), "SHT-049" in ran) == ([], True)

    def test_the_rule_is_due_at_the_shots_stage_and_still_to_come_at_the_bible(
        self, write_cut: WriteCut
    ) -> None:
        _, at, _ = check_at(write_cut("shots"), "--stage", "shots")
        _, earlier, _ = check_at(write_cut("bible"), "--stage", "bible")

        assert ("SHT-049" in due(at), "SHT-049" in earlier["later"]) == (True, True)

    def test_a_footage_piece_is_not_asked_for_it(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut("shots", base="kitchen"), "--stage", "shots")

        assert "SHT-049" not in due(report)
