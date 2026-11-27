"""Loading the name lists: how each fault of a file is reported."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from name_docs import SOURCE, Json, name_list, refused

NamesJson = Callable[[], Json]
Edit = Callable[[Json], object]

TOP_LEVEL_FAULTS = [
    pytest.param(lambda d: d.pop("name"), "the file is missing ['name']", id="no name"),
    pytest.param(lambda d: d.pop("language"), "the file is missing ['language']", id="no language"),
    pytest.param(lambda d: d.pop("what"), "the file is missing ['what']", id="no statement"),
    pytest.param(lambda d: d.pop("lists"), "the file is missing ['lists']", id="no lists"),
    pytest.param(lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown"),
    pytest.param(lambda d: d.update(name=3), "name must be text, got a number", id="name number"),
    pytest.param(
        lambda d: d.update(language=None), "language must be text, got null", id="language null"
    ),
    pytest.param(lambda d: d.update(what=[]), "what must be text, got a list", id="what list"),
    pytest.param(
        lambda d: d.update(lists="none"), "lists must be a list, got text", id="lists text"
    ),
    pytest.param(
        lambda d: d.update(name="LLM"),
        "a name set is called by a lower case word with underscores; got 'LLM'",
        id="name spelling",
    ),
    pytest.param(
        lambda d: d.update(language="english"),
        "the language of a name set is a two letter lower case code",
        id="language spelling",
    ),
    pytest.param(
        lambda d: d.update(what="two\nlines"),
        "what the name set llm_defaults holds must be a single clean line",
        id="statement two lines",
    ),
    pytest.param(
        lambda d: d.update(lists=[]),
        "the name set llm_defaults.en holds no list",
        id="no list at all",
    ),
    pytest.param(
        lambda d: d["lists"].append(d["lists"][0]),
        "the list ids ['story_prompts'] are used twice in the name set llm_defaults.en",
        id="list id twice",
    ),
]

LIST_FAULTS = [
    pytest.param(lambda i: i.pop("id"), "lists[0]: the list is missing ['id']", id="no id"),
    pytest.param(
        lambda i: i.pop("what"),
        "lists[0] (story_prompts): the list is missing ['what']",
        id="no what",
    ),
    pytest.param(
        lambda i: i.pop("evidence"),
        "lists[0] (story_prompts): the list is missing ['evidence']",
        id="no evidence key",
    ),
    pytest.param(
        lambda i: i.update(extra=1),
        "lists[0] (story_prompts): the list has unknown keys ['extra']",
        id="unknown key",
    ),
    pytest.param(
        lambda i: i.update(id=4), "lists[0]: id must be text, got a number", id="id number"
    ),
    pytest.param(
        lambda i: i.update(id="Story"),
        "lists[0] (Story): a name list id is a lower case word with underscores; got 'Story'",
        id="id spelling",
    ),
    pytest.param(
        lambda i: i.update(what=3),
        "lists[0] (story_prompts): the list.what must be text, got a number",
        id="what number",
    ),
    pytest.param(
        lambda i: i.update(given="Elias"),
        "lists[0] (story_prompts): given must be a list, got text",
        id="given text",
    ),
    pytest.param(
        lambda i: i.update(family=["Voss", 3]),
        "lists[0] (story_prompts): family[1] must be text, got a number",
        id="family number",
    ),
    pytest.param(
        lambda i: i.update(full=None),
        "lists[0] (story_prompts): full must be a list, got null",
        id="full null",
    ),
    pytest.param(
        lambda i: i.update(given=["Elias Voss"]),
        "the given name 'Elias Voss' in the list story_prompts must be one word",
        id="given two words",
    ),
    pytest.param(
        lambda i: i.update(full=["Elara"]),
        "the full name 'Elara' in the list story_prompts must be a given and a family name",
        id="full one word",
    ),
    pytest.param(
        lambda i: i.update(given=["Elias", "elias"]),
        "the given names of the list story_prompts hold 'elias' twice",
        id="given twice",
    ),
    pytest.param(
        lambda i: i.update(given=[], family=[], full=[]),
        "the name list story_prompts holds no name",
        id="no name",
    ),
    pytest.param(
        lambda i: i["evidence"].clear(),
        "needs at least one evidence entry",
        id="empty evidence",
    ),
    pytest.param(
        lambda i: i["evidence"][0].update(kind="rumour"),
        "lists[0] (story_prompts): the list.evidence[0].kind must be one of",
        id="evidence kind",
    ),
    pytest.param(
        lambda i: i["evidence"][0].pop("population"),
        "the list.evidence[0] is missing ['population']",
        id="evidence population",
    ),
]


class TestTopLevelFaults:
    def test_the_top_level_must_be_an_object(self) -> None:
        assert refused([]) == (
            f"{SOURCE} breaks its own rules (1 problem(s)): the file must be an object, got a list"
        )

    @pytest.mark.parametrize(("edit", "fragment"), TOP_LEVEL_FAULTS)
    def test_a_fault_is_named_with_its_place(
        self, names_json: NamesJson, edit: Edit, fragment: str
    ) -> None:
        data = names_json()
        edit(data)

        assert fragment in refused(data)


class TestListFaults:
    @pytest.mark.parametrize(("edit", "fragment"), LIST_FAULTS)
    def test_a_fault_is_named_with_the_list(
        self, names_json: NamesJson, edit: Edit, fragment: str
    ) -> None:
        data = names_json()
        edit(name_list(data, "story_prompts"))

        assert fragment in refused(data)

    def test_a_list_that_is_not_an_object_is_named_by_its_place(
        self, names_json: NamesJson
    ) -> None:
        data = names_json()
        data["lists"][1] = "Lyra"

        assert "lists[1]: the list must be an object, got text" in refused(data)

    def test_a_faulty_list_does_not_hide_the_good_one(self, names_json: NamesJson) -> None:
        data = names_json()
        name_list(data, "app_runs")["given"] = ["Lyra Voss"]

        message = refused(data)

        assert "(1 problem(s))" in message
        assert "app_runs" in message
        assert "story_prompts" not in message

    def test_every_faulty_part_is_reported_not_only_the_first(self, names_json: NamesJson) -> None:
        data = names_json()
        data["language"] = 3
        name_list(data, "story_prompts")["given"] = "Elias"
        name_list(data, "app_runs").pop("evidence")

        message = refused(data)

        assert "(3 problem(s))" in message
        assert "language must be text" in message
        assert "lists[0] (story_prompts): given must be a list" in message
        assert "lists[1] (app_runs): the list is missing ['evidence']" in message

    def test_the_refusal_of_the_whole_set_waits_for_the_faults_of_its_parts(
        self, names_json: NamesJson
    ) -> None:
        data = names_json()
        data["language"] = "english"
        name_list(data, "app_runs")["given"] = "Lyra"

        message = refused(data)

        assert "(1 problem(s))" in message
        assert "lists[1] (app_runs): given must be a list" in message
