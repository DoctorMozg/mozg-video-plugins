"""CHR-009: the brief of a generated asset repeats the identity anchors of its character."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.ledger_anchors import Anchor, anchors_of, anchors_verbatim, missing_from
from dramakit.package import Character, IdentityAnchors, Look
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from ledger_docs import Edits, Json, checks_run, finding_of
from look_docs import DRY, LOOKS, TOWN, look_plate, with_plate

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

SEX = "male"
AGE = "late 50s"
HAIR = "short grey hair under a dark wool cap"
OUTFIT = "yellow oilskin coat, dark trousers, rubber boots"
EXPRESSION = "calm and weathered"
ANCHORS = {
    "sex": SEX,
    "age_range": AGE,
    "hair": HAIR,
    "outfit": OUTFIT,
    "base_expression": EXPRESSION,
}
# The brief of the fisherman in the example is the second asset, and a look plate comes third.
BRIEF = "assets[1].brief"
LOOK_BRIEF = "assets[2].brief"
# What a plate of the town look repeats in place of the anchor hair and outfit.
TOWN_WORDS = {"hair": TOWN["hair"], "outfit": TOWN["outfit"]}


def briefed(brief: str | None) -> Edits:
    return {BRIEF: brief}


def brief_with(**changes: str) -> str:
    """The brief of the example, with some anchors put in other words."""
    values = ANCHORS | changes
    return "The fisherman on the same pier in side light, full figure: " + ", ".join(
        values[name] for name in ANCHORS
    )


def another_asset(**fields: object) -> Callable[[list[Json]], list[Json]]:
    """The edit that adds an asset of the fisherman to the example, with these fields changed."""
    extra: Json = {
        "id": "fisherman-close",
        "kind": "character reference",
        "subject_id": "fisherman",
        "brief": "A close portrait.",
        "source": "generate",
    }
    return lambda old: [*old, extra | fields]


def anchored(**anchors: str | None) -> Character:
    return Character(id="hero", name="Hero", identity_anchors=IdentityAnchors(**anchors))


class TestWhatCountsAsRepeated:
    def test_the_example_repeats_every_anchor(self, make_subject: MakeSubject) -> None:
        assert anchors_verbatim(make_subject()) == []

    def test_the_anchors_may_come_in_any_order_among_other_words(
        self, make_subject: MakeSubject
    ) -> None:
        brief = f"Calm and weathered, the fisherman wears {OUTFIT}; {HAIR}; he is {SEX} and {AGE}."

        assert anchors_verbatim(make_subject(briefed(brief))) == []

    @pytest.mark.parametrize(
        "brief",
        [
            pytest.param(brief_with().upper(), id="upper case"),
            pytest.param(brief_with().replace(", ", " - "), id="dashes for commas"),
            pytest.param(brief_with().replace(", ", "\n"), id="line breaks for commas"),
            pytest.param(brief_with().replace(" ", "  "), id="wide spaces"),
            pytest.param(brief_with(base_expression="calm-and-weathered"), id="hyphens"),
        ],
    )
    def test_case_punctuation_and_spacing_do_not_count(
        self, make_subject: MakeSubject, brief: str
    ) -> None:
        assert anchors_verbatim(make_subject(briefed(brief))) == []

    def test_an_anchor_inside_a_longer_phrase_holds(self, make_subject: MakeSubject) -> None:
        brief = brief_with(hair="short grey hair under a dark wool cap pulled low")

        assert anchors_verbatim(make_subject(briefed(brief))) == []

    @pytest.mark.parametrize(
        ("name", "other"),
        [
            pytest.param("sex", "female", id="a word that holds the anchor as a part"),
            pytest.param("age_range", "early 20s", id="another age"),
            pytest.param("hair", "long red hair", id="other hair"),
            pytest.param("outfit", "a blue suit", id="another outfit"),
            pytest.param("base_expression", "angry", id="another expression"),
        ],
    )
    def test_each_anchor_that_is_put_in_other_words_is_missing(
        self, make_subject: MakeSubject, name: str, other: str
    ) -> None:
        issue = one(anchors_verbatim(make_subject(briefed(brief_with(**{name: other})))))

        assert issue.message.endswith(f"word for word: {name} {ANCHORS[name]!r}.")

    def test_several_missing_anchors_are_one_issue_in_the_order_of_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        brief = brief_with(base_expression="angry", sex="female", hair="long red hair")

        issue = one(anchors_verbatim(make_subject(briefed(brief))))

        assert [name for name in ANCHORS if f"{name} '" in issue.message] == [
            "sex",
            "hair",
            "base_expression",
        ]

    @pytest.mark.parametrize(
        ("name", "paraphrase"),
        [
            pytest.param("outfit", "yellow oilskin coat, dark trousers and rubber boots", id="and"),
            pytest.param("hair", "short grey hair beneath a dark wool cap", id="another word"),
            pytest.param("hair", "short grey hair under a dark woolen cap", id="a longer word"),
            pytest.param("hair", "short hair under a dark wool cap", id="a word less"),
            pytest.param("hair", "a dark wool cap over short grey hair", id="the words reordered"),
        ],
    )
    def test_a_paraphrase_is_not_the_anchor(
        self, make_subject: MakeSubject, name: str, paraphrase: str
    ) -> None:
        issue = one(anchors_verbatim(make_subject(briefed(brief_with(**{name: paraphrase})))))

        assert issue.message.endswith(f"word for word: {name} {ANCHORS[name]!r}.")

    def test_an_anchor_stands_in_the_brief_whole_or_not_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        split = f"{SEX}, {AGE}, {OUTFIT}, {EXPRESSION}, short grey hair, a dark wool cap."

        issue = one(anchors_verbatim(make_subject(briefed(split))))

        assert issue.message.endswith(f"word for word: hair {HAIR!r}.")


class TestWhichAnchorsAreRequired:
    def test_the_anchors_come_in_the_order_of_the_contract(self) -> None:
        character = anchored(sex="a", age_range="b", hair="c", outfit="d", base_expression="e")

        assert [each.field for each in anchors_of(character)] == [
            "sex",
            "age_range",
            "hair",
            "outfit",
            "base_expression",
        ]

    @pytest.mark.parametrize("empty", [None, "", "   ", "--", "...", "!?"])
    def test_an_anchor_with_no_words_is_not_required(self, empty: str | None) -> None:
        assert [each.field for each in anchors_of(anchored(sex=empty, hair="grey hair"))] == [
            "hair"
        ]

    def test_a_character_without_anchors_has_none(self) -> None:
        assert anchors_of(Character(id="hero", name="Hero")) == []

    def test_an_anchor_keeps_its_value_as_written_and_its_words_in_lower_case(self) -> None:
        [anchor] = anchors_of(anchored(hair="Short GREY hair, under a cap"))

        assert (anchor.value, anchor.words) == (
            "Short GREY hair, under a cap",
            ("short", "grey", "hair", "under", "a", "cap"),
        )

    def test_a_look_puts_its_outfit_in_place_of_the_anchor_one(self) -> None:
        character = anchored(sex="a", hair="c", outfit="d", base_expression="e")

        found = anchors_of(character, Look(id="suit", outfit="a dark suit"))

        assert [(each.field, each.value) for each in found] == [
            ("sex", "a"),
            ("hair", "c"),
            ("outfit", "a dark suit"),
            ("base_expression", "e"),
        ]

    def test_a_look_that_sets_hair_puts_it_in_place_of_the_anchor_hair_too(self) -> None:
        character = anchored(hair="c", outfit="d")

        found = anchors_of(character, Look(id="suit", outfit="a suit", hair="slicked back"))

        assert [(each.field, each.value) for each in found] == [
            ("hair", "slicked back"),
            ("outfit", "a suit"),
        ]

    def test_a_look_gives_an_outfit_to_a_character_whose_anchors_have_none(self) -> None:
        character = anchored(sex="a", hair="c", base_expression="e")

        found = anchors_of(character, Look(id="suit", outfit="a suit"))

        assert [each.field for each in found] == ["sex", "hair", "outfit", "base_expression"]

    def test_an_outfit_with_no_words_leaves_nothing_to_repeat_in_the_look(self) -> None:
        character = anchored(hair="c", outfit="d")

        found = anchors_of(character, Look(id="bare", outfit="--"))

        assert [each.field for each in found] == ["hair"]

    def test_a_character_without_anchors_has_none_in_a_look_either(self) -> None:
        character = Character(id="hero", name="Hero")

        assert anchors_of(character, Look(id="suit", outfit="a suit")) == []

    def test_only_the_anchors_a_character_has_are_required(self, make_subject: MakeSubject) -> None:
        edits = {"characters[0].identity_anchors": {"hair": HAIR}} | briefed(
            "A man in a dark wool cap."
        )

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.message.endswith(f"word for word: hair {HAIR!r}.")

    @pytest.mark.parametrize("blank", ["  ", "--"])
    def test_an_anchor_with_no_words_in_the_example_is_not_required(
        self, make_subject: MakeSubject, blank: str
    ) -> None:
        edits = {"characters[0].identity_anchors.hair": blank} | briefed(brief_with(hair="bald"))

        assert anchors_verbatim(make_subject(edits)) == []


class TestWhichAssetsAreJudged:
    def test_an_asset_of_a_location_is_not_judged(self, make_subject: MakeSubject) -> None:
        assert anchors_verbatim(make_subject({"assets[0].brief": "Mist over the pier."})) == []

    def test_every_asset_of_the_character_is_judged(self, make_subject: MakeSubject) -> None:
        edits = {"assets[0].subject_id": "fisherman"}

        assert paths(anchors_verbatim(make_subject(edits))) == ["assets[0].brief"]

    def test_a_second_asset_of_the_character_is_judged_on_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets": another_asset()}

        assert paths(anchors_verbatim(make_subject(edits))) == ["assets[2].brief"]

    def test_each_asset_is_judged_against_its_own_brief(self, make_subject: MakeSubject) -> None:
        edits = {"assets": another_asset(brief=brief_with(hair="bald")), BRIEF: "A portrait."}

        assert paths(anchors_verbatim(make_subject(edits))) == [BRIEF, "assets[2].brief"]

    def test_an_asset_is_judged_against_the_anchors_of_its_own_character(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "characters[1].identity_anchors": {"hair": "bald"},
            "assets": another_asset(id="narrator-ref", subject_id="narrator"),
        }

        issue = one(anchors_verbatim(make_subject(edits)))

        assert (issue.path, issue.message.endswith("'narrator' word for word: hair 'bald'.")) == (
            "assets[2].brief",
            True,
        )

    @pytest.mark.parametrize("source", ["user", "library"])
    def test_an_asset_that_is_not_generated_has_no_brief_to_judge(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        edits = {"assets[1].source": source} | briefed("A photo from the harbour.")

        assert anchors_verbatim(make_subject(edits)) == []

    @pytest.mark.parametrize("brief", [None, "", "   \n"])
    def test_an_asset_without_a_brief_is_not_judged(
        self, make_subject: MakeSubject, brief: str | None
    ) -> None:
        assert anchors_verbatim(make_subject(briefed(brief))) == []

    @pytest.mark.parametrize("subject_id", [None, "ghost", "narrator"])
    def test_an_asset_that_shows_no_anchored_character_is_not_judged(
        self, make_subject: MakeSubject, subject_id: str | None
    ) -> None:
        edits = {"assets[1].subject_id": subject_id} | briefed("A portrait.")

        assert anchors_verbatim(make_subject(edits)) == []

    def test_a_character_listed_twice_counts_where_it_is_first_listed(
        self, make_subject: MakeSubject
    ) -> None:
        twin = {"id": "fisherman", "name": "Twin", "identity_anchors": {"hair": "bald"}}
        edits = {"characters": lambda old: [*old, twin]} | briefed(brief_with(hair="bald"))

        assert paths(anchors_verbatim(make_subject(edits))) == [BRIEF]


class TestTheBriefOfALookPlate:
    def test_it_repeats_the_look_outfit_and_hair_in_place_of_the_anchor_ones(
        self, make_subject: MakeSubject
    ) -> None:
        brief = brief_with(**TOWN_WORDS)
        edits = {**LOOKS, **with_plate(TOWN, brief=brief)}

        assert anchors_verbatim(make_subject(edits)) == []

    def test_a_brief_that_keeps_the_anchor_outfit_and_hair_lacks_the_look_ones(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, brief=brief_with())}

        issue = one(anchors_verbatim(make_subject(edits)))

        assert (issue.path, issue.message) == (
            LOOK_BRIEF,
            "The brief of asset 'fisherman-town-ref' does not repeat the identity anchors of "
            "'fisherman' in the look 'fisherman-town' word for word: "
            "hair 'combed back, no cap', outfit 'dark wool suit'.",
        )

    def test_the_quote_names_where_each_missing_anchor_is_written(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, brief="A man.")}

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.quote == (
            f"{LOOK_BRIEF} is 'A man.' and it lacks characters[0].identity_anchors.sex, "
            "characters[0].identity_anchors.age_range, characters[0].looks[1].hair, "
            "characters[0].looks[1].outfit, characters[0].identity_anchors.base_expression"
        )

    def test_the_fix_gives_the_words_of_the_look_in_place_of_the_anchor_ones(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, brief=brief_with(base_expression="angry"))}

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.suggested_fix == (
            "Add to the brief of 'fisherman-town-ref', word for word: "
            "'combed back, no cap'; 'dark wool suit'; 'calm and weathered'."
        )

    def test_a_look_that_sets_no_hair_leaves_the_anchor_hair_to_repeat(
        self, make_subject: MakeSubject
    ) -> None:
        held = brief_with(outfit=DRY["outfit"])
        lost = brief_with(outfit=DRY["outfit"], hair="long red hair")

        assert anchors_verbatim(make_subject({**LOOKS, **with_plate(DRY, brief=held)})) == []
        issue = one(anchors_verbatim(make_subject({**LOOKS, **with_plate(DRY, brief=lost)})))
        assert issue.message.endswith(f"word for word: hair {HAIR!r}.")
        assert issue.quote.endswith("and it lacks characters[0].identity_anchors.hair")

    def test_the_plate_of_the_character_is_still_judged_by_the_anchor_outfit(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **briefed(brief_with(**TOWN_WORDS))}

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.path == BRIEF
        assert issue.quote.endswith(
            "characters[0].identity_anchors.hair, characters[0].identity_anchors.outfit"
        )

    def test_the_build_anchor_is_repeated_in_a_look_plate_like_in_any_other(
        self, make_subject: MakeSubject
    ) -> None:
        build = "a head shorter than the boat"
        edits = {
            **LOOKS,
            "characters[0].identity_anchors.build": build,
            **briefed(brief_with() + f", {build}"),
            **with_plate(TOWN, brief=brief_with(**TOWN_WORDS)),
        }

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.path == LOOK_BRIEF
        assert issue.message.endswith(f"word for word: build {build!r}.")

    def test_each_look_plate_is_judged_against_its_own_look(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            "assets": lambda old: [
                *old,
                look_plate(DRY, brief=brief_with(**TOWN_WORDS)),
                look_plate(TOWN, brief=brief_with(**TOWN_WORDS)),
            ],
        }

        issue = one(anchors_verbatim(make_subject(edits)))

        assert issue.path == LOOK_BRIEF
        assert "the look 'fisherman-dry'" in issue.message

    def test_a_supplied_photo_of_a_look_has_no_brief_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, source="user", brief="A photo from the quay.")}

        assert anchors_verbatim(make_subject(edits)) == []

    def test_a_look_of_a_character_without_anchors_is_not_judged(
        self, make_subject: MakeSubject
    ) -> None:
        coat = {"id": "narrator-coat", "outfit": "a long coat"}
        edits = {
            "characters[1].looks": [coat],
            "assets": another_asset(id="coat-ref", subject_id="narrator-coat", brief="A coat."),
        }

        assert anchors_verbatim(make_subject(edits)) == []

    def test_the_looks_of_a_character_listed_twice_count_with_the_first_record(
        self, make_subject: MakeSubject
    ) -> None:
        twin = {
            "id": "fisherman",
            "name": "Twin",
            "identity_anchors": {"hair": "bald"},
            "looks": [{"id": "twin-robe", "outfit": "a robe"}],
        }
        edits = {
            "characters": lambda old: [*old, twin],
            "assets": another_asset(id="robe-ref", subject_id="twin-robe", brief="A robe."),
        }

        assert anchors_verbatim(make_subject(edits)) == []


class TestWhatCannotBeJudged:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"characters[0].identity_anchors": None}, id="no anchors"),
            pytest.param({"characters[0].identity_anchors": {}}, id="an empty set of anchors"),
            pytest.param({"characters[0].identity_anchors": {"hair": " "}}, id="a blank anchor"),
            pytest.param({"characters": []}, id="no characters"),
        ],
    )
    def test_a_package_where_no_character_has_anchors_is_not_judged_clean(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        with pytest.raises(Unavailable, match="no character carries identity anchors to repeat"):
            anchors_verbatim(make_subject(edits))

    def test_anchors_with_no_asset_to_show_the_character_are_clean(
        self, make_subject: MakeSubject
    ) -> None:
        assert anchors_verbatim(make_subject({"assets": []})) == []


class TestMissingFrom:
    HAIR_ANCHOR = Anchor(field="hair", value="Grey hair", words=("grey", "hair"))

    def test_an_empty_brief_has_none_of_the_anchors(self) -> None:
        assert missing_from("", [self.HAIR_ANCHOR]) == [self.HAIR_ANCHOR]

    def test_no_anchors_are_never_missing(self) -> None:
        assert missing_from("Anything at all.", []) == []

    def test_the_words_must_stand_next_to_each_other(self) -> None:
        assert missing_from("grey, long hair", [self.HAIR_ANCHOR]) == [self.HAIR_ANCHOR]

    def test_the_run_may_end_the_brief(self) -> None:
        assert missing_from("A man with grey hair", [self.HAIR_ANCHOR]) == []

    def test_the_run_may_start_the_brief(self) -> None:
        assert missing_from("Grey hair, a cap", [self.HAIR_ANCHOR]) == []

    def test_the_anchors_that_stand_in_the_brief_are_left_out(self) -> None:
        cap = Anchor(field="outfit", value="a cap", words=("a", "cap"))

        assert missing_from("Grey hair under red cap", [self.HAIR_ANCHOR, cap]) == [cap]

    def test_an_anchor_with_no_words_is_refused(self) -> None:
        with pytest.raises(ValueError, match="the anchor 'hair' has no words to look for"):
            Anchor(field="hair", value="--", words=())


class TestTheIssue:
    def test_one_missing_anchor_is_named_with_its_character_asset_and_place(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(anchors_verbatim(make_subject(briefed(brief_with(hair="bald")))))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "assets[1].brief",
            "The brief of asset 'fisherman-ref' does not repeat the identity anchors of "
            "'fisherman' word for word: hair 'short grey hair under a dark wool cap'.",
            "assets[1].brief is 'The fisherman on the same pier in side light, full figure: male, "
            "late 50s, bald, yellow oilskin c...' and it lacks characters[0].identity_anchors.hair",
            "Add to the brief of 'fisherman-ref', word for word: "
            "'short grey hair under a dark wool cap'.",
        )

    def test_several_missing_anchors_are_listed_in_the_message_the_quote_and_the_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(anchors_verbatim(make_subject(briefed("A portrait."))))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The brief of asset 'fisherman-ref' does not repeat the identity anchors of "
            "'fisherman' word for word: sex 'male', age_range 'late 50s', hair 'short grey hair "
            "under a dark wool cap', outfit 'yellow oilskin coat, dark trousers, rubber boots', "
            "base_expression 'calm and weathered'.",
            "assets[1].brief is 'A portrait.' and it lacks characters[0].identity_anchors.sex, "
            "characters[0].identity_anchors.age_range, characters[0].identity_anchors.hair, "
            "characters[0].identity_anchors.outfit, characters[0].identity_anchors.base_expression",
            "Add to the brief of 'fisherman-ref', word for word: 'male'; 'late 50s'; "
            "'short grey hair under a dark wool cap'; "
            "'yellow oilskin coat, dark trousers, rubber boots'; 'calm and weathered'.",
        )

    def test_the_quote_names_the_place_of_the_character_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"characters": lambda old: list(reversed(old))} | briefed("A portrait.")

        issue = one(anchors_verbatim(make_subject(edits)))

        assert "characters[1].identity_anchors.sex" in issue.quote

    def test_the_path_names_the_place_of_the_asset_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets": lambda old: list(reversed(old))} | {"assets[0].brief": "A portrait."}

        assert paths(anchors_verbatim(make_subject(edits))) == ["assets[0].brief"]

    def test_the_anchors_are_cut_short_in_the_message_and_whole_in_the_fix(
        self, make_subject: MakeSubject
    ) -> None:
        long = "a very long and detailed description of the hair that goes on and on and on"
        edits = {"characters[0].identity_anchors.hair": long} | briefed("A portrait.")

        issue = one(anchors_verbatim(make_subject(edits)))

        assert (long in issue.message, repr(long) in (issue.suggested_fix or "")) == (False, True)

    def test_the_fix_is_a_mechanical_one(self, make_subject: MakeSubject) -> None:
        issue = one(anchors_verbatim(make_subject(briefed("A portrait."))))

        assert issue.fix_kind is FixKind.MECHANICAL


class TestInTheCheckRun:
    def test_the_example_runs_the_check_and_finds_nothing(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package()

        assert status == 0
        assert "ledger.anchors_verbatim" in checks_run(report)

    def test_a_missing_anchor_is_a_warning_that_does_not_block(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(briefed("A portrait."))

        found = finding_of(report, "CHR-009")
        assert (status, found["severity"], found["path"], report["summary"]["blocking"]) == (
            0,
            "warning",
            BRIEF,
            0,
        )

    def test_a_look_plate_that_lacks_the_look_outfit_is_a_warning_at_its_brief(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package({**LOOKS, **with_plate(TOWN, brief=brief_with())})

        found = finding_of(report, "CHR-009")
        assert (status, found["severity"], found["path"]) == (0, "warning", LOOK_BRIEF)

    def test_the_footage_example_does_not_run_the_check(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="kitchen")

        assert "ledger.anchors_verbatim" not in checks_run(report)
