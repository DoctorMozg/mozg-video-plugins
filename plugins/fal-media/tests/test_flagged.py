"""The input a content filter flagged: read from the error of fal or the ledger, kept, and told."""

from __future__ import annotations

import pytest
from falkit.flagged import MAX_CHARS, MAX_LABELS, MAX_PARTS, MODEL_LABEL, Flagged

PROMPT = Flagged(("body", "prompt"), ("sexual",))
SECOND_IMAGE = Flagged(("body", "image_urls", 1), ("violence", MODEL_LABEL))


class TestReadingARecord:
    def test_the_place_and_the_labels_are_kept_and_the_rest_of_the_error_is_not(self) -> None:
        record = {
            "loc": ["body", "image_urls", 1],
            "categories": ["violence"],
            "msg": "m",
            "type": "content_policy_violation",
            "input": "the prompt that fal echoes",
        }

        assert Flagged.from_record(record) == Flagged(("body", "image_urls", 1), ("violence",))

    def test_a_place_without_labels_is_kept(self) -> None:
        assert Flagged.from_record({"loc": ["body", "prompt"]}) == Flagged(("body", "prompt"))

    def test_labels_without_a_place_are_kept(self) -> None:
        assert Flagged.from_record({"categories": ["hate"]}) == Flagged(categories=("hate",))

    @pytest.mark.parametrize(
        "record",
        [
            {},
            {"msg": "m", "type": "t"},
            {"loc": [], "categories": []},
            {"loc": "body", "categories": "sexual"},
            {"loc": None, "categories": None},
            {"loc": {"body": 1}, "categories": {"sexual": 1}},
            {"loc": ["", "  "], "categories": ["", " \n "]},
            {"loc": [True, -1, 1.5, None, ["x"]], "categories": [1, None, ["x"]]},
        ],
        ids=[
            "empty",
            "other fields only",
            "empty lists",
            "texts for lists",
            "nulls",
            "objects for lists",
            "blank names",
            "items of the wrong kind",
        ],
    )
    def test_a_record_that_names_neither_gives_nothing(self, record: dict[str, object]) -> None:
        assert Flagged.from_record(record) is None

    def test_a_step_that_is_no_name_or_index_is_dropped_and_the_others_stay(self) -> None:
        loc = ["body", True, -1, 1.5, None, "image_urls", 0, ""]

        assert Flagged.from_record({"loc": loc}) == Flagged(("body", "image_urls", 0))

    def test_a_label_that_is_no_text_is_dropped_and_the_others_stay(self) -> None:
        found = Flagged.from_record({"categories": ["sexual", 3, None, "", "violence"]})

        assert found == Flagged(categories=("sexual", "violence"))

    def test_labels_keep_their_order_and_lose_their_repeats(self) -> None:
        found = Flagged.from_record({"categories": ["violence", "sexual", "violence"]})

        assert found == Flagged(categories=("violence", "sexual"))

    @pytest.mark.parametrize(
        ("name", "kept"),
        [
            ("two\nlines", "two lines"),
            ("  spaced   out ", "spaced out"),
            ("x" * 100, "x" * (MAX_CHARS - 3) + "..."),
            ("x" * MAX_CHARS, "x" * MAX_CHARS),
            ("тело", "тело"),
        ],
        ids=["line break", "blanks", "too long", "just fits", "unicode"],
    )
    def test_a_name_is_made_one_line_and_cut_to_a_length_that_reads(
        self, name: str, kept: str
    ) -> None:
        found = Flagged.from_record({"loc": [name], "categories": [name]})

        assert found == Flagged((kept,), (kept,))

    def test_only_the_first_steps_and_labels_are_kept(self) -> None:
        names = [f"n{number}" for number in range(MAX_PARTS + MAX_LABELS)]

        found = Flagged.from_record({"loc": names, "categories": names})

        assert found == Flagged(tuple(names[:MAX_PARTS]), tuple(names[:MAX_LABELS]))

    def test_the_limit_is_on_the_distinct_labels_and_not_on_the_listed_ones(self) -> None:
        listed = ["same"] * MAX_LABELS + ["other"]

        assert Flagged.from_record({"categories": listed}) == Flagged(categories=("same", "other"))

    @pytest.mark.parametrize("record", [None, "body", ["loc"], 5])
    def test_what_is_no_mapping_is_refused(self, record: object) -> None:
        with pytest.raises(ValueError, match=r"^record must be a mapping, got "):
            Flagged.from_record(record)  # type: ignore[arg-type]


class TestAsARecord:
    def test_both_fields_are_written_as_lists(self) -> None:
        assert SECOND_IMAGE.as_record() == {
            "loc": ["body", "image_urls", 1],
            "categories": ["violence", MODEL_LABEL],
        }

    @pytest.mark.parametrize(
        ("flagged", "record"),
        [
            (Flagged(("body", "prompt")), {"loc": ["body", "prompt"]}),
            (Flagged(categories=("hate",)), {"categories": ["hate"]}),
            (Flagged(), {}),
        ],
        ids=["a place only", "labels only", "nothing"],
    )
    def test_a_field_that_is_empty_is_left_out(
        self, flagged: Flagged, record: dict[str, list[str]]
    ) -> None:
        assert flagged.as_record() == record

    @pytest.mark.parametrize("flagged", [PROMPT, SECOND_IMAGE, Flagged(("тело", 0), ("насилие",))])
    def test_what_is_written_is_read_back_the_same(self, flagged: Flagged) -> None:
        assert Flagged.from_record(flagged.as_record()) == flagged


class TestThePlace:
    @pytest.mark.parametrize(
        ("flagged", "place"),
        [
            (PROMPT, "body.prompt"),
            (SECOND_IMAGE, "body.image_urls.1"),
            (Flagged(("body", "image_urls", 0)), "body.image_urls.0"),
            (Flagged(categories=("hate",)), ""),
        ],
        ids=["a field", "an item of a list", "the first item", "no place"],
    )
    def test_it_reads_as_a_path(self, flagged: Flagged, place: str) -> None:
        assert flagged.place == place


class TestTheSentence:
    @pytest.mark.parametrize(
        ("flagged", "kind", "sentence"),
        [
            (
                PROMPT,
                "content_policy",
                "fal's safety check or a partner's filter flagged body.prompt (sexual)",
            ),
            (
                SECOND_IMAGE,
                "content_policy",
                "the model's own moderation flagged body.image_urls.1 (violence, model_moderated)",
            ),
            (
                Flagged(("body", "prompt")),
                "model_moderated",
                "the model's own moderation flagged body.prompt (no label given)",
            ),
            (
                Flagged(categories=("hate",)),
                "content_policy",
                "fal's safety check or a partner's filter flagged an input that fal did not name "
                "(hate)",
            ),
            (
                Flagged(("body", "prompt"), ("harassment", "hate")),
                "content_policy",
                "fal's safety check or a partner's filter flagged body.prompt (harassment, hate)",
            ),
            (
                Flagged(("тело",), ("насилие",)),
                "content_policy",
                "fal's safety check or a partner's filter flagged тело (насилие)",
            ),
        ],
        ids=[
            "the filter of fal or a partner",
            "the model, by its label",
            "the model, by the kind",
            "no place",
            "several labels",
            "unicode",
        ],
    )
    def test_it_says_whose_filter_flagged_which_input_and_with_what_labels(
        self, flagged: Flagged, kind: str, sentence: str
    ) -> None:
        assert flagged.sentence(kind) == sentence

    @pytest.mark.parametrize("kind", ["validation", "server", "unclassified"])
    def test_only_the_kind_model_moderated_makes_the_filter_the_models(self, kind: str) -> None:
        assert PROMPT.sentence(kind).startswith("fal's safety check or a partner's filter ")

    @pytest.mark.parametrize("kind", [None, 5, ["content_policy"]])
    def test_a_kind_that_is_no_text_is_refused(self, kind: object) -> None:
        with pytest.raises(ValueError, match=r"^kind must be a text, got "):
            PROMPT.sentence(kind)  # type: ignore[arg-type]
