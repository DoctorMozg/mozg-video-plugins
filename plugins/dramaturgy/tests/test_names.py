"""The name lists: what a list and a set accept and refuse."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.names import NameList, NameSet

MakeList = Callable[..., NameList]
MakeSet = Callable[..., NameSet]
MakeEvidence = Callable[..., Evidence]


class TestNameList:
    def test_a_list_keeps_its_names_by_kind(self, make_name_list: MakeList) -> None:
        item = make_name_list()
        assert (item.id, item.given, item.family, item.full) == (
            "story_prompts",
            ("Elias", "Mara"),
            ("Voss",),
            ("Elara Voss",),
        )

    def test_a_list_gives_the_statement_and_the_evidence_of_its_fact(
        self, make_name_list: MakeList, make_evidence: MakeEvidence
    ) -> None:
        entry = make_evidence(source="https://example.org/a")
        item = make_name_list(fact=Fact("Names found in many stories.", (entry,)))
        assert (item.what, item.evidence) == ("Names found in many stories.", (entry,))

    def test_a_list_gives_all_its_sources(
        self, make_name_list: MakeList, make_evidence: MakeEvidence
    ) -> None:
        entries = (make_evidence(source="a"), make_evidence(source="b"), make_evidence(source="c"))
        item = make_name_list(fact=Fact("Names found in many stories.", entries))
        assert item.evidence == entries

    def test_names_given_as_a_list_are_kept_as_a_tuple(self, make_name_list: MakeList) -> None:
        item = make_name_list(given=["Elias"], family=[], full=[])
        assert (item.given, item.family, item.full) == (("Elias",), (), ())

    @pytest.mark.parametrize(
        ("field", "names"),
        [("given", ("Elias",)), ("family", ("Voss",)), ("full", ("Elara Voss",))],
    )
    def test_a_list_may_hold_names_of_one_kind_only(
        self, make_name_list: MakeList, field: str, names: tuple[str, ...]
    ) -> None:
        empty = {"given": (), "family": (), "full": ()}
        item = make_name_list(**{**empty, field: names})
        assert getattr(item, field) == names

    def test_a_name_may_stand_in_two_kinds(self, make_name_list: MakeList) -> None:
        item = make_name_list(given=("Voss",), family=("Voss",))
        assert (item.given, item.family) == (("Voss",), ("Voss",))

    @pytest.mark.parametrize("list_id", ["story_prompts", "a", "a1_b2"])
    def test_an_id_is_a_lower_case_word_with_underscores(
        self, make_name_list: MakeList, list_id: str
    ) -> None:
        assert make_name_list(id=list_id).id == list_id

    @pytest.mark.parametrize(
        "list_id", ["", "Story", "1story", "story-prompts", "story prompts", "_a"]
    )
    def test_a_bad_id_is_refused(self, make_name_list: MakeList, list_id: str) -> None:
        with pytest.raises(ValueError, match="a name list id is a lower case word"):
            make_name_list(id=list_id)

    def test_an_id_that_is_not_text_is_refused(self, make_name_list: MakeList) -> None:
        with pytest.raises(ValueError, match="a name list id is a lower case word"):
            make_name_list(id=7)

    def test_a_list_without_names_is_refused(self, make_name_list: MakeList) -> None:
        with pytest.raises(ValueError, match="the name list story_prompts holds no name"):
            make_name_list(given=(), family=(), full=())

    @pytest.mark.parametrize(
        ("field", "name", "wanted"),
        [
            ("given", "Elias Voss", "must be one word"),
            ("given", "Elias\nVoss", "is not a clean line"),
            ("family", "Van Dyke", "must be one word"),
            ("full", "Elara", "must be a given and a family name"),
            ("full", "Elara  Voss", "is not a clean line"),
            ("given", " Elias", "is not a clean line"),
        ],
    )
    def test_a_name_must_have_the_words_of_its_kind(
        self, make_name_list: MakeList, field: str, name: str, wanted: str
    ) -> None:
        with pytest.raises(
            ValueError, match=f"the {field} name .* in the list story_prompts {wanted}"
        ):
            make_name_list(**{field: (name,)})

    @pytest.mark.parametrize("field", ["given", "family", "full"])
    def test_a_blank_name_is_refused(self, make_name_list: MakeList, field: str) -> None:
        with pytest.raises(ValueError, match=f"a {field} name in the list story_prompts"):
            make_name_list(**{field: ("  ",)})

    @pytest.mark.parametrize(
        ("field", "names"),
        [
            ("given", ("Elias", "elias")),
            ("family", ("Voss", "VOSS")),
            ("full", ("Elara Voss", "elara voss")),
        ],
    )
    def test_a_name_twice_in_one_kind_is_refused_whatever_its_case(
        self, make_name_list: MakeList, field: str, names: tuple[str, ...]
    ) -> None:
        with pytest.raises(ValueError, match=f"the {field} names of the list story_prompts hold"):
            make_name_list(**{field: names})


class TestNameSet:
    def test_a_set_is_named_by_its_purpose_and_its_language(self, make_name_set: MakeSet) -> None:
        assert make_name_set().id == "llm_defaults.en"

    def test_a_list_is_found_by_its_id(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        second = make_name_list(id="app_runs")
        names = make_name_set(lists=(make_name_list(), second))
        assert names.get("app_runs") is second

    def test_an_unknown_list_is_refused_with_the_ids_there_are(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        names = make_name_set(lists=(make_name_list(), make_name_list(id="app_runs")))
        wanted = "there is no name list 'other' in llm_defaults.en; the ids are "
        with pytest.raises(ValueError, match=re.escape(wanted + "['story_prompts', 'app_runs']")):
            names.get("other")

    def test_a_row_is_a_list_under_the_id_of_the_set(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        first, second = make_name_list(), make_name_list(id="app_runs")
        names = make_name_set(lists=(first, second))
        assert list(names.rows()) == [
            ("llm_defaults.en/story_prompts", first.evidence),
            ("llm_defaults.en/app_runs", second.evidence),
        ]

    def test_lists_given_as_a_list_are_kept_as_a_tuple(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        item = make_name_list()
        assert make_name_set(lists=[item]).lists == (item,)

    @pytest.mark.parametrize("name", ["llm_defaults", "defaults", "llm2_defaults", "a"])
    def test_a_set_name_is_a_lower_case_word_with_digits_and_underscores(
        self, make_name_set: MakeSet, name: str
    ) -> None:
        assert make_name_set(name=name).name == name

    @pytest.mark.parametrize("name", ["", "Llm", "1llm", "llm-defaults", "llm defaults"])
    def test_a_bad_set_name_is_refused(self, make_name_set: MakeSet, name: str) -> None:
        with pytest.raises(ValueError, match="a name set is called by a lower case word"):
            make_name_set(name=name)

    def test_a_set_name_that_is_not_text_is_refused(self, make_name_set: MakeSet) -> None:
        with pytest.raises(ValueError, match="a name set is called by a lower case word"):
            make_name_set(name=None)

    @pytest.mark.parametrize("language", ["", "e", "eng", "EN", "en-US", "e1"])
    def test_a_bad_language_is_refused(self, make_name_set: MakeSet, language: str) -> None:
        with pytest.raises(ValueError, match="two letter lower case code"):
            make_name_set(language=language)

    def test_a_language_that_is_not_text_is_refused(self, make_name_set: MakeSet) -> None:
        with pytest.raises(ValueError, match="two letter lower case code"):
            make_name_set(language=None)

    @pytest.mark.parametrize("what", ["", "  ", "two\nlines", " padded"])
    def test_a_bad_statement_is_refused(self, make_name_set: MakeSet, what: str) -> None:
        with pytest.raises(ValueError, match="what the name set llm_defaults holds"):
            make_name_set(what=what)

    def test_a_set_without_lists_is_refused(self, make_name_set: MakeSet) -> None:
        with pytest.raises(ValueError, match=r"the name set llm_defaults\.en holds no list"):
            make_name_set(lists=())

    def test_every_list_id_used_twice_is_named_in_order(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        ids = ("story_prompts", "app_runs", "zebra", "alpha", "middle")
        lists = tuple(make_name_list(id=list_id) for list_id in (*ids, *ids[:4]))
        wanted = "['alpha', 'app_runs', 'story_prompts', 'zebra'] are used twice"
        with pytest.raises(ValueError, match=re.escape(wanted)):
            make_name_set(lists=lists)

    def test_a_list_id_used_twice_is_refused(
        self, make_name_set: MakeSet, make_name_list: MakeList
    ) -> None:
        with pytest.raises(ValueError, match=r"the list ids \['story_prompts'\] are used twice"):
            make_name_set(lists=(make_name_list(), make_name_list()))
