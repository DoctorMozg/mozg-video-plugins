"""What a plan request records of its shot, read from the contract's `context` object."""

from __future__ import annotations

import pytest
from fal_contract_docs import as_list, as_object, contract_schema
from falkit.plan_context import FIELDS, LAST_FRAMES, ContextError, RequestContext

WHERE = "requests[3]/context"
FULL: dict[str, object] = {
    "size": "medium",
    "angle": "eye level",
    "movement": "handheld",
    "on_frame": True,
    "last_frame": "edit",
    "prompt_parts": ["start state", "action", "camera", "sound", "end state"],
    "prompt_words": 62,
    "prompt_chars": 380,
    "prompt_literals": ["One continuous take.", "The camera is locked off."],
}
WANTED = {
    "size": "a non-empty text",
    "angle": "a non-empty text",
    "movement": "a non-empty text",
    "on_frame": "true or false",
    "last_frame": "one of edit, next_shot, plates",
    "prompt_parts": "a list of non-empty texts",
    "prompt_words": "a whole number, 0 or more",
    "prompt_chars": "a whole number, 0 or more",
    "prompt_literals": "a list of non-empty texts",
}


class TestReadingAContext:
    def test_every_key_comes_from_its_own_value(self) -> None:
        assert RequestContext.read(FULL, WHERE) == RequestContext(
            size="medium",
            angle="eye level",
            movement="handheld",
            on_frame=True,
            last_frame="edit",
            prompt_parts=("start state", "action", "camera", "sound", "end state"),
            prompt_words=62,
            prompt_chars=380,
            prompt_literals=("One continuous take.", "The camera is locked off."),
        )

    def test_the_reader_knows_the_keys_and_words_of_the_shipped_schema(self) -> None:
        definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
        request = as_object(as_object(definitions["request"], "request")["properties"], "props")
        context = as_object(as_object(request["context"], "context")["properties"], "context")
        last_frame = as_object(context["last_frame"], "last_frame")

        assert tuple(context) == FIELDS == tuple(FULL)
        assert tuple(as_list(last_frame["enum"], "the words")) == LAST_FRAMES

    def test_an_empty_object_says_nothing(self) -> None:
        assert RequestContext.read({}, WHERE) == RequestContext()

    @pytest.mark.parametrize("key", FIELDS)
    def test_a_key_left_out_is_none(self, key: str) -> None:
        raw = {name: value for name, value in FULL.items() if name != key}

        assert getattr(RequestContext.read(raw, WHERE), key) is None

    @pytest.mark.parametrize("word", LAST_FRAMES)
    def test_each_way_of_making_the_last_frame_is_read(self, word: str) -> None:
        assert RequestContext.read({"last_frame": word}, WHERE).last_frame == word

    def test_the_ways_of_making_the_last_frame_are_the_three_of_the_contract(self) -> None:
        assert LAST_FRAMES == ("edit", "next_shot", "plates")

    def test_on_frame_false_is_kept_and_not_taken_for_unstated(self) -> None:
        assert RequestContext.read({"on_frame": False}, WHERE).on_frame is False

    def test_no_prompt_parts_is_an_empty_tuple_and_not_unstated(self) -> None:
        assert RequestContext.read({"prompt_parts": []}, WHERE).prompt_parts == ()

    def test_the_parts_of_a_prompt_keep_their_order_and_any_repeat(self) -> None:
        found = RequestContext.read({"prompt_parts": ["b", "a", "b"]}, WHERE)

        assert found.prompt_parts == ("b", "a", "b")

    def test_no_prompt_literals_is_an_empty_tuple_and_not_unstated(self) -> None:
        assert RequestContext.read({"prompt_literals": []}, WHERE).prompt_literals == ()

    def test_the_literals_of_a_prompt_keep_their_order_and_any_repeat(self) -> None:
        found = RequestContext.read({"prompt_literals": ["b.", "a.", "b."]}, WHERE)

        assert found.prompt_literals == ("b.", "a.", "b.")

    @pytest.mark.parametrize(("stated", "read"), [(0, 0), (12.0, 12), (1, 1)])
    def test_a_count_of_words_written_as_a_whole_float_is_a_whole_number(
        self, stated: float, read: int
    ) -> None:
        found = RequestContext.read({"prompt_words": stated}, WHERE)

        assert found.prompt_words == read
        assert isinstance(found.prompt_words, int)


class TestRefusedContexts:
    @pytest.mark.parametrize("raw", [[], "wide", None, 5])
    def test_anything_but_an_object_is_refused_naming_the_place(self, raw: object) -> None:
        with pytest.raises(ContextError, match=r"^requests\[3\]/context must be an object, got "):
            RequestContext.read(raw, WHERE)

    def test_keys_the_contract_does_not_know_are_named_in_order(self) -> None:
        with pytest.raises(ContextError) as caught:
            RequestContext.read({"size": "wide", "shot_id": "s1", "lens": "35mm"}, WHERE)

        assert str(caught.value) == (
            "requests[3]/context has fields the contract does not know: lens, shot_id"
        )

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("size", ""),
            ("size", 5),
            ("size", ["wide"]),
            ("angle", True),
            ("movement", {"kind": "pan"}),
            ("on_frame", 1),
            ("on_frame", "true"),
            ("last_frame", "Edit"),
            ("last_frame", "none"),
            ("last_frame", ""),
            ("last_frame", 2),
            ("last_frame", ["edit"]),
            ("prompt_parts", "camera"),
            ("prompt_parts", ["camera", ""]),
            ("prompt_parts", ["camera", 2]),
            ("prompt_parts", {"camera": 1}),
            ("prompt_words", -1),
            ("prompt_words", 4.5),
            ("prompt_words", "40"),
            ("prompt_words", True),
            ("prompt_words", []),
            ("prompt_words", float("inf")),
            ("prompt_words", -3.0),
            ("prompt_literals", "One take."),
            ("prompt_literals", ["One take.", ""]),
            ("prompt_literals", ["One take.", "  "]),
            ("prompt_literals", ["One take.", 2]),
            ("prompt_literals", {"take": 1}),
        ],
    )
    def test_a_value_the_contract_does_not_allow_is_refused_naming_the_key(
        self, key: str, value: object
    ) -> None:
        with pytest.raises(ContextError) as caught:
            RequestContext.read({key: value}, WHERE)

        assert str(caught.value).startswith(f"{WHERE}/{key} must be {WANTED[key]}, got ")

    @pytest.mark.parametrize("key", FIELDS)
    def test_a_json_null_is_refused_since_the_contract_has_no_null(self, key: str) -> None:
        with pytest.raises(ContextError) as caught:
            RequestContext.read({key: None}, WHERE)

        assert str(caught.value) == f"{WHERE}/{key} must be {WANTED[key]}, got null"

    def test_the_first_fault_in_the_order_of_the_contract_is_the_one_named(self) -> None:
        with pytest.raises(ContextError, match=r"/size must be "):
            RequestContext.read({"prompt_words": -1, "size": 7}, WHERE)


class TestWritingAContextBack:
    def test_a_read_context_writes_back_the_object_it_came_from(self) -> None:
        assert RequestContext.read(FULL, WHERE).as_dict() == FULL

    def test_only_the_keys_that_are_set_are_written(self) -> None:
        found = RequestContext(size="wide", prompt_words=9)

        assert found.as_dict() == {"size": "wide", "prompt_words": 9}

    def test_a_context_that_says_nothing_writes_an_empty_object(self) -> None:
        assert RequestContext().as_dict() == {}

    def test_false_zero_and_no_parts_are_written_as_the_values_they_are(self) -> None:
        found = RequestContext(on_frame=False, prompt_parts=(), prompt_words=0)

        assert found.as_dict() == {"on_frame": False, "prompt_parts": [], "prompt_words": 0}

    def test_the_keys_come_in_the_order_of_the_contract(self) -> None:
        found = RequestContext(prompt_words=3, size="wide", on_frame=True)

        assert list(found.as_dict()) == ["size", "on_frame", "prompt_words"]

    def test_the_parts_are_written_as_a_list_a_json_document_holds(self) -> None:
        written = RequestContext(prompt_parts=("a", "b")).as_dict()

        assert written["prompt_parts"] == ["a", "b"]
        assert isinstance(written["prompt_parts"], list)

    def test_the_literals_are_written_as_a_list_after_the_other_keys(self) -> None:
        written = RequestContext(prompt_literals=("A.", "B."), prompt_words=3).as_dict()

        assert list(written) == ["prompt_words", "prompt_literals"]
        assert written["prompt_literals"] == ["A.", "B."]
        assert isinstance(written["prompt_literals"], list)

    def test_changing_what_was_written_leaves_the_context_as_it_was(self) -> None:
        found = RequestContext(prompt_parts=("a", "b"))

        written = found.as_dict()
        written["prompt_parts"].append("c")  # type: ignore[attr-defined]

        assert found.prompt_parts == ("a", "b")


class TestBuildingAContext:
    @pytest.mark.parametrize(
        "changes",
        [
            {"size": ""},
            {"angle": 3},
            {"on_frame": 0},
            {"last_frame": "sideways"},
            {"prompt_parts": ["a"]},
            {"prompt_parts": ("a", "")},
            {"prompt_words": -1},
            {"prompt_words": 2.0},
            {"prompt_words": True},
            {"prompt_literals": ["A.", ""]},
            {"prompt_literals": ["A."]},
        ],
    )
    def test_the_same_rules_hold_for_a_value_built_in_code(
        self, changes: dict[str, object]
    ) -> None:
        with pytest.raises(ContextError, match=r" must be "):
            RequestContext(**changes)  # type: ignore[arg-type]

    def test_a_built_value_without_keys_says_nothing(self) -> None:
        assert RequestContext() == RequestContext.read({}, WHERE)


ONE_TAKE = "One continuous take."
LOCKED = "The camera is locked off."
SAID = '"Keep the lamp lit."'
LITERALS = RequestContext(prompt_literals=(ONE_TAKE, LOCKED, SAID))
WHOLE = f"Mara at the window. {ONE_TAKE} {LOCKED} She says {SAID}"


class TestTheLiteralsAPromptKeeps:
    def test_a_prompt_that_holds_every_literal_lost_none(self) -> None:
        assert LITERALS.lost_from(WHOLE) == ()

    @pytest.mark.parametrize(
        ("prompt", "lost"),
        [
            (WHOLE.replace(ONE_TAKE, ""), (ONE_TAKE,)),
            (WHOLE.replace(SAID, "Keep the lamp lit."), (SAID,)),
            (WHOLE.replace(LOCKED, "The camera is locked  off."), (LOCKED,)),
            (WHOLE.replace(LOCKED, LOCKED.lower()), (LOCKED,)),
            ("Mara at the window.", (ONE_TAKE, LOCKED, SAID)),
            (None, (ONE_TAKE, LOCKED, SAID)),
        ],
        ids=[
            "a sentence cut",
            "quotes dropped",
            "spaces changed",
            "case changed",
            "all",
            "no prompt",
        ],
    )
    def test_each_literal_not_found_word_for_word_is_lost_in_the_listed_order(
        self, prompt: str | None, lost: tuple[str, ...]
    ) -> None:
        assert LITERALS.lost_from(prompt) == lost

    def test_a_context_without_literals_asks_nothing_of_the_prompt(self) -> None:
        assert RequestContext(size="medium").lost_from(None) == ()

    def test_a_prompt_that_is_no_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="prompt must be a text or None, got 5"):
            LITERALS.lost_from(5)  # type: ignore[arg-type]
