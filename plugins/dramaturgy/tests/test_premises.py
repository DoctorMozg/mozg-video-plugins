"""The premise classes: the shipped file against the contracts, its model and its loader."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from data_hygiene import EvidenceHygiene, FileHygiene, Rows
from document_edits import Json, edited
from dramakit.contract_schema import BUNDLED_DIR
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Evidence, EvidenceKind
from dramakit.facts import Fact
from dramakit.package_terms import Premise
from dramakit.premises import (
    DEFAULT_PATH,
    PremiseClass,
    PremiseSet,
    WordGroups,
    load_premises,
    parse_premises,
    shipped_premises,
)
from dramakit.strict_json import read_json_file

SOURCE = "premises.json"
IDS = [member.value for member in Premise]

PremisesJson = Callable[[], Json]
MakeClass = Callable[..., PremiseClass]


@pytest.fixture(scope="module")
def shipped() -> PremiseSet:
    return shipped_premises()


@pytest.fixture
def premises_json() -> PremisesJson:
    """Decoded JSON of a small valid premises file, one class per member; a test edits its copy."""

    def make() -> Json:
        return {
            "what": "Breaks a shot may hold on purpose.",
            "premises": [
                {
                    "id": premise,
                    "what": f"The class {premise}.",
                    "words": [[f"{premise} word"], ["second", "other"]],
                    "evidence": [
                        {
                            "kind": "community",
                            "source": f"https://example.org/{premise}",
                            "population": "one page",
                            "n": None,
                            "verified_on": "2026-11-03",
                        }
                    ],
                }
                for premise in IDS
            ],
        }

    return make


@pytest.fixture
def make_class(make_evidence: Callable[..., Evidence]) -> MakeClass:
    """A valid class of the given premise, reflection unless told; one group, one source."""

    def make(premise: object = Premise.REFLECTION, **changes: object) -> PremiseClass:
        fields: dict[str, object] = {
            "id": premise,
            "fact": Fact(f"The class {premise}.", (make_evidence(),)),
            "words": (("mirror", "looking glass"),),
        }
        return PremiseClass(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def every_class(make_class: MakeClass) -> tuple[PremiseClass, ...]:
    return tuple(make_class(premise) for premise in Premise)


def contract_enum(contract: str, definition: str) -> object:
    schema = read_json_file(BUNDLED_DIR / f"{contract}.schema.json", f"the bundled {contract}")
    assert isinstance(schema, dict)
    return schema["$defs"][definition]["properties"]["premise"]["items"]["enum"]


def write(folder: Path, data: object) -> Path:
    path = folder / "a premises file é.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class TestShippedClasses:
    def test_the_classes_are_the_members_of_the_premise_enum_in_order(
        self, shipped: PremiseSet
    ) -> None:
        assert [each.id.value for each in shipped.classes] == IDS

    @pytest.mark.parametrize(
        ("contract", "definition"),
        [
            pytest.param("production-package", "shot", id="package shots[].premise"),
            pytest.param("generation-plan", "request", id="plan requests[].premise"),
        ],
    )
    def test_the_classes_are_the_closed_list_of_each_bundled_contract(
        self, shipped: PremiseSet, contract: str, definition: str
    ) -> None:
        assert contract_enum(contract, definition) == [each.id.value for each in shipped.classes]

    def test_a_class_made_of_two_things_asks_for_a_word_of_each(self, shipped: PremiseSet) -> None:
        groups = {each.id.value: len(each.words) for each in shipped.classes}

        assert groups == {
            "reflection": 1,
            "one_becomes_many": 1,
            "strike_break": 2,
            "body_part_closeup": 2,
        }

    @pytest.mark.parametrize("word", ["face", "eye", "eyes", "mouth", "lips", "nose"])
    def test_the_face_is_no_body_part_of_a_close_up(self, shipped: PremiseSet, word: str) -> None:
        listed = [w for group in shipped.get(Premise.BODY_PART_CLOSEUP).words for w in group]

        assert word not in listed

    @pytest.mark.parametrize(
        ("premise", "word"),
        [
            (Premise.REFLECTION, "mirror"),
            (Premise.ONE_BECOMES_MANY, "clones"),
            (Premise.STRIKE_BREAK, "smashes"),
            (Premise.STRIKE_BREAK, "shatters"),
            (Premise.BODY_PART_CLOSEUP, "close-up"),
            (Premise.BODY_PART_CLOSEUP, "hand"),
        ],
    )
    def test_the_plain_word_of_each_class_is_listed(
        self, shipped: PremiseSet, premise: Premise, word: str
    ) -> None:
        assert word in [w for group in shipped.get(premise).words for w in group]


class TestShippedEvidence(EvidenceHygiene):
    @pytest.fixture
    def rows(self, shipped: PremiseSet) -> Rows:
        return list(shipped.rows())

    @pytest.fixture
    def statements(self, shipped: PremiseSet) -> list[str]:
        return [shipped.what, *(each.what for each in shipped.classes)]

    def test_every_class_rests_on_a_public_page(self, shipped: PremiseSet) -> None:
        pages = {
            each.id.value: [e for e in each.evidence if e.source.startswith("https://")]
            for each in shipped.classes
        }

        assert [premise for premise, found in pages.items() if not found] == []

    def test_every_page_names_the_day_it_was_fetched_as_the_day_it_was_checked(
        self, shipped: PremiseSet
    ) -> None:
        pages = [e for _, entries in shipped.rows() for e in entries if e.source.startswith("http")]

        assert [e.source for e in pages if f"fetched {e.verified_on}" not in e.population] == []

    def test_the_words_of_every_class_are_marked_untested(self, shipped: PremiseSet) -> None:
        marked = {
            each.id.value: [
                e
                for e in each.evidence
                if e.kind is EvidenceKind.THEORY
                and e.verified_on is None
                and "UNTESTED" in (e.note or "")
            ]
            for each in shipped.classes
        }

        assert [premise for premise, found in marked.items() if not found] == []

    def test_a_measured_entry_gives_its_sample_size(self, shipped: PremiseSet) -> None:
        measured = [
            e for _, entries in shipped.rows() for e in entries if e.kind is EvidenceKind.MEASURED
        ]

        assert [e.source for e in measured if e.n is None] == []


class TestShippedFile(FileHygiene):
    @pytest.fixture
    def data_file(self) -> Path:
        return DEFAULT_PATH


class TestPremiseClass:
    def test_the_groups_are_kept_as_tuples_in_their_order(self, make_class: MakeClass) -> None:
        made = make_class(words=[["hit", "strike"], ["break"]])

        assert made.words == (("hit", "strike"), ("break",))

    def test_the_statement_and_the_sources_are_those_of_the_fact(
        self, make_class: MakeClass, make_evidence: Callable[..., Evidence]
    ) -> None:
        made = make_class()

        assert (made.what, made.evidence) == ("The class reflection.", (make_evidence(),))

    @pytest.mark.parametrize(
        ("words", "message"),
        [
            pytest.param((), "the premise class reflection has no words", id="no group"),
            pytest.param(
                ((),), "the word group 0 of the premise class reflection is empty", id="empty"
            ),
            pytest.param(
                (("mirror",), ()),
                "the word group 1 of the premise class reflection is empty",
                id="second empty",
            ),
            pytest.param(
                (("mirror", "  "),),
                "a word of the premise class reflection must be a non-empty text",
                id="blank",
            ),
            pytest.param(
                (("mirror", 3),),
                "a word of the premise class reflection must be a non-empty text",
                id="number",
            ),
            pytest.param(
                (("looking\nglass",),),
                "the word 'looking\\nglass' of the premise class reflection is not a clean line",
                id="two lines",
            ),
            pytest.param(
                (("mirror ",),),
                "the word 'mirror ' of the premise class reflection is not a clean line",
                id="trailing space",
            ),
            pytest.param(
                (("--",),),
                "the word '--' of the premise class reflection has no letters",
                id="no letters",
            ),
            pytest.param(
                (("Mirror", "mirror"),),
                "the premise class reflection spells 'Mirror' and 'mirror' alike",
                id="case",
            ),
            pytest.param(
                (("close-up",), ("close up",)),
                "the premise class reflection spells 'close-up' and 'close up' alike",
                id="across groups",
            ),
        ],
    )
    def test_a_faulty_word_list_is_refused_with_its_class(
        self, make_class: MakeClass, words: WordGroups, message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            make_class(words=words)

    @pytest.mark.parametrize("premise", ["reflection", "mirror", None])
    def test_an_id_that_is_no_premise_member_is_refused(
        self, make_class: MakeClass, premise: object
    ) -> None:
        with pytest.raises(ValueError, match=re.escape("a premise class id is a Premise, got")):
            make_class(premise)

    def test_a_word_of_unicode_letters_is_kept(self, make_class: MakeClass) -> None:
        assert make_class(words=(("miroir glacé",),)).words == (("miroir glacé",),)


class TestPremiseSet:
    def test_a_class_is_found_by_its_member(self, every_class: tuple[PremiseClass, ...]) -> None:
        found = PremiseSet("Breaks.", every_class).get(Premise.STRIKE_BREAK)

        assert found is every_class[2]

    def test_the_rows_are_the_classes_by_id_with_their_sources(
        self, every_class: tuple[PremiseClass, ...]
    ) -> None:
        rows = list(PremiseSet("Breaks.", every_class).rows())

        assert rows == [(each.id.value, each.evidence) for each in every_class]

    def test_the_classes_keep_the_order_they_are_given_in(
        self, every_class: tuple[PremiseClass, ...]
    ) -> None:
        backwards = PremiseSet("Breaks.", every_class[::-1])

        assert [each.id.value for each in backwards.classes] == IDS[::-1]

    def test_a_class_the_contract_lists_and_the_set_leaves_out_is_named(
        self, every_class: tuple[PremiseClass, ...]
    ) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "the premise classes ['body_part_closeup'] of the contract are not listed"
            ),
        ):
            PremiseSet("Breaks.", every_class[:3])

    def test_an_empty_set_names_every_class(self) -> None:
        with pytest.raises(
            ValueError, match=re.escape(f"the premise classes {IDS} of the contract")
        ):
            PremiseSet("Breaks.", ())

    def test_a_class_listed_twice_is_named(
        self, every_class: tuple[PremiseClass, ...], make_class: MakeClass
    ) -> None:
        with pytest.raises(
            ValueError, match=re.escape("the premise classes ['reflection'] are listed twice")
        ):
            PremiseSet("Breaks.", (*every_class, make_class()))

    @pytest.mark.parametrize(
        ("what", "message"),
        [
            ("", "what the premise classes are must be a non-empty text"),
            ("two\nlines", "what the premise classes are must be a single clean line"),
        ],
    )
    def test_a_statement_that_is_no_clean_line_is_refused(
        self, every_class: tuple[PremiseClass, ...], what: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            PremiseSet(what, every_class)


class TestParsePremises:
    def test_the_classes_keep_their_words_statements_and_sources(
        self, premises_json: PremisesJson
    ) -> None:
        reflection = parse_premises(premises_json(), SOURCE).get(Premise.REFLECTION)

        assert (reflection.what, reflection.words, reflection.evidence[0].source) == (
            "The class reflection.",
            (("reflection word",), ("second", "other")),
            "https://example.org/reflection",
        )

    def test_the_classes_keep_the_order_of_the_file(self, premises_json: PremisesJson) -> None:
        data = premises_json()
        data["premises"].reverse()

        assert [each.id.value for each in parse_premises(data, SOURCE).classes] == IDS[::-1]

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            pytest.param({"extra": 1}, "the file has unknown keys ['extra']", id="top key"),
            pytest.param({"what": None}, "what must be text, got null", id="null what"),
            pytest.param({"premises": {}}, "premises must be a list, got an object", id="not list"),
            pytest.param(
                {"premises[0].id": "glass"},
                "premises[0] (glass): id must be one of " + str(IDS) + ", got 'glass'",
                id="unknown id",
            ),
            pytest.param(
                {"premises[1].words": "clone"},
                "premises[1] (one_becomes_many): words must be a list, got text",
                id="words text",
            ),
            pytest.param(
                {"premises[2].words": [["hit"], "break"]},
                "premises[2] (strike_break): words[1] must be a list, got text",
                id="group text",
            ),
            pytest.param(
                {"premises[2].words": [["hit", 2]]},
                "premises[2] (strike_break): words[0][1] must be text, got a number",
                id="word number",
            ),
            pytest.param(
                {"premises[3].evidence": None},
                "premises[3] (body_part_closeup): the class.evidence must be a list, got null",
                id="null evidence",
            ),
            pytest.param(
                {"premises[3].evidence": []},
                "needs at least one evidence entry",
                id="empty evidence",
            ),
            pytest.param(
                {"premises[0].words": [["mirror"], ["Mirror"]]},
                "the premise class reflection spells 'mirror' and 'Mirror' alike",
                id="spelled alike",
            ),
            pytest.param(
                {"premises[3]": None},
                "premises[3]: the class must be an object, got null",
                id="null class",
            ),
        ],
    )
    def test_a_fault_is_refused_with_its_place_and_the_file(
        self, premises_json: PremisesJson, edits: Json, message: str
    ) -> None:
        document = edited(premises_json(), edits)

        with pytest.raises(DataFileError, match=re.escape(SOURCE) + ".*" + re.escape(message)):
            parse_premises(document, SOURCE)

    def test_a_class_the_file_leaves_out_is_named(self, premises_json: PremisesJson) -> None:
        document = premises_json()
        del document["premises"][3]

        with pytest.raises(
            DataFileError,
            match=re.escape(
                "the premise classes ['body_part_closeup'] of the contract are not listed"
            ),
        ):
            parse_premises(document, SOURCE)

    def test_a_missing_key_of_a_class_is_named(self, premises_json: PremisesJson) -> None:
        document = premises_json()
        del document["premises"][1]["words"]

        with pytest.raises(
            DataFileError,
            match=re.escape("premises[1] (one_becomes_many): the class is missing ['words']"),
        ):
            parse_premises(document, SOURCE)

    def test_every_fault_of_the_file_is_counted_in_one_message(
        self, premises_json: PremisesJson
    ) -> None:
        document = edited(premises_json(), {"what": 5, "premises[0].id": "glass"})

        with pytest.raises(DataFileError, match=re.escape("(2 problem(s))")):
            parse_premises(document, SOURCE)

    @pytest.mark.parametrize("data", [[], "premises", None, 3])
    def test_a_file_that_is_no_object_is_refused(self, data: object) -> None:
        with pytest.raises(DataFileError, match="the file must be an object"):
            parse_premises(data, SOURCE)


class TestLoadPremises:
    def test_the_file_at_the_path_is_read(
        self, tmp_path: Path, premises_json: PremisesJson
    ) -> None:
        loaded = load_premises(write(tmp_path, premises_json()))

        assert loaded == parse_premises(premises_json(), SOURCE)

    def test_the_load_is_logged_with_the_count_of_classes(
        self, tmp_path: Path, premises_json: PremisesJson, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write(tmp_path, premises_json())
        with caplog.at_level(logging.INFO, logger="dramakit.premises"):
            load_premises(path)

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, f"loaded 4 premise classes from {path}")
        ]

    def test_a_missing_file_is_refused_with_its_path(self, tmp_path: Path) -> None:
        missing = tmp_path / "gone.json"

        with pytest.raises(DataFileError, match=re.escape(str(missing))):
            load_premises(missing)

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            pytest.param("{not json", "is not valid JSON", id="not json"),
            pytest.param('{"what": "a", "what": "b", "premises": []}', "appears twice", id="twice"),
            pytest.param('{"what": NaN, "premises": []}', "NaN", id="nan"),
            pytest.param("", "is not valid JSON", id="empty"),
        ],
    )
    def test_a_file_the_strict_reader_refuses_is_named(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        path = tmp_path / "bad.json"
        path.write_text(text, encoding="utf-8")

        with pytest.raises(DataFileError, match=re.escape(message)):
            load_premises(path)

    def test_a_faulty_file_is_refused_with_its_path(
        self, tmp_path: Path, premises_json: PremisesJson
    ) -> None:
        path = write(tmp_path, edited(premises_json(), {"premises": None}))

        with pytest.raises(DataFileError, match=re.escape(str(path)) + ".*premises must be a list"):
            load_premises(path)

    def test_a_load_error_is_a_drama_error(self, tmp_path: Path) -> None:
        with pytest.raises(DramaError):
            load_premises(tmp_path / "gone.json")

    def test_the_shipped_file_sits_in_the_data_of_the_plugin(self) -> None:
        assert (DEFAULT_PATH.parent.name, DEFAULT_PATH.name) == ("data", "premises.json")

    def test_the_shipped_classes_are_read_once(self) -> None:
        assert shipped_premises() is shipped_premises()

    def test_the_shipped_classes_are_those_of_the_shipped_file(self) -> None:
        assert shipped_premises() == load_premises()
