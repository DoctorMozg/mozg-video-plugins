"""`dramakit shots set` rewrites a shot field and drops the findings it made stale."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fixtures_package import WritePackage
from quote_docs import recording
from shipped_docs import run_shipped

Run = Callable[..., tuple[int, str, str]]
OLD_ACTION = "moored fishing boats rock gently, nobody in frame"
QUOTE = f'shots[0].action reads "{OLD_ACTION}"'
NEW_ACTION = "a gull lands on the nearest mooring post"


@pytest.fixture
def run() -> Run:
    def go(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = run_shipped([str(each) for each in argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return go


def read(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def stale_finding(quote: str = QUOTE) -> dict[str, object]:
    return recording(path="shots[0].action", quote=quote)


class TestSettingAField:
    @pytest.mark.parametrize("field", ["action", "start_state", "end_state"])
    def test_the_field_of_that_shot_alone_takes_the_text(
        self, run: Run, write_package: WritePackage, field: str
    ) -> None:
        package = write_package()
        before = read(package)

        status, out, _ = run("shots", "set", package, "s01", field, NEW_ACTION)

        after = read(package)
        assert status == 0
        assert after["shots"][0][field] == NEW_ACTION
        assert after["shots"][1:] == before["shots"][1:]
        assert f"s01.{field}:" in out
        assert NEW_ACTION in out

    def test_the_old_text_is_printed_with_the_new(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package()
        old = read(package)["shots"][0]["action"]

        _, out, _ = run("shots", "set", package, "s01", "action", NEW_ACTION)

        assert f"s01.action: {old!r} -> {NEW_ACTION!r}" in out

    @pytest.mark.parametrize(
        ("shot", "text", "complaint"),
        [("s99", NEW_ACTION, "s99 is no shot"), ("s01", "   ", "needs text")],
    )
    def test_a_missing_shot_or_blank_text_is_refused_and_nothing_is_written(
        self, run: Run, write_package: WritePackage, shot: str, text: str, complaint: str
    ) -> None:
        package = write_package()
        before = package.read_text(encoding="utf-8")

        status, _, err = run("shots", "set", package, shot, "action", text)

        assert status == 2
        assert complaint in err
        assert package.read_text(encoding="utf-8") == before


class TestFindingsMadeStale:
    def test_a_finding_that_quoted_the_old_text_is_dropped_with_a_note(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package(stale_finding())
        held = len(read(package)["tail"]["findings"])

        _, out, _ = run("shots", "set", package, "s01", "action", NEW_ACTION)

        findings = read(package)["tail"]["findings"]
        assert len(findings) == held - 1
        assert not any(each.get("quote") == QUOTE for each in findings)
        assert "is dropped: the quoted text is no longer in the artifact" in out

    def test_a_finding_about_another_shot_stays(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package(stale_finding())
        held = read(package)["tail"]["findings"]

        run("shots", "set", package, "s02", "action", NEW_ACTION)

        assert read(package)["tail"]["findings"] == held

    def test_a_finding_that_was_stale_before_the_edit_is_left_for_the_review_commands(
        self, run: Run, write_package: WritePackage
    ) -> None:
        package = write_package(stale_finding('shots[0].action reads "a text nobody wrote"'))
        held = read(package)["tail"]["findings"]

        _, out, _ = run("shots", "set", package, "s01", "action", NEW_ACTION)

        assert read(package)["tail"]["findings"] == held
        assert "dropped" not in out
