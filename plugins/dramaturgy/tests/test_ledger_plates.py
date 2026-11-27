"""CHR-017 and CHR-018: a plate brief has no style line and repeats the spec of its subject."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.ledger_plates import plate_style_line, specs_verbatim
from issue_docs import one, paths, skipped
from look_docs import looks_of
from package_docs import MakeSubject, boat_plate, dropping

STYLE = (
    "Soft dawn light and low mist, muted blues with one yellow accent, "
    "photographed like a calm documentary."
)
BOAT = "weathered clinker-built dinghy, faded blue, a coil of rope in the bow"
HARBOUR = "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour mouth"
NO_PLATE = "no asset of the package is to be generated from a brief"
NO_STYLE = "the brief has no style line to look for in a plate brief"
NO_SPEC = "no asset to generate shows a location or a prop that has a spec"
SETTLE = (
    "Settle the state words in the spec of '{subject}' first (CHR-019), then add the spec to "
    "the brief of '{asset}', word for word."
)


class TestAPlateBriefWithTheStyleLine:
    def test_the_harbour_example_leaves_the_style_line_to_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        assert plate_style_line(make_subject()) == []

    def test_the_kitchen_example_generates_nothing_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: plate_style_line(make_subject(base="kitchen"))) == NO_PLATE

    def test_a_brief_with_no_style_line_has_nothing_to_look_for_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(dropping("brief", "style_line"))

        assert skipped(lambda: plate_style_line(subject)) == NO_STYLE

    def test_a_style_line_of_blanks_is_no_style_line(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"brief.style_line": " . "})

        assert skipped(lambda: plate_style_line(subject)) == NO_STYLE

    def test_a_plate_brief_that_ends_with_the_style_line_is_a_finding_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[1].brief": f"The fisherman on the pier. {STYLE}"})

        issue = one(plate_style_line(subject))

        assert (issue.path, issue.message) == (
            "assets[1].brief",
            "The brief of asset 'fisherman-ref' repeats the style line of the brief, "
            "which the plan appends to every plate prompt.",
        )

    @pytest.mark.parametrize(
        "spelling",
        [
            STYLE.lower(),
            STYLE.upper(),
            STYLE.replace(",", "").replace(".", ""),
            STYLE.replace(" ", "  "),
        ],
    )
    def test_case_punctuation_and_the_width_of_spaces_do_not_hide_it(
        self, make_subject: MakeSubject, spelling: str
    ) -> None:
        subject = make_subject({"assets[0].brief": f"A harbour. {spelling}"})

        assert paths(plate_style_line(subject)) == ["assets[0].brief"]

    def test_the_style_line_in_the_middle_of_a_brief_counts_too(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": f"A harbour. {STYLE} With a pier."})

        assert paths(plate_style_line(subject)) == ["assets[0].brief"]

    def test_part_of_the_style_line_is_not_the_style_line(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"assets[0].brief": "A harbour in soft dawn light and low mist."})

        assert plate_style_line(subject) == []

    def test_the_words_of_the_style_line_in_another_order_are_not_the_style_line(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": "A calm documentary, like a photograph."})

        assert plate_style_line(subject) == []

    def test_the_quote_gives_the_brief_and_the_style_line_and_the_fix_takes_it_out(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "brief.style_line": "Warm film grain.",
                "assets[1].brief": "The fisherman. Warm film grain.",
            }
        )

        issue = one(plate_style_line(subject))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[1].brief is 'The fisherman. Warm film grain.' and it holds "
            "brief.style_line 'Warm film grain.'",
            FixKind.MECHANICAL,
            "Take the style line out of the brief of 'fisherman-ref'.",
        )

    def test_every_brief_that_repeats_it_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": STYLE, "assets[1].brief": STYLE})

        assert paths(plate_style_line(subject)) == ["assets[0].brief", "assets[1].brief"]

    def test_an_asset_that_is_supplied_has_no_prompt_to_hold_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"assets[0].source": "user", "assets[0].file": "a.png", "assets[0].brief": STYLE}
        )

        assert plate_style_line(subject) == []


class TestAPlateBriefThatRepeatsTheSpec:
    def test_the_harbour_example_repeats_the_spec_of_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        assert specs_verbatim(make_subject()) == []

    def test_the_kitchen_example_has_no_place_or_prop_to_show_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: specs_verbatim(make_subject(base="kitchen"))) == NO_SPEC

    def test_a_plate_of_a_character_is_left_to_the_anchor_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].subject_id": None})

        assert skipped(lambda: specs_verbatim(subject)) == NO_SPEC

    def test_a_brief_that_leaves_out_the_spec_is_a_finding_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": "Wide harbour at dawn, low mist, flat water."})

        issue = one(specs_verbatim(subject))

        assert (issue.path, issue.message) == (
            "assets[0].brief",
            "The brief of asset 'harbour-plate' does not repeat the spec of 'harbour' word for "
            "word: 'small stone harbour with a wooden pier, moored fishing bo...'.",
        )

    def test_a_paraphrase_is_not_the_spec(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {"assets[0].brief": "A small harbour of stone with a pier of wood and fishing boats."}
        )

        assert paths(specs_verbatim(subject)) == ["assets[0].brief"]

    def test_the_quote_names_the_field_that_holds_the_spec_and_the_fix_gives_it_back(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": "Wide harbour."})

        issue = one(specs_verbatim(subject))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[0].brief is 'Wide harbour.' and it lacks locations[0].spec",
            FixKind.MECHANICAL,
            f"Add to the brief of 'harbour-plate', word for word: '{HARBOUR}'.",
        )

    @pytest.mark.parametrize(
        "spelling",
        [HARBOUR.upper(), HARBOUR.replace(",", ";"), HARBOUR + "."],
    )
    def test_case_and_punctuation_are_not_words(
        self, make_subject: MakeSubject, spelling: str
    ) -> None:
        subject = make_subject({"assets[0].brief": f"Wide view: {spelling} Low sun."})

        assert specs_verbatim(subject) == []

    def test_a_spec_cut_in_two_by_other_words_is_not_repeated(
        self, make_subject: MakeSubject
    ) -> None:
        cut_in_two = HARBOUR.replace("wooden pier", "wooden old pier")
        subject = make_subject({"assets[0].brief": cut_in_two})

        assert paths(specs_verbatim(subject)) == ["assets[0].brief"]

    def test_the_plate_of_a_prop_is_read_against_the_spec_of_the_prop(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(boat_plate("A small boat on a plain ground."))

        issue = one(specs_verbatim(subject))

        assert (issue.path, issue.quote) == (
            "assets[2].brief",
            "assets[2].brief is 'A small boat on a plain ground.' and it lacks props[0].spec",
        )

    def test_the_plate_of_a_prop_that_repeats_the_spec_passes(
        self, make_subject: MakeSubject
    ) -> None:
        assert specs_verbatim(make_subject(boat_plate(f"One object alone: {BOAT}."))) == []

    def test_an_id_that_a_character_and_a_prop_share_names_neither_and_is_left_to_the_id_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"props": lambda old: [*old, {**old[0], "id": "fisherman"}]})

        assert specs_verbatim(subject) == []

    def test_an_id_that_a_look_and_a_prop_share_names_neither_and_is_left_to_the_id_check(
        self, make_subject: MakeSubject
    ) -> None:
        coat = {"id": "boat", "outfit": "a long coat"}

        assert specs_verbatim(make_subject(looks_of(coat) | boat_plate("b"))) == []

    def test_an_id_that_two_props_share_names_neither_of_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**boat_plate("b"), "props": lambda old: [*old, old[0]]}

        assert specs_verbatim(make_subject(edits)) == []

    def test_a_place_or_prop_with_no_spec_has_nothing_to_repeat(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"locations[0].spec": None})

        assert skipped(lambda: specs_verbatim(subject)) == NO_SPEC

    def test_a_place_whose_spec_has_no_words_has_nothing_to_repeat(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"locations[0].spec": " - "})

        assert skipped(lambda: specs_verbatim(subject)) == NO_SPEC

    def test_an_asset_with_no_brief_is_left_to_the_source_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": None, "assets[1].subject_id": None})

        assert skipped(lambda: specs_verbatim(subject)) == NO_SPEC

    def test_an_asset_that_is_supplied_is_not_a_prompt(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {
                "assets[0].source": "user",
                "assets[0].file": "a.png",
                "assets[0].brief": "x",
                **boat_plate(BOAT),
            }
        )

        assert specs_verbatim(subject) == []

    def test_every_plate_that_lacks_its_spec_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].brief": "a", **boat_plate("b")})

        assert paths(specs_verbatim(subject)) == ["assets[0].brief", "assets[2].brief"]


class TestTheFixForASpecThatNamesAState:
    @pytest.mark.parametrize(
        "state", ["an open gate", "a lit lantern", "dust on the pier", "wet planks"]
    )
    def test_the_fix_settles_the_state_first_and_does_not_copy_it(
        self, make_subject: MakeSubject, state: str
    ) -> None:
        subject = make_subject(
            {"locations[0].spec": f"{HARBOUR}, {state}", "assets[0].brief": "Wide harbour."}
        )

        issue = one(specs_verbatim(subject))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            SETTLE.format(subject="harbour", asset="harbour-plate"),
        )

    def test_the_fix_of_a_prop_names_the_prop_and_its_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"props[0].spec": f"{BOAT}, a net lying on the thwart", **boat_plate("A boat.")}

        issue = one(specs_verbatim(make_subject(edits)))

        assert issue.suggested_fix == SETTLE.format(subject="boat", asset="boat-ref")

    def test_the_finding_still_says_what_the_brief_lacks(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {"locations[0].spec": f"{HARBOUR}, an open gate", "assets[0].brief": "Wide harbour."}
        )

        issue = one(specs_verbatim(subject))

        assert (issue.path, issue.quote) == (
            "assets[0].brief",
            "assets[0].brief is 'Wide harbour.' and it lacks locations[0].spec",
        )

    def test_a_brief_that_repeats_a_spec_with_a_state_is_left_to_the_state_rule(
        self, make_subject: MakeSubject
    ) -> None:
        spec = f"{HARBOUR}, an open gate"
        subject = make_subject({"locations[0].spec": spec, "assets[0].brief": f"View: {spec}."})

        assert specs_verbatim(subject) == []

    def test_a_spec_cleared_of_its_state_is_copied_as_it_stands(
        self, make_subject: MakeSubject
    ) -> None:
        old = HARBOUR.replace("moored", "an open gate, moored")
        subject = make_subject({"locations[0].spec": HARBOUR, "assets[0].brief": f"View: {old}."})

        issue = one(specs_verbatim(subject))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.MECHANICAL,
            f"Add to the brief of 'harbour-plate', word for word: '{HARBOUR}'.",
        )
