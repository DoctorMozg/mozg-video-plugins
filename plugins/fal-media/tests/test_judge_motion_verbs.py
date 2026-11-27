"""The verbs of a touch with an effect: the shipped list, how a text is matched, a bad file."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path

import pytest
from falkit.judge_motion_verbs import (
    CONTACT_VERBS_PATH,
    ContactVerbs,
    ContactVerbsError,
    ContactWords,
    shipped_contact_verbs,
)
from falkit.strict_json import read_json_file

Json = dict[str, object]
GOOD: Json = {
    "schema_version": 1,
    "decided_on": "2026-11-04",
    "what": "verbs of a touch",
    "classes": [
        {
            "name": "hit",
            "breaks": False,
            "source": "a verb class",
            "url": "https://example.org/hit",
            "fetched_on": "2026-11-04",
            "left_out": "none",
            "verbs": {"kick": ["kick", "kicks", "kicked"]},
        },
        {
            "name": "break",
            "breaks": True,
            "source": "a verb class",
            "url": "https://example.org/break",
            "fetched_on": "2026-11-04",
            "left_out": "none",
            "verbs": {"break": ["break", "breaks", "broke"]},
        },
    ],
}


def changed(path: str, value: object) -> Json:
    """The good document with the value at `classes.N.key` (or a top key) replaced."""
    document = copy.deepcopy(GOOD)
    keys = path.split(".")
    target: object = document
    for key in keys[:-1]:
        target = target[int(key)] if isinstance(target, list) else target[key]  # type: ignore[index]
    target[keys[-1]] = value  # type: ignore[index]
    return document


@pytest.fixture
def verbs() -> ContactVerbs:
    return ContactVerbs.parse(GOOD)


class TestTheShippedList:
    def test_it_reads_and_each_class_names_its_source_and_the_day_it_was_fetched(self) -> None:
        document = read_json_file(CONTACT_VERBS_PATH, "contact verbs data")
        classes = document["classes"]  # type: ignore[index]

        assert shipped_contact_verbs().decided_on == date(2026, 11, 4)
        assert {each["url"].startswith("https://verbs.colorado.edu/") for each in classes} == {True}

    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("she kicks the door", ContactWords(("kicks",), False)),
            ("he shoves the cart into the wall", ContactWords(("shoves",), False)),
            ("the boy throws a stone", ContactWords(("throws",), False)),
            ("the vase shatters on the floor", ContactWords(("shatters",), True)),
            ("she swings the bat into the pane, which bursts", ContactWords(("bursts",), True)),
            ("she struck the bell and it cracked", ContactWords(("struck", "cracked"), True)),
        ],
    )
    def test_a_hit_a_push_a_throw_and_a_break_are_found(
        self, text: str, found: ContactWords
    ) -> None:
        assert shipped_contact_verbs().found_in(text) == found

    @pytest.mark.parametrize(
        "text",
        [
            "she walks to the window",
            "he taps the glass",
            "a tear runs down her cheek",
            "they stop dead on the same beat",
            "a thin splinter of mirror settles",
            "small figures stand in every piece of the cracked web",
        ],
    )
    def test_a_text_with_no_touch_of_force_finds_none(self, text: str) -> None:
        assert shipped_contact_verbs().found_in(text) is None


class TestMatching:
    def test_words_are_found_whole_in_any_case_once_each_in_their_order(
        self, verbs: ContactVerbs
    ) -> None:
        found = verbs.found_in("Kicked at breakfast, she kicks it, it BREAKS, kicked again")

        assert found == ContactWords(("kicked", "kicks", "breaks"), True)

    def test_a_text_of_verbs_that_break_nothing_breaks_nothing(self, verbs: ContactVerbs) -> None:
        assert verbs.found_in("she kicks the ball") == ContactWords(("kicks",), False)

    def test_a_text_without_one_finds_none(self, verbs: ContactVerbs) -> None:
        assert verbs.found_in("she waits by the door") is None

    @pytest.mark.parametrize(
        "text", ["a kick", "the kicks", "every break", "Her kick", "its broke frame"]
    )
    def test_a_word_after_an_article_or_a_possessive_reads_as_a_noun(
        self, verbs: ContactVerbs, text: str
    ) -> None:
        assert verbs.found_in(text) is None

    def test_the_same_word_where_a_verb_stands_is_found(self, verbs: ContactVerbs) -> None:
        assert verbs.found_in("the kick lands and she kicks") == ContactWords(("kicks",), False)

    def test_what_is_no_text_is_refused(self, verbs: ContactVerbs) -> None:
        with pytest.raises(ValueError, match="text must be a text, got 3"):
            verbs.found_in(3)  # type: ignore[arg-type]


class TestABadFile:
    @pytest.mark.parametrize(
        ("document", "problem"),
        [
            (changed("schema_version", 2), "schema_version: must be 1, got 2"),
            (changed("classes", []), "classes: must be a list of classes"),
            (changed("classes.0.breaks", "no"), "classes[0]/breaks: must be true or false"),
            (changed("classes.0.url", "http://example.org"), "classes[0]/url: must be an https"),
            (changed("classes.0.fetched_on", "4 Nov"), "classes[0]/fetched_on: must be a date"),
            (changed("classes.0.verbs", {}), "classes[0]/verbs: must name at least one verb"),
            (changed("classes.0.verbs", {"kick": []}), "classes[0]/verbs/kick: must list its"),
            (
                changed("classes.0.verbs", {"kick": ["Kick"]}),
                "classes[0]/verbs/kick: a form is one lowercase word, got 'Kick'",
            ),
            (
                changed("classes.1.verbs", {"break": ["kicks"]}),
                "classes[1]/verbs/break: 'kicks' is listed twice",
            ),
            (changed("classes.0.left_out", " "), "classes[0]/left_out: must be a non-empty text"),
        ],
        ids=[
            "another version",
            "no class",
            "breaks not a flag",
            "a plain http address",
            "a day not written YYYY-MM-DD",
            "no verb",
            "no form",
            "a form with a capital",
            "a form in two classes",
            "nothing said of what was left out",
        ],
    )
    def test_it_is_refused_with_the_place_named(self, document: Json, problem: str) -> None:
        with pytest.raises(ContactVerbsError, match="contact verbs data: ") as caught:
            ContactVerbs.parse(document)

        assert problem in str(caught.value)

    def test_a_file_that_is_missing_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ContactVerbsError):
            ContactVerbs.load(tmp_path / "contact_verbs.json")
