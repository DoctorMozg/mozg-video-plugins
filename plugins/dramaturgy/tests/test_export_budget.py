"""The size of a prompt, in characters: over the soft budget a prompt is left whole and warned
about (SHT-089); past the ceiling the exporter leaves out, in this order, the light, the sizes and
what the pictures repeat. The anchors of the people, the place and the style are never cut, so a
prompt may stay over.
"""

from __future__ import annotations

import pytest
from dramakit.export_budget import PROMPT_CEILING_CHARS, REFERENCE_TAKE_CHARS
from export_docs import Json, MakeSubject, plan_of, request
from frame_docs import ON_FRAME

BUILD = "short and stocky, a head shorter than an average man"
STYLE_MARK = "photographed like a calm documentary"
LIGHT_MARK = "low sun through thin mist"


def padding(word: str, count: int) -> str:
    return " ".join(f"{word}{number}" for number in range(count))


# About 8,000 characters each: past the ceiling on their own. The build and the style are anchors
# the trim keeps; the light goes.
LONG_BUILD: Json = {"characters[0].identity_anchors.build": f"{BUILD}, {padding('lanky', 1000)}"}
LONG_STYLE: Json = {"brief.style_line": f"Soft dawn light, {STYLE_MARK}, {padding('grain', 1000)}"}
LONG_LIGHT: Json = {"locations[0].lighting": f"{LIGHT_MARK}, {padding('glow', 1000)}"}
LONG_ACTION: Json = {"shots[1].action": padding("rope", 1000)}


def prompt_of(make_subject: MakeSubject, *edits: Json, shot: str = "s02") -> str:
    merged: Json = {}
    for each in edits:
        merged.update(each)
    return str(request(plan_of(make_subject, merged), shot)["input"]["prompt"])


class TestATakeOnReferences:
    def test_a_prompt_within_the_budget_is_left_as_it_is(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, {"characters[0].identity_anchors.build": BUILD})

        assert BUILD in prompt
        assert "rubber boots" in prompt

    def test_a_prompt_over_the_budget_but_under_the_ceiling_is_left_whole(
        self, make_subject: MakeSubject
    ) -> None:
        light = {"locations[0].lighting": f"{LIGHT_MARK}, {padding('glow', 300)}"}

        prompt = prompt_of(make_subject, light)

        assert REFERENCE_TAKE_CHARS < len(prompt) <= PROMPT_CEILING_CHARS
        assert "glow299" in prompt

    def test_the_light_goes_first_past_the_ceiling(self, make_subject: MakeSubject) -> None:
        style = {"brief.style_line": f"Soft dawn light, {STYLE_MARK}, {padding('grain', 40)}"}

        prompt = prompt_of(make_subject, LONG_LIGHT, style)

        assert len(prompt) <= PROMPT_CEILING_CHARS
        assert "glow0" not in prompt
        assert LIGHT_MARK not in prompt
        assert "Setting: Fishing harbour" in prompt
        assert "grain39" in prompt

    def test_a_long_build_is_kept_whole_and_the_prompt_stays_over(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, LONG_BUILD)

        assert "lanky999" in prompt
        assert len(prompt) > PROMPT_CEILING_CHARS

    def test_a_prompt_that_stays_over_keeps_every_word_of_the_story_and_the_style(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, LONG_ACTION, LONG_STYLE)

        assert "rope999" in prompt
        assert "grain999" in prompt
        assert len(prompt) > PROMPT_CEILING_CHARS

    def test_the_request_records_the_characters_and_the_words_it_sent(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, LONG_BUILD), "s02")
        prompt = str(sent["input"]["prompt"])

        assert sent["context"]["prompt_chars"] == len(prompt)
        assert sent["context"]["prompt_words"] == len(prompt.split())

    @pytest.mark.parametrize(("over", "trimmed"), [(0, False), (1, True)])
    def test_a_prompt_of_exactly_the_ceiling_is_left_whole(
        self, make_subject: MakeSubject, over: int, trimmed: bool
    ) -> None:
        base = len(prompt_of(make_subject, {"locations[0].lighting": "x"}))
        size = PROMPT_CEILING_CHARS - base + 1 + over
        light = "glow0" + "w" * (size - len("glow0"))

        prompt = prompt_of(make_subject, {"locations[0].lighting": light})

        assert ("glow0" not in prompt) is trimmed

    def test_a_trim_is_told_in_a_note(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {**LONG_LIGHT, **LONG_STYLE})

        [note] = [each for each in export.notes if "s02" in each.text and "ceiling" in each.text]
        assert str(PROMPT_CEILING_CHARS) in note.text
        assert "characters" in note.text
        assert "the light" in note.text
        assert "the style" not in note.text

    def test_a_prompt_that_needs_no_trim_has_no_note(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {})

        assert [each for each in export.notes if "ceiling" in each.text] == []


class TestAFirstFrame:
    def frame_prompt(self, make_subject: MakeSubject, *edits: Json) -> str:
        return prompt_of(make_subject, ON_FRAME, *edits, shot="frame-1")

    def test_a_frame_within_the_budget_keeps_its_style(self, make_subject: MakeSubject) -> None:
        assert STYLE_MARK in self.frame_prompt(make_subject)

    def test_a_frame_that_stays_over_keeps_its_style_and_its_anchors_whole(
        self, make_subject: MakeSubject
    ) -> None:
        bulky = {"characters[0].identity_anchors.build": padding("lanky", 1000)}
        style = {"brief.style_line": f"High-contrast black-and-white, {padding('grain', 20)}"}

        export = plan_of(make_subject, {**ON_FRAME, **bulky, **style})
        prompt = str(request(export, "frame-1")["input"]["prompt"])

        assert "grain19" in prompt
        assert "lanky999" in prompt
        assert len(prompt) > PROMPT_CEILING_CHARS

    def test_a_trim_is_told_in_a_note_that_says_the_frame_is_still_over(
        self, make_subject: MakeSubject
    ) -> None:
        bulky = {"characters[0].identity_anchors.build": padding("lanky", 1000)}

        export = plan_of(make_subject, {**ON_FRAME, **bulky})

        [note] = [
            each for each in export.notes if "frame-1" in each.text and "ceiling" in each.text
        ]
        assert str(PROMPT_CEILING_CHARS) in note.text
        assert "still over" in note.text
