"""The shared error type and the check that names a refused call."""

from __future__ import annotations

import pytest
from dvrkit.errors import ResolveError, require


class TestRequire:
    @pytest.mark.parametrize("answer", [False, None, "", [], 0])
    def test_an_empty_answer_is_a_refusal_that_names_the_action(self, answer: object) -> None:
        with pytest.raises(ResolveError, match="refused to add the marker at 24"):
            require(answer, "add the marker at 24")

    @pytest.mark.parametrize("answer", [True, ["item"], "JOB-1", 1])
    def test_a_real_answer_passes(self, answer: object) -> None:
        require(answer, "anything")

    @pytest.mark.parametrize("action", ["", "  ", "\n"])
    def test_a_check_with_no_action_name_is_a_programming_error(self, action: str) -> None:
        with pytest.raises(ValueError, match="name of the action"):
            require(True, action)

    def test_the_error_is_a_runtime_error_so_callers_can_catch_it_broadly(self) -> None:
        assert issubclass(ResolveError, RuntimeError)
