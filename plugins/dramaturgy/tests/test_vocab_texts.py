"""SHT-018 and SHT-019: cuts and legible text that a generated shot describes."""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.subject import Unavailable
from issue_docs import paths, skipped
from vocab_docs import MakeSubject, found

CUTS = "vocab.internal_cuts"
TEXT = "vocab.in_frame_text"
GENERATOR = "brief.generator_profile"
NO_GENERATED_SHOT = "no shot of the package is generated"
LEFT_QUOTE = chr(0x201C)
RIGHT_QUOTE = chr(0x201D)
CURLY_APOSTROPHE = chr(0x2019)
SIX_WORDS = "Closed for the season by order"
FIVE_WORDS = "Closed for the season now"
SPACED_DASHES = "Closed - for the season - now"


def beats(count: int) -> list[str]:
    return [f"beat {number}" for number in range(count)]


def cutting(text: str = "Wide on the pier. Cut to a close-up of the rope.") -> dict[str, object]:
    """An edit for the second shot: 10 s, three beats and a cut named in its action."""
    return {
        "shots[1].planned_s": 10,
        "shots[1].causal_beats": beats(3),
        "shots[1].action": text,
    }


def overlay(**fields: object) -> dict[str, object]:
    """An edit that adds a text overlay on the first shot of the example after the caption."""
    made = {"id": "o2", "kind": "on_screen_text", "text": SIX_WORDS, "shot_id": "s01", **fields}
    return {"overlays": lambda old: [*old, made]}


def showing(words: str, verb: str = "reads") -> str:
    return f'A weathered sign {verb} "{words}" above the door.'


@pytest.fixture
def no_cuts(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator that documents no internal cut."""
    return with_generator(shipped_catalog, internal_cut_min_s=None)


@pytest.fixture
def two_words(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator that keeps text legible for two words at most."""
    return with_generator(shipped_catalog, in_frame_text_max_words=2)


class TestInternalCuts:
    def test_an_example_names_no_cut_inside_a_shot(self, make_subject: MakeSubject) -> None:
        assert found(CUTS, make_subject()) == []

    def test_a_short_shot_that_packs_beats_and_names_a_cut_is_flagged_at_the_words(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(CUTS, make_subject(cutting()))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].action",
            "Shot 's02' cuts inside one generation ('Cut to') with 3 causal beats in 10 s, but "
            "the generator profile seedance-2.5@1 documents internal cuts from 13 s.",
            "shots[1].action says 'Cut to', the shot packs 3 causal beats in 10 s, and "
            "seedance-2.5@1 documents internal cuts from 13 s",
            FixKind.CREATIVE,
            "Split the shot at each cut into shots of their own, or plan it at 13 s or more.",
        )

    @pytest.mark.parametrize(("seconds", "flagged"), [(12, 1), (13, 0), (14, 0), (4, 1)])
    def test_the_shortest_shot_that_may_cut_is_the_one_the_profile_documents(
        self, make_subject: MakeSubject, seconds: int, flagged: int
    ) -> None:
        subject = make_subject({**cutting(), "shots[1].planned_s": seconds})

        assert len(found(CUTS, subject)) == flagged

    def test_a_profile_that_documents_no_cut_flags_a_shot_of_any_length(
        self, make_subject: MakeSubject, no_cuts: Catalog
    ) -> None:
        subject = make_subject({**cutting(), "shots[1].planned_s": 30}, catalog=no_cuts)

        [issue] = found(CUTS, subject)

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "Shot 's02' cuts inside one generation ('Cut to') with 3 causal beats in 30 s, but "
            "the generator profile seedance-2.5@1 documents no internal cut.",
            "shots[1].action says 'Cut to', the shot packs 3 causal beats in 30 s, and "
            "seedance-2.5@1 documents no internal cut",
            "Split the shot at each cut into shots of their own.",
        )

    @pytest.mark.parametrize(
        "phrase",
        [
            "cut to",
            "Cuts to",
            "CUT BETWEEN",
            "cutting between",
            "cuts away to",
            "cut back to",
            "smash cut",
            "match cut",
            "jump-cut",
            "cross cut",
            "crosscutting",
            "cross-cutting",
            "match cuts",
            "jump cuts",
            "smash cuts",
            "intercut",
            "intercuts",
            "intercutting",
            "Cut at 4 s",
            "cut at 4s",
            "cuts at 2.5 seconds",
            "cutting at 4 sec",
            "cut at 0:04",
        ],
    )
    def test_each_way_the_vendor_guide_names_a_cut_is_found(
        self, make_subject: MakeSubject, phrase: str
    ) -> None:
        subject = make_subject(cutting(f"The pier at dawn, then {phrase} the rope."))

        assert paths(found(CUTS, subject)) == ["shots[1].action"]

    def test_a_cut_placed_on_a_second_is_quoted_with_its_second(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(cutting("The pier at dawn. Cut at 4 s. The rope runs out."))

        [issue] = found(CUTS, subject)

        assert issue.quote.startswith("shots[1].action says 'Cut at 4 s'")

    @pytest.mark.parametrize(
        "text",
        [
            "He cuts the rope with a knife.",
            "The knife cuts through the mist of the morning.",
            "A cut finger drips on the pier.",
            "He is cutting the net loose.",
            "A haircut for the fisherman.",
            "The cutter leaves the pier.",
            "He cuts at 3 ropes with a knife.",
            "The knife cuts at the rope.",
            "Cut at dawn the next net.",
        ],
    )
    def test_the_verb_cut_in_its_plain_senses_is_no_editing_cut(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        assert found(CUTS, make_subject(cutting(text))) == []

    def test_one_beat_does_not_pack_the_shot_though_a_cut_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**cutting(), "shots[1].causal_beats": beats(1)})

        assert found(CUTS, subject) == []

    def test_beats_that_are_only_spaces_do_not_count(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**cutting(), "shots[1].causal_beats": ["a beat", " ", ""]})

        assert found(CUTS, subject) == []

    def test_several_beats_without_a_cut_are_the_budget_checks_business(
        self, make_subject: MakeSubject, no_cuts: Catalog
    ) -> None:
        subject = make_subject(cutting("He coils the rope and steps aboard."), catalog=no_cuts)

        assert found(CUTS, subject) == []

    @pytest.mark.parametrize(
        "field", ["action", "start_state", "end_state", "causal_beats[1]", "camera.note"]
    )
    def test_a_cut_named_in_any_description_or_the_camera_note_is_found_there(
        self, make_subject: MakeSubject, field: str
    ) -> None:
        subject = make_subject(
            {**cutting("Plain action."), f"shots[1].{field}": "then cut to rope"}
        )

        assert paths(found(CUTS, subject)) == [f"shots[1].{field}"]

    def test_a_shot_that_names_a_cut_twice_is_flagged_once_at_the_first_place(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **cutting("Cut to the rope, cut to the boat."),
                "shots[1].end_state": "cut to dusk",
                "shots[1].camera.note": "cut to the rope at once",
            }
        )

        assert paths(found(CUTS, subject)) == ["shots[1].action"]

    def test_a_shot_with_no_camera_at_all_is_read_from_its_descriptions(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**cutting(), "shots[1].camera": None})

        assert paths(found(CUTS, subject)) == ["shots[1].action"]

    def test_the_camera_note_is_read_after_the_descriptions(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**cutting("Plain action."), "shots[1].camera.note": "cut to the rope at once"}
        )

        [issue] = found(CUTS, subject)

        assert issue.quote.startswith("shots[1].camera.note says 'cut to'")

    def test_a_shot_with_no_camera_note_is_read_from_its_descriptions_alone(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**cutting("Plain action."), "shots[1].camera.note": None})

        assert found(CUTS, subject) == []

    def test_every_shot_that_cuts_is_flagged_in_list_order(self, make_subject: MakeSubject) -> None:
        later = {
            "shots[3].planned_s": 8,
            "shots[3].causal_beats": beats(2),
            "shots[3].action": "Match cut to the harbour mouth.",
        }

        assert paths(found(CUTS, make_subject({**later, **cutting()}))) == [
            "shots[1].action",
            "shots[3].action",
        ]

    def test_a_cut_named_in_a_shot_the_generator_does_not_make_is_not_judged_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                GENERATOR: "seedance-2.5@1",
                "shots[0].causal_beats": beats(3),
                "shots[0].action": "Cut to the rope.",
            },
            base="kitchen",
        )

        assert skipped(lambda: found(CUTS, subject)) == NO_GENERATED_SHOT

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(CUTS, make_subject({GENERATOR: None}))


class TestInFrameTextInOverlays:
    def test_an_example_keeps_its_text_within_the_limit(self, make_subject: MakeSubject) -> None:
        assert found(TEXT, make_subject()) == []

    def test_a_long_text_over_a_generated_shot_that_is_not_added_in_post_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(TEXT, make_subject(overlay()))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "overlays[1].rendered_in",
            "Overlay 'o2' puts 6 words of text inside the generated frame of shot 's01', and "
            "the generator profile seedance-2.5@1 keeps text legible up to 5 words.",
            "overlays[1].text has 6 words and overlays[1].rendered_in is not post; "
            "seedance-2.5@1 has in_frame_text_max_words 5",
            FixKind.MECHANICAL,
            "Set overlays[1].rendered_in to post, so the text is added after generation.",
        )

    @pytest.mark.parametrize(
        ("text", "flagged"), [(FIVE_WORDS, 0), (SIX_WORDS, 1), ("", 0), (SPACED_DASHES, 0)]
    )
    def test_the_limit_of_the_profile_is_inclusive_and_a_lone_dash_is_no_word(
        self, make_subject: MakeSubject, text: str, flagged: int
    ) -> None:
        assert len(found(TEXT, make_subject(overlay(text=text)))) == flagged

    def test_the_limit_is_the_one_the_profile_gives(
        self, make_subject: MakeSubject, two_words: Catalog
    ) -> None:
        subject = make_subject(overlay(text="Closed for good"), catalog=two_words)

        [issue] = found(TEXT, subject)

        assert "puts 3 words" in issue.message

    @pytest.mark.parametrize("rendered", [None, "generation"])
    def test_a_long_text_that_is_not_added_in_post_is_in_the_frame_whatever_is_written(
        self, make_subject: MakeSubject, rendered: str | None
    ) -> None:
        subject = make_subject(overlay(rendered_in=rendered))

        assert paths(found(TEXT, subject)) == ["overlays[1].rendered_in"]

    def test_a_long_text_added_in_post_is_not_in_the_frame(self, make_subject: MakeSubject) -> None:
        assert found(TEXT, make_subject(overlay(rendered_in="post"))) == []

    def test_a_title_is_held_like_text_on_screen(self, make_subject: MakeSubject) -> None:
        assert paths(found(TEXT, make_subject(overlay(kind="title")))) == [
            "overlays[1].rendered_in"
        ]

    def test_a_caption_is_never_in_the_frame(self, make_subject: MakeSubject) -> None:
        assert found(TEXT, make_subject(overlay(kind="caption"))) == []

    def test_text_over_a_shot_the_generator_does_not_make_is_not_in_a_generated_frame(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", **overlay(shot_id="f01")}, base="kitchen"
        )

        assert skipped(lambda: found(TEXT, subject)) == NO_GENERATED_SHOT

    def test_text_that_belongs_to_a_range_and_to_no_shot_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(overlay(shot_id=None, range_s={"start_s": 0, "end_s": 3}))

        assert found(TEXT, subject) == []

    def test_text_over_a_shot_the_package_does_not_have_is_left_to_the_reference_checks(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(TEXT, make_subject(overlay(shot_id="s99"))) == []

    def test_every_long_text_is_flagged_in_list_order(self, make_subject: MakeSubject) -> None:
        both = {
            "overlays": lambda old: [
                *old,
                {"id": "o2", "kind": "title", "text": SIX_WORDS, "shot_id": "s01"},
                {"id": "o3", "kind": "title", "text": SIX_WORDS, "shot_id": "s02"},
            ]
        }

        assert paths(found(TEXT, make_subject(both))) == [
            "overlays[1].rendered_in",
            "overlays[2].rendered_in",
        ]

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(TEXT, make_subject({GENERATOR: None}))


class TestInFrameTextInDescriptions:
    def test_a_sign_with_a_long_text_in_the_action_is_flagged_at_the_action(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].action": showing(SIX_WORDS)})

        [issue] = found(TEXT, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].action",
            "Shot 's02' puts 6 words of text in frame ('Closed for the season by order'), and "
            "the generator profile seedance-2.5@1 keeps text legible up to 5 words.",
            "shots[1].action has the text 'Closed for the season by order' (6 words) after "
            "'reads', and seedance-2.5@1 has in_frame_text_max_words 5",
            FixKind.CREATIVE,
            "Cut the text to 5 words or fewer, or leave it out of the picture and add it as "
            "an overlay in post.",
        )

    def test_a_text_within_the_limit_is_left_alone(self, make_subject: MakeSubject) -> None:
        assert found(TEXT, make_subject({"shots[1].action": showing(FIVE_WORDS)})) == []

    @pytest.mark.parametrize(
        "verb",
        [
            "reads",
            "read",
            "reading",
            "written",
            "printed",
            "spelled",
            "spelling",
            "labelled",
            "labeled",
            "captioned",
            "titled",
            "inscribed",
            "stamped",
            "lettered",
            "READS",
        ],
    )
    def test_each_word_that_puts_a_text_on_a_surface_is_found(
        self, make_subject: MakeSubject, verb: str
    ) -> None:
        subject = make_subject({"shots[1].action": showing(SIX_WORDS, verb)})

        assert paths(found(TEXT, subject)) == ["shots[1].action"]

    def test_a_text_in_curly_quotes_is_found_too(self, make_subject: MakeSubject) -> None:
        action = f"A sign that reads {LEFT_QUOTE}{SIX_WORDS}{RIGHT_QUOTE} hangs there."

        assert paths(found(TEXT, make_subject({"shots[1].action": action}))) == ["shots[1].action"]

    def test_the_words_of_a_person_between_quotes_are_speech_and_not_text_in_frame(
        self, make_subject: MakeSubject
    ) -> None:
        action = f'He shouts "{SIX_WORDS}" across the water.'

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_a_quote_far_from_the_word_that_puts_it_on_a_surface_is_not_that_text(
        self, make_subject: MakeSubject
    ) -> None:
        far = f'The sign reads nothing at all and the old man then says "{SIX_WORDS}" to the boy.'

        assert found(TEXT, make_subject({"shots[1].action": far})) == []

    @pytest.mark.parametrize("field", ["action", "start_state", "end_state", "causal_beats[0]"])
    def test_a_long_text_in_any_description_of_the_shot_is_found_there(
        self, make_subject: MakeSubject, field: str
    ) -> None:
        subject = make_subject({f"shots[1].{field}": showing(SIX_WORDS)})

        assert paths(found(TEXT, subject)) == [f"shots[1].{field}"]

    def test_only_the_first_long_text_of_a_field_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        action = f'{showing(SIX_WORDS)} A banner reads "{SIX_WORDS} again" over it.'

        [issue] = found(TEXT, make_subject({"shots[1].action": action}))

        assert "(6 words)" in issue.quote

    def test_a_short_text_before_a_long_one_does_not_hide_the_long_one(
        self, make_subject: MakeSubject
    ) -> None:
        action = f'A plate reads "OPEN" and a banner reads "{SIX_WORDS}".'

        [issue] = found(TEXT, make_subject({"shots[1].action": action}))

        assert "(6 words)" in issue.quote

    @pytest.mark.parametrize("apostrophe", ["'", CURLY_APOSTROPHE])
    def test_words_joined_by_hyphens_or_apostrophes_count_once(
        self, make_subject: MakeSubject, apostrophe: str
    ) -> None:
        action = showing(f"Harbour-master{apostrophe}s 24-hour desk is closed")

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_a_name_joined_by_underscores_counts_once(self, make_subject: MakeSubject) -> None:
        action = showing("OPEN_24H_ONLY_NOW_PLEASE_COME_IN")

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_words_set_apart_by_a_double_dash_count_apart(self, make_subject: MakeSubject) -> None:
        action = showing("Closed--for the season by order")

        assert paths(found(TEXT, make_subject({"shots[1].action": action}))) == ["shots[1].action"]

    def test_a_text_is_read_where_the_word_that_puts_it_on_a_surface_is_a_few_words_before(
        self, make_subject: MakeSubject
    ) -> None:
        action = f'A sign reads, in large red letters, "{SIX_WORDS}".'

        assert paths(found(TEXT, make_subject({"shots[1].action": action}))) == ["shots[1].action"]

    @pytest.mark.parametrize("lead", ["The spreading crowd shouts", "The readers shout"])
    def test_a_word_that_only_holds_the_verb_inside_it_is_not_that_verb(
        self, make_subject: MakeSubject, lead: str
    ) -> None:
        action = f'{lead} "{SIX_WORDS}" over the water.'

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_an_empty_pair_of_quotes_after_the_verb_does_not_borrow_the_next_quote(
        self, make_subject: MakeSubject
    ) -> None:
        action = 'A sign reads "" and then a man in the harbour says "Closed".'

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_a_short_text_in_curly_quotes_does_not_swallow_the_speech_that_follows(
        self, make_subject: MakeSubject
    ) -> None:
        action = (
            f"A plate reads {LEFT_QUOTE}OPEN{RIGHT_QUOTE} and he shouts "
            f"{LEFT_QUOTE}{SIX_WORDS}{RIGHT_QUOTE} at the boats."
        )

        assert found(TEXT, make_subject({"shots[1].action": action})) == []

    def test_a_text_the_camera_is_told_to_reach_is_in_the_frame_too(
        self, make_subject: MakeSubject
    ) -> None:
        note = f'push in until the sign reads "{SIX_WORDS}"'

        subject = make_subject({"shots[1].camera.note": note})

        assert paths(found(TEXT, subject)) == ["shots[1].camera.note"]

    def test_a_shot_with_no_camera_is_read_from_its_descriptions(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].camera": None, "shots[1].action": showing(SIX_WORDS)})

        assert paths(found(TEXT, subject)) == ["shots[1].action"]

    def test_a_shot_with_two_long_texts_in_two_fields_is_flagged_in_reading_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[1].end_state": showing(SIX_WORDS),
                "shots[1].action": showing(SIX_WORDS),
                "shots[1].camera.note": f'until it reads "{SIX_WORDS}"',
            }
        )

        assert paths(found(TEXT, subject)) == [
            "shots[1].action",
            "shots[1].end_state",
            "shots[1].camera.note",
        ]

    def test_a_long_text_in_a_shot_the_generator_does_not_make_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", "shots[2].action": showing(SIX_WORDS)}, base="kitchen"
        )

        assert skipped(lambda: found(TEXT, subject)) == NO_GENERATED_SHOT

    def test_the_overlays_come_before_the_descriptions_in_what_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**overlay(), "shots[1].action": showing(SIX_WORDS)})

        assert paths(found(TEXT, subject)) == ["overlays[1].rendered_in", "shots[1].action"]
