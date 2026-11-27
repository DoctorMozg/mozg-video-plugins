"""The verdict on a file: what a ledger can hold, and how it reads in the document."""

from __future__ import annotations

import pytest
from falkit.file_review import VERDICTS, Review, check_verdict

DIGEST = "a" * 64


class TestTheVerdicts:
    def test_a_picture_passes_or_is_made_again(self) -> None:
        assert VERDICTS == ("pass", "redo")


class TestCheckVerdict:
    @pytest.mark.parametrize(
        ("verdict", "reason"),
        [
            ("pass", None),
            ("pass", "hands out of frame"),
            ("redo", "the left hand has six fingers"),
            ("redo", "дым и ключ"),
        ],
        ids=["bare pass", "pass with a remark", "redo", "unicode reason"],
    )
    def test_a_verdict_the_ledger_can_hold_is_accepted(
        self, verdict: str, reason: str | None
    ) -> None:
        check_verdict(verdict, reason)

    @pytest.mark.parametrize(
        "verdict", ["", "PASS", "Redo", "fail", "retry", None, 1, True, ["pass"]]
    )
    def test_a_word_other_than_pass_or_redo_is_refused(self, verdict: object) -> None:
        with pytest.raises(ValueError, match=r"^verdict must be one of pass, redo, got "):
            check_verdict(verdict, "x")

    def test_a_redo_without_a_reason_is_refused_with_what_to_do(self) -> None:
        with pytest.raises(ValueError, match=r"^a redo needs a reason: say what is wrong"):
            check_verdict("redo", None)

    @pytest.mark.parametrize("reason", ["", "   ", "\n"])
    @pytest.mark.parametrize("verdict", VERDICTS)
    def test_a_reason_that_is_blank_is_refused_for_either_verdict(
        self, verdict: str, reason: str
    ) -> None:
        with pytest.raises(ValueError, match=r"^reason must be a non-empty text, got "):
            check_verdict(verdict, reason)

    @pytest.mark.parametrize("reason", [5, ["x"], True, b"x"])
    def test_a_reason_that_is_no_text_is_refused(self, reason: object) -> None:
        with pytest.raises(ValueError, match=r"^reason must be a non-empty text, got "):
            check_verdict("pass", reason)


class TestReview:
    def test_a_pass_is_written_as_the_verdict_alone(self) -> None:
        assert Review(DIGEST, "pass").as_record() == {"verdict": "pass"}

    def test_a_remark_on_a_pass_is_written_beside_it(self) -> None:
        record = Review(DIGEST, "pass", "hands out of frame").as_record()

        assert record == {"verdict": "pass", "reason": "hands out of frame"}

    def test_a_redo_is_written_with_its_reason(self) -> None:
        record = Review(DIGEST, "redo", "a door without a frame").as_record()

        assert record == {"verdict": "redo", "reason": "a door without a frame"}

    @pytest.mark.parametrize(
        "digest",
        ["", "ABC", "a" * 63, "a" * 65, "A" * 64, "g" * 64, None, 7],
        ids=["empty", "short", "one short", "one long", "upper case", "not hex", "null", "number"],
    )
    def test_a_hash_that_is_not_64_lowercase_hex_digits_is_refused(self, digest: object) -> None:
        with pytest.raises(ValueError, match=r"^sha256 must be 64 lowercase hex digits, got "):
            Review(digest, "pass")  # type: ignore[arg-type]

    def test_a_redo_without_a_reason_cannot_be_made(self) -> None:
        with pytest.raises(ValueError, match="a redo needs a reason"):
            Review(DIGEST, "redo")

    def test_it_cannot_be_changed_once_made(self) -> None:
        review = Review(DIGEST, "pass")

        with pytest.raises(AttributeError):
            review.verdict = "redo"  # type: ignore[misc]

    def test_two_reviews_with_the_same_content_are_equal(self) -> None:
        assert Review(DIGEST, "redo", "x") == Review(DIGEST, "redo", "x")
        assert Review(DIGEST, "redo", "x") != Review(DIGEST, "redo", "y")
