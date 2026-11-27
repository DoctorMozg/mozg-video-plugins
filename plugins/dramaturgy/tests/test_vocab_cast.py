"""CHR-001 to CHR-005: what the cast checks flag and what they let through."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.vocab_cast import name_key
from issue_docs import paths, skipped
from vocab_docs import MakeSubject, add_character, cue_place, found, script_with

EXISTS = "vocab.characters_exist"
IDENTICAL = "vocab.names_identical"
ANCHORS = "vocab.anchors_complete"
HOOK = "vocab.silhouette_hook_filled"
PROP = "vocab.prop_independence_reason"

CURLY_APOSTROPHE = chr(0x2019)
FIVE_ANCHORS = "sex, age_range, hair, outfit, base_expression"

NO_REFERENCE = "no shot, narration line or speaker cue of the package refers to a character"
NO_DRAWN_CHARACTER = (
    "no declared character is placed in a generated or still shot or has an identity anchor"
)
NO_INDEPENDENT_PROP = "no prop of the package is marked independent"


class TestNameKey:
    @pytest.mark.parametrize(
        ("written", "key"),
        [
            ("The fisherman", "fisherman"),
            ("THE FISHERMAN", "fisherman"),
            ("old_man", "old man"),
            ("Old-Man", "old man"),
            ("  Old   Man ", "old man"),
            ("O'Brien", "o'brien"),
            (f"O{CURLY_APOSTROPHE}Brien", "o'brien"),
            ("The", "the"),
            ("Theodore", "theodore"),
            ("", ""),
        ],
    )
    def test_case_separators_and_a_leading_the_do_not_tell_two_spellings_apart(
        self, written: str, key: str
    ) -> None:
        assert name_key(written) == key


class TestCharactersExist:
    def test_the_harbour_example_refers_only_to_characters_it_declares(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(EXISTS, make_subject()) == []

    def test_the_kitchen_example_refers_to_no_character_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(EXISTS, make_subject(base="kitchen"))) == NO_REFERENCE

    def test_a_shot_that_places_nobody_declared_is_flagged_at_that_entry(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].characters": ["fisherman", "ghost"]})

        [issue] = found(EXISTS, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].characters[1]",
            "Shot 's02' places 'ghost', who is not in the character list.",
            "shots[1].characters[1] is 'ghost', and no entry of characters[] has that id or name",
            FixKind.CREATIVE,
            "Declare the character in characters[], or name one that is declared.",
        )

    def test_a_narration_line_spoken_by_nobody_declared_is_flagged_at_its_speaker(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration[0].speaker_ref": "ghost"})

        [issue] = found(EXISTS, subject)

        assert (issue.path, issue.message) == (
            "narration[0].speaker_ref",
            "Narration line 'narration_s01' is spoken by 'ghost', "
            "who is not in the character list.",
        )

    def test_a_narration_line_with_no_speaker_refers_to_nobody(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(EXISTS, make_subject({"narration[0].speaker_ref": None})) == []

    def test_a_package_with_no_character_list_flags_the_shots_that_name_a_character(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters": []})

        assert paths(found(EXISTS, subject)) == [
            "shots[1].characters[0]",
            "shots[2].characters[0]",
            "narration[0].speaker_ref",
        ]

    def test_a_speaker_of_the_script_that_no_character_has_the_name_of_is_flagged_at_its_cue(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script=script_with("NARRATOR (V.O.)", "WITNESS"))

        [issue] = found(EXISTS, subject)

        assert (issue.path, issue.message, issue.quote) == (
            cue_place(1),
            "The script gives lines to 'WITNESS', who is not in the character list.",
            f"{cue_place(1)} is 'WITNESS', and no entry of characters[] has that id or name",
        )

    @pytest.mark.parametrize(
        "cue", ["THE FISHERMAN", "@Fisherman", "FISHERMAN (O.S.)", "@narrator"]
    )
    def test_a_cue_is_the_name_or_the_id_of_a_character_in_any_case_with_or_without_the(
        self, make_subject: MakeSubject, cue: str
    ) -> None:
        assert found(EXISTS, make_subject(script=script_with(cue))) == []

    @pytest.mark.parametrize("cue", ["C9", "ABCD"])
    def test_a_cue_may_be_the_id_or_the_name_of_a_character_whichever_the_two_differ(
        self, make_subject: MakeSubject, cue: str
    ) -> None:
        subject = make_subject(add_character(id="c9", name="Abcd"), script=script_with(cue))

        assert (found(EXISTS, subject), found(IDENTICAL, subject)) == ([], [])

    @pytest.mark.parametrize("cue", ["O'BRIEN", f"O{CURLY_APOSTROPHE}BRIEN", "THE O'BRIEN"])
    def test_a_cue_is_the_declared_name_whichever_apostrophe_it_is_typed_with(
        self, make_subject: MakeSubject, cue: str
    ) -> None:
        subject = make_subject(add_character(id="c9", name="O'Brien"), script=script_with(cue))

        assert (found(EXISTS, subject), found(IDENTICAL, subject)) == ([], [])

    def test_a_speaker_is_reported_once_where_the_script_first_writes_the_cue(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script=script_with("WITNESS", "FISHERMAN", "@witness"))

        assert paths(found(EXISTS, subject)) == [cue_place(0)]

    def test_a_package_that_keeps_no_cast_leaves_the_cues_of_its_script_free(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen", script=script_with("NARRATOR (V.O.)", "WITNESS"))

        assert skipped(lambda: found(EXISTS, subject)) == NO_REFERENCE

    def test_a_cue_spelled_like_a_declared_name_is_left_to_the_spelling_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(EXISTS, make_subject(script=script_with("FISHERMEN"))) == []

    def test_what_is_found_comes_in_the_order_of_shots_then_narration_then_script(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"shots[0].characters": ["ghost"], "narration[0].speaker_ref": "ghost"},
            script=script_with("WITNESS"),
        )

        assert paths(found(EXISTS, subject)) == [
            "shots[0].characters[0]",
            "narration[0].speaker_ref",
            cue_place(0),
        ]


class TestNamesIdentical:
    def test_the_harbour_example_spells_every_name_one_way(self, make_subject: MakeSubject) -> None:
        assert found(IDENTICAL, make_subject()) == []

    def test_the_kitchen_example_names_no_character_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(IDENTICAL, make_subject(base="kitchen"))) == NO_REFERENCE

    @pytest.mark.parametrize(
        "written", ["Fisherman", "the fisherman", "the_fisherman", "FISHERMAN"]
    )
    def test_an_id_written_in_another_case_or_form_is_flagged_with_a_mechanical_fix(
        self, make_subject: MakeSubject, written: str
    ) -> None:
        subject = make_subject({"shots[1].characters": [written]})

        [issue] = found(IDENTICAL, subject)

        assert (issue.path, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].characters[0]",
            FixKind.MECHANICAL,
            "Write 'fisherman', the id of 'The fisherman'.",
        )

    @pytest.mark.parametrize("written", ["abcd", "C9", "The_C9"])
    def test_an_id_that_is_the_name_or_the_id_of_a_character_in_another_form_is_mechanical(
        self, make_subject: MakeSubject, written: str
    ) -> None:
        subject = make_subject(
            {**add_character(id="c9", name="Abcd"), "shots[0].characters": [written]}
        )

        [issue] = found(IDENTICAL, subject)

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.MECHANICAL,
            "Write 'c9', the id of 'Abcd'.",
        )

    def test_the_other_check_does_not_report_what_this_one_does(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].characters": ["Fisherman"]})

        assert found(EXISTS, subject) == []

    def test_an_id_with_a_typo_is_flagged_with_a_fix_for_a_person_to_confirm(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(IDENTICAL, make_subject({"shots[1].characters": ["fishermen"]}))

        assert (issue.message, issue.quote, issue.fix_kind) == (
            "Shot 's02' places 'fishermen', but the character list spells the name "
            "'The fisherman' (id 'fisherman').",
            "shots[1].characters[0] is 'fishermen', which is no id or name of characters[] "
            "and is spelled like 'The fisherman'",
            FixKind.CREATIVE,
        )

    def test_a_speaker_of_a_narration_line_is_held_to_the_spelling_of_the_list_too(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(IDENTICAL, make_subject({"narration[0].speaker_ref": "Narrator"}))

        assert (issue.path, issue.message) == (
            "narration[0].speaker_ref",
            "Narration line 'narration_s01' is spoken by 'Narrator', but the character list "
            "spells the name 'The narrator' (id 'narrator').",
        )

    def test_a_cue_with_a_typo_is_flagged_at_its_line_with_a_fix_for_a_person_to_choose(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script=script_with("NARRATOR (V.O.)", "FISHERMEN"))

        [issue] = found(IDENTICAL, subject)

        assert (issue.path, issue.message, issue.fix_kind, issue.suggested_fix) == (
            cue_place(1),
            "The script gives lines to 'FISHERMEN', but the character list spells the name "
            "'The fisherman' (id 'fisherman').",
            FixKind.CREATIVE,
            "Write the cue as the character list spells the name, 'The fisherman', "
            "or correct the character list.",
        )

    def test_a_nickname_is_a_second_spelling_of_the_name(self, make_subject: MakeSubject) -> None:
        subject = make_subject(add_character(id="elias", name="Elias"), script=script_with("ELI"))

        assert paths(found(IDENTICAL, subject)) == [cue_place(0)]

    def test_a_wrong_cue_written_in_two_cases_is_reported_once_at_its_first_line(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            script=script_with("FISHERMEN", "FISHERMAN", "FISHERMAN", "@Fishermen")
        )

        assert paths(found(IDENTICAL, subject)) == [cue_place(0)]

    def test_two_different_wrong_spellings_are_reported_each_at_its_own_line(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(script=script_with("FISHERMEN", "FISHERMANN"))

        assert paths(found(IDENTICAL, subject)) == [cue_place(0), cue_place(1)]

    def test_two_characters_that_share_a_spelling_are_named_by_the_one_declared_first(
        self, make_subject: MakeSubject
    ) -> None:
        both = {
            "characters": lambda old: [
                *old,
                {"id": "c8", "name": "Abcd"},
                {"id": "abcd", "name": "Other"},
            ]
        }
        subject = make_subject(both, script=script_with("ABCE"))

        [issue] = found(IDENTICAL, subject)

        assert "spells the name 'Abcd' (id 'c8')." in issue.message

    def test_a_cue_of_nobody_alike_is_left_to_the_existence_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(IDENTICAL, make_subject(script=script_with("WITNESS"))) == []

    @pytest.mark.parametrize(
        ("name", "cue", "spelling_and_existence"),
        [
            ("Abcd", "ABCE", (1, 0)),
            ("Abcdefg", "ABXDEFZ", (0, 1)),
            ("Abc", "ABD", (0, 1)),
            ("Abcd", "XYZW", (0, 1)),
        ],
        ids=["three quarters alike", "five sevenths alike", "two thirds alike", "nothing alike"],
    )
    def test_two_names_are_one_name_spelled_twice_from_a_similarity_of_three_quarters(
        self,
        make_subject: MakeSubject,
        name: str,
        cue: str,
        spelling_and_existence: tuple[int, int],
    ) -> None:
        subject = make_subject(add_character(id="c9", name=name), script=script_with(cue))

        assert (len(found(IDENTICAL, subject)), len(found(EXISTS, subject))) == (
            spelling_and_existence
        )

    def test_a_package_that_keeps_no_cast_has_no_name_to_spell_differently(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen", script=script_with("FISHERMEN"))

        assert skipped(lambda: found(IDENTICAL, subject)) == NO_REFERENCE


class TestAnchorsComplete:
    def test_the_harbour_example_gives_every_placed_character_all_five_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(ANCHORS, make_subject()) == []

    def test_the_kitchen_example_draws_no_character_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: found(ANCHORS, subject)) == NO_DRAWN_CHARACTER

    def test_a_placed_character_with_an_anchor_missing_is_flagged_with_the_shots_that_place_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters[0].identity_anchors.hair": None})

        [issue] = found(ANCHORS, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "characters[0].identity_anchors",
            "Character 'fisherman', placed in shots 's02', 's03', lacks identity anchors: hair.",
            f"characters[0].identity_anchors must hold {FIVE_ANCHORS}, and hair is empty; "
            "the check holds characters placed in generated or still shots "
            "(a character seen only in footage is not held to this)",
            FixKind.CREATIVE,
            "Fill every anchor, so the character looks the same in each generated shot.",
        )

    def test_several_missing_anchors_are_listed_in_the_order_of_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "characters[0].identity_anchors.outfit": None,
                "characters[0].identity_anchors.sex": "  ",
            }
        )

        [issue] = found(ANCHORS, subject)

        assert (
            "lacks identity anchors: sex, outfit." in issue.message,
            ", and sex, outfit are empty;" in issue.quote,
        ) == (True, True)

    def test_a_character_with_no_anchors_at_all_lacks_all_five(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(ANCHORS, make_subject({"characters[0].identity_anchors": None}))

        assert f"lacks identity anchors: {FIVE_ANCHORS}." in issue.message

    def test_a_character_no_shot_places_is_not_held_to_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(add_character(id="extra", name="Extra"))

        assert found(ANCHORS, subject) == []

    def test_a_character_seen_only_in_footage_is_not_held_to_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "characters[0].identity_anchors": None,
                "shots[1].origin": "footage",
                "shots[2].origin": "footage",
            }
        )

        assert skipped(lambda: found(ANCHORS, subject)) == NO_DRAWN_CHARACTER

    def test_a_still_shot_counts_as_a_place_where_the_character_is_drawn(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "characters[0].identity_anchors": None,
                "shots[1].origin": "still",
                "shots[2].origin": "footage",
            }
        )

        [issue] = found(ANCHORS, subject)

        assert "placed in shots 's02'," in issue.message

    def test_a_title_card_is_no_place_where_a_character_is_drawn(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "characters[0].identity_anchors": None,
                "shots[1].origin": "title",
                "shots[2].origin": "title",
            }
        )

        assert skipped(lambda: found(ANCHORS, subject)) == NO_DRAWN_CHARACTER

    def test_a_long_list_of_shots_is_cut_short_and_counted(self, make_subject: MakeSubject) -> None:
        more = {
            "shots": lambda old: [
                *old,
                *({**old[1], "id": f"x{n}", "order": 5 + n} for n in range(3)),
            ]
        }
        subject = make_subject({**more, "characters[0].identity_anchors": None})

        [issue] = found(ANCHORS, subject)

        assert "placed in shots 's02', 's03', 'x0', 'x1' and 1 more," in issue.message

    def test_exactly_four_shots_are_listed_without_a_count(self, make_subject: MakeSubject) -> None:
        more = {
            "shots": lambda old: [
                *old,
                {**old[1], "id": "x0", "order": 5},
                {**old[1], "id": "x1", "order": 6},
            ]
        }
        subject = make_subject({**more, "characters[0].identity_anchors": None})

        [issue] = found(ANCHORS, subject)

        assert "placed in shots 's02', 's03', 'x0', 'x1', lacks" in issue.message

    def test_each_character_with_a_gap_gets_its_own_finding_at_its_own_entry(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **add_character(id="mara", name="Mara"),
                "shots[0].characters": ["mara"],
                "characters[0].identity_anchors.hair": None,
            }
        )

        assert paths(found(ANCHORS, subject)) == [
            "characters[0].identity_anchors",
            "characters[2].identity_anchors",
        ]


class TestSilhouetteHookFilled:
    def test_the_harbour_example_gives_every_placed_character_a_hook(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(HOOK, make_subject()) == []

    def test_the_kitchen_example_draws_no_character_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(HOOK, make_subject(base="kitchen"))) == NO_DRAWN_CHARACTER

    @pytest.mark.parametrize("blank", [None, "", "   "])
    def test_a_placed_character_without_a_hook_is_flagged_at_that_field(
        self, make_subject: MakeSubject, blank: str | None
    ) -> None:
        subject = make_subject({"characters[0].silhouette_hook": blank})

        [issue] = found(HOOK, subject)

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "characters[0].silhouette_hook",
            "Character 'fisherman', placed in shots 's02', 's03', has no silhouette hook.",
            "characters[0].silhouette_hook is empty; the check holds characters placed in "
            "generated or still shots (a character seen only in footage is not held to this)",
            "Name one shape, object or clothing colour that tells the character apart at a glance.",
        )

    def test_a_character_no_shot_places_needs_no_hook(self, make_subject: MakeSubject) -> None:
        assert found(HOOK, make_subject(add_character(id="extra", name="Extra"))) == []

    def test_a_character_seen_only_in_footage_needs_no_hook(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "characters[0].identity_anchors": None,
                "characters[0].silhouette_hook": None,
                "shots[1].origin": "footage",
                "shots[2].origin": "footage",
            }
        )

        assert skipped(lambda: found(HOOK, subject)) == NO_DRAWN_CHARACTER

    def test_a_character_drawn_in_one_shot_and_filmed_in_another_needs_a_hook(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"characters[0].silhouette_hook": None, "shots[1].origin": "footage"}
        )

        [issue] = found(HOOK, subject)

        assert "placed in shots 's03'," in issue.message


class TestPropIndependenceReason:
    def test_the_harbour_example_gives_a_reason_for_every_independent_prop(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(PROP, make_subject()) == []

    def test_the_kitchen_example_marks_no_prop_independent_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(PROP, make_subject(base="kitchen"))) == NO_INDEPENDENT_PROP

    @pytest.mark.parametrize("blank", [None, "", "  "])
    def test_an_independent_prop_without_a_reason_is_flagged_at_the_reason(
        self, make_subject: MakeSubject, blank: str | None
    ) -> None:
        [issue] = found(PROP, make_subject({"props[0].reason": blank}))

        assert (issue.path, issue.message, issue.quote) == (
            "props[0].reason",
            "Prop 'boat' is marked independent but does not say why.",
            "props[0].independent is true and props[0].reason is empty",
        )

    @pytest.mark.parametrize("independent", [False, None])
    def test_a_prop_not_marked_independent_needs_no_reason_and_leaves_the_check_skipped(
        self, make_subject: MakeSubject, independent: bool | None
    ) -> None:
        subject = make_subject({"props[0].independent": independent, "props[0].reason": None})

        assert skipped(lambda: found(PROP, subject)) == NO_INDEPENDENT_PROP

    def test_the_fix_names_the_four_reasons_a_prop_may_have(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(PROP, make_subject({"props[0].reason": None}))

        assert issue.suggested_fix == (
            "State why the prop needs an identity of its own: it acts, changes state, "
            "passes between hands or recurs across shots."
        )
