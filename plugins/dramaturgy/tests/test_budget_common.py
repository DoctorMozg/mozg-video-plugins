"""What the budget checks share: the runtime and the number words."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.budget_common import num, percent, runtime_of, seconds
from dramakit.subject import Subject, Unavailable

MakeSubject = Callable[..., Subject]


class TestRuntime:
    def test_the_runtime_is_the_one_of_the_brief(self, make_subject: MakeSubject) -> None:
        assert runtime_of(make_subject()) == 16

    @pytest.mark.parametrize("runtime", [0, -5])
    def test_a_runtime_that_cannot_be_divided_by_is_a_missing_piece_not_a_bug(
        self, make_subject: MakeSubject, runtime: float
    ) -> None:
        with pytest.raises(
            Unavailable,
            match=rf"brief.runtime_s is {runtime}, and this check needs a runtime above 0",
        ):
            runtime_of(make_subject({"brief.runtime_s": runtime}))

    def test_a_runtime_just_above_zero_is_a_runtime(self, make_subject: MakeSubject) -> None:
        assert runtime_of(make_subject({"brief.runtime_s": 0.001})) == 0.001


class TestNumberWords:
    @pytest.mark.parametrize(
        ("value", "text"), [(8, "8"), (8.0, "8"), (7.5, "7.5"), (0.1 + 0.2, "0.3"), (-2, "-2")]
    )
    def test_a_number_loses_its_trailing_zero(self, value: float, text: str) -> None:
        assert num(value) == text

    @pytest.mark.parametrize(("value", "text"), [(8, "8 s"), (7.5, "7.5 s"), (0, "0 s")])
    def test_seconds_carry_their_unit(self, value: float, text: str) -> None:
        assert seconds(value) == text

    @pytest.mark.parametrize(
        ("share", "text"),
        [(0.1, "10 %"), (0.25, "25 %"), (1, "100 %"), (0.125, "12.5 %"), (0, "0 %")],
    )
    def test_a_share_is_worded_as_a_percentage(self, share: float, text: str) -> None:
        assert percent(share) == text
