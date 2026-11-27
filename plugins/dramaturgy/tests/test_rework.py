"""`dramakit rework`: one change through every layer, then approved or undone as a whole."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fixtures_package import WritePackage
from shipped_docs import run_shipped

Run = Callable[..., tuple[int, str, str]]
OLD_LINE = "The harbour wakes before the town does."
NEW_LINE = "The harbour wakes long before the town does."


@pytest.fixture
def run() -> Run:
    def go(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = run_shipped([str(each) for each in argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return go


@pytest.fixture
def package(write_package: WritePackage, run: Run) -> Path:
    path = write_package({"brief.film_folder": "Film"})
    assert run("package", "seal", path)[0] == 0
    return path


def read(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def apply_change(path: Path) -> None:
    """The creative change: a warmer tone, a longer opening line, in brief, script and sound."""
    script = path.parent / read(path)["script"]["file"]
    script.write_text(script.read_text("utf-8").replace(OLD_LINE, NEW_LINE), encoding="utf-8")
    document = read(path)
    document["brief"]["tone"] = "warm and unhurried"
    document["narration"][0]["text"] = NEW_LINE
    document["narration"][0]["tts_text"] = f"[calm] {NEW_LINE}"
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def snapshot(folder: Path) -> dict[str, bytes]:
    return {each.name: each.read_bytes() for each in folder.iterdir() if each.is_file()}


class TestOnePass:
    def test_one_change_reaches_every_layer_in_one_diff_and_the_checks_pass(
        self, run: Run, package: Path
    ) -> None:
        assert run("rework", "begin", package, "--change", "make it warmer")[0] == 0

        apply_change(package)
        assert run("script", "fill", package)[0] == 0
        assert run("package", "seal", package)[0] == 0
        assert run("check", package, "--stage", "package")[0] == 0
        export = package.parent / "export" / "r2"
        export.mkdir(parents=True)
        assert run("package", "export", package, "--generation-plan", export / "plan.json")[0] == 0
        status, diff, _ = run("rework", "diff", package)

        assert status == 0
        lines = diff.splitlines()
        assert lines[0] == "Rework r1: make it warmer"
        assert "brief: 1 change(s)" in lines
        assert any(line.startswith("  brief.tone:") for line in lines)
        assert any(line.startswith("audio:") and "unchanged" not in line for line in lines)
        assert any("narration[narration_s01].text" in line for line in lines)
        assert any(line.startswith("  +") and "long before" in line for line in lines)
        assert any(line.startswith("  script.sha256") for line in lines)
        assert "  new export folder: export/r2" in lines
        assert "bible: unchanged" in lines

    def test_the_combined_page_carries_the_diff_as_its_gate_message(
        self, run: Run, package: Path, tmp_path: Path
    ) -> None:
        run("rework", "begin", package, "--change", "make it warmer")
        apply_change(package)
        message = tmp_path / "gate.txt"
        message.write_text(run("rework", "diff", package)[1], encoding="utf-8")

        status, _, _ = run(
            "review",
            "page",
            package,
            "--no-open",
            "--gate",
            "rework-r1",
            "--asks",
            "Approve the change as a whole",
            "--message",
            message,
        )

        data = (package.parent / "Film" / "review" / "data" / "drama.js").read_text("utf-8")
        assert status == 0
        assert "brief.tone" in data
        assert "rework-r1" in data


class TestReject:
    def test_reject_puts_every_layer_back_and_moves_the_new_export_aside(
        self, run: Run, package: Path
    ) -> None:
        before = snapshot(package.parent)
        run("rework", "begin", package, "--change", "make it warmer")
        apply_change(package)
        (package.parent / "brief.md").write_text("a view made during the rework", encoding="utf-8")
        (package.parent / "export" / "r1").mkdir(parents=True)
        (package.parent / "export" / "r1" / "plan.json").write_text("{}", encoding="utf-8")

        status, out, _ = run("rework", "reject", package)

        assert status == 0
        after = snapshot(package.parent)
        assert {name: after[name] for name in before} == before
        assert set(after) == set(before)
        assert not (package.parent / "export" / "r1").exists()
        kept = package.parent / "rework" / "r1" / "rejected" / "export" / "r1"
        assert (kept / "plan.json").is_file()
        assert "moved aside: brief.md" in out
        assert run("rework", "diff", package)[0] == 2

    def test_after_a_reject_a_new_rework_may_begin(self, run: Run, package: Path) -> None:
        run("rework", "begin", package, "--change", "one")
        run("rework", "reject", package)

        status, out, _ = run("rework", "begin", package, "--change", "two")

        assert status == 0
        assert out.startswith("rework r2 open")


class TestOneAtATime:
    def test_a_second_begin_is_refused_while_one_is_open(self, run: Run, package: Path) -> None:
        run("rework", "begin", package, "--change", "one")

        status, _, err = run("rework", "begin", package, "--change", "two")

        assert status == 2
        assert "rework r1 is still open" in err

    def test_approve_keeps_the_new_state_and_closes_the_rework(
        self, run: Run, package: Path
    ) -> None:
        run("rework", "begin", package, "--change", "one")
        apply_change(package)
        edited = package.read_bytes()

        assert run("rework", "approve", package)[0] == 0

        assert package.read_bytes() == edited
        assert run("rework", "reject", package)[0] == 2

    def test_a_blank_change_is_refused(self, run: Run, package: Path) -> None:
        status, _, err = run("rework", "begin", package, "--change", "  ")

        assert status == 2
        assert "needs the change in words" in err
