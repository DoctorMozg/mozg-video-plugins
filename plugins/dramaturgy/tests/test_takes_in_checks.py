"""A package with takes and windows goes through every check as one package: a shot that shows a
window of another take is not asked of the generator, and is judged by what it plays.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from take_docs import reuse_of, windowed

CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]


def windows(take_s: int = 8, first: float = 4, last: float = 8) -> dict[str, object]:
    """s01 makes `take_s` seconds and plays the first four; s03 plays `first` to `last` of them."""

    def shots(old: list[dict[str, object]]) -> list[dict[str, object]]:
        owner = {**old[0], **windowed(0, 4, take_s=take_s)}
        reuse = {**old[2], **reuse_of("s01", first, last, transition="cut")}
        return [owner, old[1], {k: v for k, v in reuse.items() if v is not None}, *old[3:]]

    return {"shots": shots}


def found(report: dict[str, Any], rule: str) -> list[str]:
    return [each["path"] for each in report["findings"] if each["rule"] == rule]


def errors_of(report: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        (each["rule"], each["path"]) for each in report["findings"] if each["severity"] == "error"
    ]


class TestAWindowOfATake:
    def test_it_raises_no_error_in_a_package_that_is_otherwise_sound(
        self, check_package: CheckPackage
    ) -> None:
        _, report, err = check_package(windows())

        assert (errors_of(report), err) == ([], "")

    @pytest.mark.parametrize(
        "rule", ["SHT-004", "SHT-046", "SHT-047", "SHT-048", "SHT-015", "SHT-020", "SHT-022"]
    )
    def test_it_is_not_judged_as_a_shot_that_makes_a_request(
        self, check_package: CheckPackage, rule: str
    ) -> None:
        _, report, _ = check_package(windows())

        assert found(report, rule) == []

    def test_the_checks_of_takes_and_of_the_clip_window_ran(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(windows())

        ran = {each["rule"] for each in report["ran"]}
        assert {"SHT-001", "SHT-051", "SHT-052"} <= ran

    def test_the_take_asked_is_the_one_held_to_the_clip_window(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(windows(take_s=40))

        assert found(report, "SHT-001") == ["shots[0].take_s"]

    def test_a_window_of_any_length_is_no_fault_of_the_clip_window(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(windows(first=6, last=7))

        assert found(report, "SHT-001") == []
