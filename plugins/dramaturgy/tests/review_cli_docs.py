"""Setup for the tests of `dramakit review`: a run of the command and the files it works on."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from dramakit.cli import CommandLine
from dramakit.review_cli import review_command
from dramakit.review_data import ReviewData
from dramakit.rules import RuleRegistry
from fixtures_package import WritePackage
from fixtures_review import shipped_review as shipped_review  # the fixture
from fixtures_rules import TODAY
from review_docs import answer_of, entries_of
from review_docs import review_registry as review_registry  # the fixture

# The moment a page is written at, so a written_at can be compared.
NOW = datetime(2026, 10, 18, 16, 20, tzinfo=UTC)

Run = Callable[..., tuple[int, str, str]]
PutJson = Callable[[str, object], Path]
PutAnswer = Callable[..., Path]
Rewrite = Callable[[Path, Callable[[dict[str, Any]], object]], None]


@pytest.fixture
def run_review(review_registry: RuleRegistry, shipped_review: ReviewData) -> Run:
    """Runs `dramakit review ARGV` on the small registry and the shipped review data unless
    others are given; the status, what went to stdout and what went to stderr.
    """

    def run(
        *argv: str | Path,
        registry: RuleRegistry | None = None,
        review: ReviewData | None = None,
        today: date = TODAY,
        now: datetime = NOW,
    ) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        used, data = registry or review_registry, review or shipped_review
        command = review_command(lambda: used, lambda: data, lambda: today, lambda: now)
        status = CommandLine("dramakit", (command,)).run(
            ["review", *(str(each) for each in argv)], out, err
        )
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def put_json(tmp_path: Path) -> PutJson:
    """Writes a file beside the package; text is written as it is, anything else as JSON."""

    def put(name: str, data: object) -> Path:
        path = tmp_path / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    return put


@pytest.fixture
def put_answer(put_json: PutJson) -> PutAnswer:
    """Writes the answer of a judge for the pass of `IDS`; the keywords are those of `answer_of`."""

    def put(findings: Sequence[object] = (), **parts: Any) -> Path:  # noqa: ANN401 - as answer_of
        return put_json("answer.json", answer_of(findings, **parts).body)

    return put


@pytest.fixture
def package(write_package: WritePackage) -> Path:
    """The harbour example with its script beside it, in a folder of its own, without its waiver
    for the uncut rule, which no review test is about."""
    return write_package(base="plain")


@pytest.fixture
def rewrite() -> Rewrite:
    """Changes a package file in the layout the fixture writes it in."""

    def change(path: Path, edit: Callable[[dict[str, Any]], object]) -> None:
        document = json.loads(path.read_text(encoding="utf-8"))
        edit(document)
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")

    return change


def tail_of(path: Path) -> list[dict[str, object]]:
    """The entries of tail.findings of a package file."""
    return entries_of(json.loads(path.read_text(encoding="utf-8"))["tail"]["findings"])


def accepted_at(path: Path) -> list[dict[str, object]]:
    """The findings a gate wrote to its accepted file."""
    return entries_of(json.loads(path.read_text(encoding="utf-8")))
