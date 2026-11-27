"""CHR-033: an object the story names in more than one place has no prop in the bible."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.subject import Unavailable
from issue_docs import one, paths
from vocab_docs import MakeSubject, add_character, found

RECURRING = "vocab.recurring_objects"
OAR = {"id": "oar", "name": "Spare oar", "independent": True, "reason": "it recurs"}
# The example's rope is already said by the spec of the boat, so the oar is the missing prop.
OAR_TWICE = {
    "shots[2].action": "The fisherman steps into the small blue boat, an oar across his knees.",
    "shots[3].action": "The boat drifts out through the harbour mouth beside the oar.",
}


class TestAnObjectNamedAgainAndAgain:
    def test_an_oar_that_two_shots_name_and_no_prop_declares_is_a_warning(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(RECURRING, make_subject(OAR_TWICE)))

        assert issue.path == "shots[2].action"
        assert "'oar'" in issue.message
        assert "shots[2].action" in (issue.quote or "")
        assert "shots[3].action" in (issue.quote or "")
        assert issue.fix_kind is FixKind.CREATIVE
        assert "props" in (issue.suggested_fix or "")

    def test_declaring_the_object_as_a_prop_clears_the_warning(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**OAR_TWICE, "props": lambda old: [*old, OAR]})

        assert found(RECURRING, subject) == []

    def test_an_object_named_in_one_place_only_needs_no_prop(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**OAR_TWICE, "shots[3].action": "The boat drifts out through the harbour mouth."}

        assert found(RECURRING, make_subject(edits)) == []

    def test_the_beats_count_before_any_shot_exists(self, make_subject: MakeSubject) -> None:
        edits = {
            "script.beats[0].anchor": "A man carries a lantern.",
            "script.beats[1].anchor": "He hangs the lantern.",
        }

        issues = found(RECURRING, make_subject(edits))

        assert paths(issues)[0] == "script.beats[0].anchor"
        assert any("'lantern'" in issue.message for issue in issues)

    @pytest.mark.parametrize(
        "text",
        [
            "The dancer rolls one shoulder.",
            "The cup stands still.",
            "The lamp glowing, the fan hovers.",
            "The stall shutter turned, the till closed.",
        ],
        ids=["body word", "verb and adverb", "-ing behind a word and a verb", "past forms"],
    )
    def test_a_verb_an_adverb_or_a_body_word_is_no_object(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        edits = {"shots[2].action": text, "shots[3].action": text}

        assert found(RECURRING, make_subject(edits)) == []

    @pytest.mark.parametrize("prop", ["briefcase", "railing", "shards"])
    def test_a_prop_right_after_its_determiner_is_still_named(
        self, make_subject: MakeSubject, prop: str
    ) -> None:
        edits = {
            "shots[2].action": f"She grips the {prop}.",
            "shots[3].action": f"He looks at the {prop}.",
        }

        issue = one(found(RECURRING, make_subject(edits)))

        assert f"'{prop}'" in issue.message

    def test_a_word_the_bible_already_holds_is_no_missing_prop(
        self, make_subject: MakeSubject
    ) -> None:
        # The rope is named by three shots, and the spec of the boat says it.
        assert found(RECURRING, make_subject()) == []

    def test_a_character_added_to_the_cast_is_not_asked_for_as_a_prop(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **add_character(id="harbourmaster", name="Harbourmaster", role="keeper"),
            "shots[1].action": "The fisherman coils a rope for the harbourmaster.",
            "shots[2].action": "The fisherman waves to the harbourmaster.",
        }

        issues = found(RECURRING, make_subject(edits))

        assert not any("harbourmaster" in issue.message for issue in issues)

    def test_a_place_with_no_spec_waits_for_its_own_finding_first(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**OAR_TWICE, "locations[0].spec": ""})

        with pytest.raises(Unavailable, match="CHR-020"):
            found(RECURRING, subject)
