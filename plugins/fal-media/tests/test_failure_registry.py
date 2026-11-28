"""The failure registry: a record for every journal tag, and what its reader refuses."""

from __future__ import annotations

import ast
import copy
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from falkit import failure_registry
from falkit.config import FAILURE_REGISTRY_PATH
from falkit.failure_registry import (
    BUILT_QUESTIONS,
    FailureRegistry,
    FailureRegistryError,
    question_tags,
    shipped_registry,
)
from falkit.journal_tags import JournalTags, shipped_tags
from falkit.judge_layout import WINDOW_KINDS
from falkit.judge_motion import BAD_START_KEY, FREEZE_KEY
from falkit.judge_questions import JudgeQuestions, shipped_questions
from falkit.judge_scale import ScalePair, Sized
from falkit.judge_sheet import COLOUR_KEY
from falkit.judge_skin import COLOUR_TAG

Document = dict[str, object]
SOURCE = Path(failure_registry.__file__).parent


@pytest.fixture
def document() -> Document:
    loaded = json.loads(FAILURE_REGISTRY_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def records(document: Document) -> dict[str, dict[str, object]]:
    found = document["records"]
    assert isinstance(found, dict)
    return found


def restagings(document: Document, tag: str) -> list[dict[str, object]]:
    found = records(document)[tag]["restagings"]
    assert isinstance(found, list)
    return found


def parse_changed(document: Document, change: Callable[[Document], object]) -> FailureRegistry:
    changed = copy.deepcopy(document)
    change(changed)
    return FailureRegistry.parse(changed)


def _module_texts(tree: ast.Module) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            found[node.targets[0].id] = node.value.value
    return found


def _text(node: ast.expr, texts: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return texts.get(node.id)
    if isinstance(node, ast.JoinedStr) and node.values:
        head = node.values[0]
        if isinstance(head, ast.Constant) and isinstance(head.value, str):
            return head.value
        if isinstance(head, ast.FormattedValue) and isinstance(head.value, ast.Name):
            return texts.get(head.value.id)
    return None


def asked_in_source() -> dict[str, str]:
    """The key stem and tag of every `Asked(...)` in the source whose key and tag are written out
    or named by a module constant; keys built from an attribute are left to the other tests."""
    found: dict[str, str] = {}
    for path in sorted(SOURCE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        texts = _module_texts(tree)
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "Asked"
                and len(node.args) >= 3
            ):
                continue
            key, tag = _text(node.args[0], texts), _text(node.args[2], texts)
            if key is not None and tag is not None:
                found[key.split(":")[0]] = tag
    return found


class TestTheShippedRegistry:
    def test_every_journal_tag_has_one_record_in_the_order_of_the_tags(self) -> None:
        assert tuple(shipped_registry().records) == shipped_tags().names

    def test_the_file_holds_no_record_beyond_the_tags(self, document: Document) -> None:
        assert sorted(records(document)) == sorted(shipped_tags().names)

    def test_each_record_names_only_questions_whose_fault_carries_its_tag(self) -> None:
        tags = question_tags(shipped_questions())

        for record in shipped_registry().records.values():
            assert all(tags[name] == record.tag for name in record.questions), record.tag

    def test_every_question_of_the_judge_is_under_its_tag(self) -> None:
        named = {
            name: record.tag
            for record in shipped_registry().records.values()
            for name in record.questions
        }

        assert named == question_tags(shipped_questions())

    def test_a_contact_fault_is_offered_the_cheaper_stagings_before_an_insert(self) -> None:
        other = shipped_registry().records["other"]

        assert [each.id for each in other.restagings] == [
            "contact_sentence",
            "medium_size",
            "move_off_impact",
            "contact_insert",
        ]
        assert all(each.questions == ("contact",) for each in other.restagings)
        assert [each.seconds for each in other.restagings] == [None, None, None, 5]

    def test_mirror_wording_is_named_in_the_prevention_for_an_extra_person(self) -> None:
        prevention = shipped_registry().records["extra_person"].prevention

        assert "'in place of'" in prevention
        assert "same anchor word" in prevention

    def test_the_tags_without_a_wording_of_their_own_leave_the_correction_to_the_judge(
        self,
    ) -> None:
        without = [
            record.tag
            for record in shipped_registry().records.values()
            if record.correction is None
        ]

        assert without == ["action", "start_state", "end_state", "style", "filter", "other"]

    def test_the_counts_and_the_wording_are_marked_as_not_measured(
        self, document: Document
    ) -> None:
        assert "(UNTESTED)" in str(document["source"])

    def test_every_count_is_a_starting_value_of_two_or_three(self) -> None:
        counts = {record.prevent_after for record in shipped_registry().records.values()}

        assert counts == {2, 3}

    def test_the_records_cannot_be_changed_after_loading(self) -> None:
        with pytest.raises(TypeError):
            shipped_registry().records["new"] = shipped_registry().records["other"]  # type: ignore[index]


class TestTheSplitOfTheCatchAll:
    @pytest.mark.parametrize("tag", ["action", "start_state", "end_state"])
    def test_a_motion_question_files_under_its_own_tag(self, tag: str) -> None:
        assert BUILT_QUESTIONS[tag] == tag
        assert shipped_registry().records[tag].questions == (tag,)

    def test_the_catch_all_keeps_the_questions_that_still_file_there(self) -> None:
        other = shipped_registry().records["other"]

        assert other.questions == (
            "gaze_position",
            "placement",
            "part_placement",
            "build",
            "contact",
            "lands_on_last_frame",
            "earlier_fault",
            "facing_whom",
            "eyes_off_lens",
            "eyes_to_lens",
        )

    def test_the_restagings_of_a_strike_stay_with_the_catch_all(self) -> None:
        other = shipped_registry().records["other"]

        assert {each.id for each in other.restagings} >= {"contact_sentence", "contact_insert"}

    def test_style_names_no_question_because_only_a_person_gives_it(self) -> None:
        style = shipped_registry().records["style"]

        assert style.questions == ()
        assert style.correction is None
        assert all(tag != "style" for tag in BUILT_QUESTIONS.values())


class TestTheBuiltQuestions:
    def test_every_question_the_code_builds_is_listed_with_its_tag(self) -> None:
        scanned = asked_in_source()

        assert {"face_unlike", "contact", "skin_colour", "static_holds"} <= set(scanned)
        assert {key: BUILT_QUESTIONS.get(key) for key in scanned} == scanned

    def test_the_list_holds_nothing_the_code_does_not_build(self) -> None:
        size_pair = ScalePair(Sized("a cup", 10.0, "height"), Sized("a jug", 20.0, "height"))
        elsewhere = {
            **{f"{kind}_seen": "cut" for kind in WINDOW_KINDS},
            FREEZE_KEY: "artefact",
            BAD_START_KEY: "artefact",
            size_pair.key.split(":")[0]: "scale",
            COLOUR_KEY: COLOUR_TAG,
        }

        assert dict(BUILT_QUESTIONS) == {**asked_in_source(), **elsewhere}


class TestTheReaderRefuses:
    def test_a_tag_without_a_record(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"records: lacks a record for montage$"):
            parse_changed(document, lambda d: records(d).pop("montage"))

    def test_a_record_for_no_journal_tag(self, document: Document) -> None:
        def add(changed: Document) -> None:
            records(changed)["glare"] = copy.deepcopy(records(changed)["light"])

        with pytest.raises(FailureRegistryError, match=r"records: 'glare' is no journal tag"):
            parse_changed(document, add)

    def test_a_record_against_a_tag_list_that_lacks_its_tag(self, document: Document) -> None:
        tags = shipped_tags().definitions
        fewer = JournalTags({name: text for name, text in tags.items() if name != "montage"})

        with pytest.raises(FailureRegistryError, match=r"'montage' is no journal tag"):
            FailureRegistry.parse(document, tags=fewer)

    @pytest.mark.parametrize(
        "key", ["questions", "prevention", "prevent_after", "correction", "restagings"]
    )
    def test_a_record_without_a_key(self, document: Document, key: str) -> None:
        with pytest.raises(FailureRegistryError, match=rf"records/cut: lacks {key}$"):
            parse_changed(document, lambda d: records(d)["cut"].pop(key))

    def test_a_record_with_an_unknown_key(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/cut: has unexpected weight$"):
            parse_changed(document, lambda d: records(d)["cut"].update(weight=1))

    @pytest.mark.parametrize("key", ["schema_version", "decided_on", "what", "source", "records"])
    def test_a_file_without_a_top_key(self, document: Document, key: str) -> None:
        with pytest.raises(FailureRegistryError, match=rf"the file: lacks {key}$"):
            parse_changed(document, lambda d: d.pop(key))

    def test_another_schema_version(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"schema_version: must be 1, got 2"):
            parse_changed(document, lambda d: d.update(schema_version=2))

    def test_a_question_the_judge_never_asks(self, document: Document) -> None:
        with pytest.raises(
            FailureRegistryError, match=r"records/cut/questions: 'jump' is no judge question"
        ):
            parse_changed(document, lambda d: records(d)["cut"].update(questions=["jump"]))

    def test_a_question_whose_fault_carries_another_tag(self, document: Document) -> None:
        with pytest.raises(
            FailureRegistryError,
            match=r"records/cut/questions: a fault of 'contact' carries the tag 'other'",
        ):
            parse_changed(document, lambda d: records(d)["cut"].update(questions=["contact"]))

    def test_a_question_named_twice(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"'support' is named twice"):
            parse_changed(
                document, lambda d: records(d)["support"].update(questions=["support", "support"])
            )

    @pytest.mark.parametrize("questions", ["support", [1], None])
    def test_questions_that_are_no_list_of_texts(
        self, document: Document, questions: object
    ) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/support/questions: must"):
            parse_changed(document, lambda d: records(d)["support"].update(questions=questions))

    @pytest.mark.parametrize("count", [0, -2, 1.5, "3", True, None])
    def test_a_count_that_is_no_whole_number_from_one(
        self, document: Document, count: object
    ) -> None:
        with pytest.raises(
            FailureRegistryError, match=r"records/cut/prevent_after: must be a whole number"
        ):
            parse_changed(document, lambda d: records(d)["cut"].update(prevent_after=count))

    @pytest.mark.parametrize("key", ["prevention", "correction"])
    @pytest.mark.parametrize("text", ["", "  ", "two\nlines", " padded", 7])
    def test_a_sentence_that_is_not_one_line_of_text(
        self, document: Document, key: str, text: object
    ) -> None:
        with pytest.raises(FailureRegistryError, match=rf"records/cut/{key}: must"):
            parse_changed(document, lambda d: records(d)["cut"].update({key: text}))

    def test_a_null_prevention(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/cut/prevention: must"):
            parse_changed(document, lambda d: records(d)["cut"].update(prevention=None))

    def test_restagings_that_are_no_list(self, document: Document) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/cut/restagings: must be a list"):
            parse_changed(document, lambda d: records(d)["cut"].update(restagings={}))

    def test_a_restaging_with_an_unknown_key(self, document: Document) -> None:
        with pytest.raises(
            FailureRegistryError, match=r"records/cut/restagings\[0\]: has unexpected price_usd$"
        ):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(price_usd=1))

    @pytest.mark.parametrize("needs", ["views", "", None, 3])
    def test_a_restaging_that_needs_something_unknown(
        self, document: Document, needs: object
    ) -> None:
        with pytest.raises(
            FailureRegistryError,
            match=r"restagings\[0\]/needs: must be one of place_view, no_place_view",
        ):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(needs=needs))

    @pytest.mark.parametrize("name", ["Shorter", "two words", "9lives"])
    def test_a_restaging_id_that_is_no_name(self, document: Document, name: str) -> None:
        with pytest.raises(FailureRegistryError, match=r"restagings\[0\]/id: is not a usable id"):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(id=name))

    def test_a_restaging_id_used_twice_in_a_record(self, document: Document) -> None:
        def double(changed: Document) -> None:
            restagings(changed, "cut").append(copy.deepcopy(restagings(changed, "cut")[0]))

        with pytest.raises(FailureRegistryError, match=r"the id 'shorter_take' is used twice"):
            parse_changed(document, double)

    @pytest.mark.parametrize("seconds", [0, 4.5, "5", True])
    def test_a_restaging_length_that_is_no_whole_number_from_one(
        self, document: Document, seconds: object
    ) -> None:
        with pytest.raises(FailureRegistryError, match=r"restagings\[0\]/seconds: must be a whole"):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(seconds=seconds))

    def test_a_restaging_scoped_to_a_question_of_another_record(self, document: Document) -> None:
        with pytest.raises(
            FailureRegistryError,
            match=r"restagings\[0\]/questions: 'contact' is no question of this record",
        ):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(questions=["contact"]))

    def test_a_restaging_scoped_to_no_question(self, document: Document) -> None:
        with pytest.raises(
            FailureRegistryError, match=r"restagings\[0\]/questions: must be a list of question"
        ):
            parse_changed(document, lambda d: restagings(d, "cut")[0].update(questions=[]))


class TestTheReaderAccepts:
    def test_a_record_without_questions_or_restagings(self, document: Document) -> None:
        def strip(changed: Document) -> None:
            records(changed)["support"].update(questions=[], restagings=[])

        record = parse_changed(document, strip).records["support"]

        assert (record.questions, record.restagings) == ((), ())

    def test_a_record_may_carry_a_correction_for_a_shot_about_writing(
        self, document: Document
    ) -> None:
        def add(changed: Document) -> None:
            records(changed)["cut"].update(writing_correction="No cut, jump or flash.")

        record = parse_changed(document, add).records["cut"]

        assert record.writing_correction == "No cut, jump or flash."

    def test_a_record_without_it_has_none(self, document: Document) -> None:
        assert parse_changed(document, lambda d: None).records["cut"].writing_correction is None

    @pytest.mark.parametrize("text", ["", "  ", "two\nlines", " padded", 7, None])
    def test_a_correction_for_writing_that_is_not_one_line_of_text(
        self, document: Document, text: object
    ) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/cut/writing_correction: must"):
            parse_changed(document, lambda d: records(d)["cut"].update(writing_correction=text))

    def test_a_correction_for_writing_needs_a_correction_to_stand_beside(
        self, document: Document
    ) -> None:
        def add(changed: Document) -> None:
            records(changed)["support"].update(correction=None, writing_correction="Be calm.")

        with pytest.raises(
            FailureRegistryError,
            match=r"records/support: writing_correction needs a correction to stand beside$",
        ):
            parse_changed(document, add)

    def test_only_the_artefact_correction_has_a_variant_for_writing(self) -> None:
        records_ = shipped_registry().records
        found = {tag: each for tag, each in records_.items() if each.writing_correction}

        assert list(found) == ["artefact"]
        artefact = found["artefact"]
        assert artefact.correction is not None
        assert "no text is written in the picture" in artefact.correction
        assert artefact.writing_correction is not None
        assert "no text is written in the picture" not in artefact.writing_correction
        assert "other text" in artefact.writing_correction

    def test_only_the_artefact_prevention_has_a_variant_for_writing(self) -> None:
        records_ = shipped_registry().records
        found = {tag: each for tag, each in records_.items() if each.writing_prevention}

        assert list(found) == ["artefact"]
        artefact = found["artefact"]
        assert "keep written text out of the picture" in artefact.prevention
        assert artefact.writing_prevention is not None
        assert "written text" not in artefact.writing_prevention
        assert "written words" in artefact.writing_prevention

    def test_a_record_may_carry_a_prevention_for_a_plan_about_writing(
        self, document: Document
    ) -> None:
        def add(changed: Document) -> None:
            records(changed)["cut"].update(writing_prevention="Allow the words.")

        assert parse_changed(document, add).records["cut"].writing_prevention == "Allow the words."

    @pytest.mark.parametrize("text", ["", "two\nlines", 7, None])
    def test_a_prevention_for_writing_that_is_not_one_line_of_text(
        self, document: Document, text: object
    ) -> None:
        with pytest.raises(FailureRegistryError, match=r"records/cut/writing_prevention: must"):
            parse_changed(document, lambda d: records(d)["cut"].update(writing_prevention=text))

    def test_a_null_correction(self, document: Document) -> None:
        record = parse_changed(
            document, lambda d: records(d)["support"].update(correction=None)
        ).records["support"]

        assert record.correction is None

    def test_a_restaging_without_length_or_scope_keeps_the_take_and_every_question(
        self, document: Document
    ) -> None:
        def plain(changed: Document) -> None:
            restagings(changed, "cut")[0].pop("seconds")

        staged = parse_changed(document, plain).records["cut"].restagings[0]

        assert (staged.seconds, staged.questions) == (None, ())

    def test_a_question_list_passed_in_decides_what_is_known(self, document: Document) -> None:
        changed = copy.deepcopy(document)
        records(changed)["support"]["questions"] = []
        shipped = shipped_questions()
        without_support = JudgeQuestions(
            tuple(each for each in shipped.questions if each.id != "support"), shipped.pair
        )

        assert FailureRegistry.parse(changed, questions=without_support).records["support"]
        with pytest.raises(FailureRegistryError, match=r"'support' is no judge question"):
            FailureRegistry.parse(document, questions=without_support)


class TestLoading:
    def test_the_shipped_file_loads_from_its_path(self) -> None:
        assert FailureRegistry.load() == shipped_registry()

    def test_a_missing_file_is_refused_by_the_error_of_the_registry(self, tmp_path: Path) -> None:
        with pytest.raises(FailureRegistryError, match=r"failure registry data"):
            FailureRegistry.load(tmp_path / "missing.json")

    def test_a_key_given_twice_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "twice.json"
        path.write_text('{"schema_version": 1, "schema_version": 1}', encoding="utf-8")

        with pytest.raises(FailureRegistryError, match=r"appears twice"):
            FailureRegistry.load(path)

    def test_a_refusal_names_the_file_it_read(self, tmp_path: Path, document: Document) -> None:
        records(document).pop("cut")
        path = tmp_path / "registry.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        refusal = rf"^{re.escape(str(path))}: records: lacks a record for cut"
        with pytest.raises(FailureRegistryError, match=refusal):
            FailureRegistry.load(path)
