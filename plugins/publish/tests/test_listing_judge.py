"""The judged half of the listing: the round folder, the gate on an answer and LST-015."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from fixtures_package import WritePackage
from listing_docs import WriteListing, make_listing_document, write_listing
from pubkit.app import main
from pubkit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from pubkit.rules import RuleRegistry, Tier

__all__ = ["make_listing_document", "write_listing"]

TITLE = "targets.youtube_short.title"
TWIST = "He opens the door and nothing is the same again"
Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run() -> Run:
    def go(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main([str(each) for each in argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return go


@pytest.fixture
def answer(tmp_path: Path) -> Callable[..., Path]:
    def put(findings: list[object] | None = None, result: str = "holds") -> Path:
        body = {
            "checked": [{"rule": "LST-015", "result": result, "evidence": "read listing.txt"}],
            "findings": findings or [],
        }
        path = tmp_path / "answer.json"
        path.write_text(json.dumps(body), encoding="utf-8")
        return path

    return put


def twist_finding(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "rule": "LST-015",
        "severity": "error",
        "message": "The title promises a change of the world that no beat holds.",
        "quote": f'{TITLE} is "{TWIST}"; film.txt holds no change of the world',
        "path": TITLE,
        "suggested_fix": "Name what the film shows: a fisherman leaving a misty harbour.",
    }
    return {**base, **changes}


class TestTheRule:
    def test_it_is_a_reviewed_invariant_that_no_waiver_covers(
        self, shipped_registry: RuleRegistry
    ) -> None:
        rule = shipped_registry.rule("LST-015")

        assert (rule.tier, rule.override.value, rule.runnable) == (Tier.REVIEWED, "never", False)
        assert shipped_registry.judged() == (rule,)

    def test_the_script_checks_do_not_run_it(self, run: Run, write_listing: WriteListing) -> None:
        status, out, _ = run("listing", "check", write_listing())

        assert status == EXIT_OK
        assert "LST-015" not in out

    def test_it_can_be_shown_with_its_evidence(self, run: Run) -> None:
        status, out, _ = run("rules", "show", "LST-015")

        assert status == EXIT_OK
        assert "UNTESTED" in out
        assert "twist" in out

    def test_a_rule_nobody_wrote_is_refused(self, run: Run) -> None:
        status, _, err = run("rules", "show", "LST-099")

        assert status == EXIT_USAGE
        assert "no rule LST-099" in err


class TestTheSheet:
    def test_the_judge_gets_the_texts_the_film_and_the_rule(
        self, run: Run, write_listing: WriteListing, write_package: WritePackage, tmp_path: Path
    ) -> None:
        folder = tmp_path / "round"

        status, out, _ = run(
            "listing", "sheet", write_listing(), "--package", write_package(), "--out", folder
        )

        assert status == EXIT_OK
        assert "listing.txt:" in out
        texts = (folder / "listing.txt").read_text(encoding="utf-8")
        assert f"{TITLE}: A fisherman leaves a misty harbour\n" in texts
        assert "targets.tiktok.caption: " in texts
        film = (folder / "film.txt").read_text(encoding="utf-8")
        assert "b1 (beat): " in film
        assert "script:\n" in film
        assert (
            (folder / "rules.md")
            .read_text(encoding="utf-8")
            .startswith("LST-015 (a finding is error at most): ")
        )

    def test_the_log_of_the_writer_is_not_on_it(
        self, run: Run, write_listing: WriteListing, write_package: WritePackage, tmp_path: Path
    ) -> None:
        listing = write_listing(
            {"rejected": [{"target": "tiktok", "field": "caption", "text": TWIST, "reason": "x"}]}
        )

        run("listing", "sheet", listing, "--package", write_package(), "--out", tmp_path / "r")

        assert TWIST not in (tmp_path / "r" / "listing.txt").read_text(encoding="utf-8")

    def test_the_facts_are_printed_on_their_own(
        self, run: Run, write_package: WritePackage
    ) -> None:
        status, out, _ = run("listing", "facts", write_package())

        assert status == EXIT_OK
        assert "brief.idea: " in out
        assert "narration_s01 (narration): " in out


class TestTheSeriesLine:
    def test_a_declared_series_is_a_packaging_line_of_film_txt(
        self, run: Run, write_listing: WriteListing, write_package: WritePackage, tmp_path: Path
    ) -> None:
        listing = write_listing({"series": {"title": "Harbour Days", "episode": 7, "episodes": 10}})

        run("listing", "sheet", listing, "--package", write_package(), "--out", tmp_path / "r")

        film = (tmp_path / "r" / "film.txt").read_text(encoding="utf-8")
        assert film.startswith(
            "series (packaging, declared in the listing): Harbour Days, episode 7 of 10\n"
        )

    def test_a_listing_outside_a_series_adds_none(
        self, run: Run, write_listing: WriteListing, write_package: WritePackage, tmp_path: Path
    ) -> None:
        run(
            "listing",
            "sheet",
            write_listing(),
            "--package",
            write_package(),
            "--out",
            tmp_path / "r",
        )

        assert "series (packaging" not in (tmp_path / "r" / "film.txt").read_text(encoding="utf-8")


class TestAnotherScript:
    def test_the_given_script_replaces_the_one_of_the_package(
        self, run: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        script = tmp_path / "other.txt"
        script.write_text("First line\nSecond line\n", encoding="utf-8")

        status, out, _ = run("listing", "facts", write_package(), "--script", script)

        assert status == EXIT_OK
        assert "script:\n   1  First line\n   2  Second line\n" in out
        assert "narration_s01 (narration): " in out

    def test_the_sheet_takes_it_too(
        self, run: Run, write_listing: WriteListing, write_package: WritePackage, tmp_path: Path
    ) -> None:
        script = tmp_path / "other.txt"
        script.write_text("Only line\n", encoding="utf-8")
        folder = tmp_path / "round"

        run(
            "listing", "sheet", write_listing(), "--package", write_package(),
            "--script", script, "--out", folder,
        )  # fmt: skip

        assert "   1  Only line" in (folder / "film.txt").read_text(encoding="utf-8")


class TestTheGate:
    def test_a_confirmed_finding_is_kept_and_written(
        self,
        run: Run,
        answer: Callable[..., Path],
        write_listing: WriteListing,
        tmp_path: Path,
    ) -> None:
        listing = write_listing({TITLE: TWIST})
        kept = tmp_path / "kept.json"

        status, out, _ = run(
            "listing", "gate", listing, answer([twist_finding()], "finding"), "--out", kept
        )

        assert status == EXIT_OK
        assert out.splitlines()[0] == f"kept LST-015 {TITLE}"
        assert out.splitlines()[-1] == "gate: 1 kept, 0 withdrawn, unjudged: none"
        assert [each["path"] for each in json.loads(kept.read_text())] == [TITLE]

    def test_a_listing_the_judge_found_sound_passes(
        self,
        run: Run,
        answer: Callable[..., Path],
        write_listing: WriteListing,
        tmp_path: Path,
    ) -> None:
        status, out, _ = run(
            "listing", "gate", write_listing(), answer(), "--out", tmp_path / "kept.json"
        )

        assert status == EXIT_OK
        assert out.splitlines()[-1] == "gate: 0 kept, 0 withdrawn, unjudged: none"
        assert json.loads((tmp_path / "kept.json").read_text()) == []

    @pytest.mark.parametrize(
        ("changes", "reason"),
        [
            ({"quote": 'targets.youtube_short.title is "A heron screams"'}, "no double-quoted"),
            ({"quote": "the title promises a twist"}, "no double-quoted"),
            ({"path": "targets.youtube_short.hashtags[0]"}, "is no title, description"),
            ({"rule": "LST-011"}, "not one of this round"),
            ({"severity": "fatal"}, "severity fatal"),
            ({"message": " "}, "message is missing"),
        ],
    )
    def test_a_finding_the_listing_does_not_back_is_withdrawn(
        self,
        run: Run,
        answer: Callable[..., Path],
        write_listing: WriteListing,
        tmp_path: Path,
        changes: Mapping[str, object],
        reason: str,
    ) -> None:
        listing = write_listing({TITLE: TWIST})

        status, out, _ = run(
            "listing",
            "gate",
            listing,
            answer([twist_finding(**changes)], "finding"),
            "--out",
            tmp_path / "kept.json",
        )

        assert status == EXIT_FAILED
        assert "withdrawn " in out
        assert reason in out
        assert "gate: 0 kept, 1 withdrawn" in out

    def test_a_quote_of_a_rejected_draft_is_not_the_text_of_a_listing(
        self,
        run: Run,
        answer: Callable[..., Path],
        write_listing: WriteListing,
        tmp_path: Path,
    ) -> None:
        rejected = {"target": "youtube_short", "field": "title", "text": TWIST, "reason": "x"}
        listing = write_listing({"rejected": [rejected]})

        status, out, _ = run(
            "listing",
            "gate",
            listing,
            answer([twist_finding()], "finding"),
            "--out",
            tmp_path / "k",
        )

        assert status == EXIT_FAILED
        assert "no double-quoted text" in out

    def test_a_rule_left_unjudged_fails_the_gate(
        self, run: Run, write_listing: WriteListing, tmp_path: Path
    ) -> None:
        empty = tmp_path / "answer.json"
        empty.write_text(json.dumps({"checked": [], "findings": []}), encoding="utf-8")

        status, out, _ = run("listing", "gate", write_listing(), empty, "--out", tmp_path / "k")

        assert status == EXIT_FAILED
        assert out.splitlines()[-1] == "gate: 0 kept, 0 withdrawn, unjudged: LST-015"

    def test_an_answer_found_in_prose_and_a_fence_is_read(
        self, run: Run, write_listing: WriteListing, tmp_path: Path
    ) -> None:
        body = {"checked": [{"rule": "LST-015", "result": "holds", "evidence": "read it"}]}
        path = tmp_path / "answer.txt"
        path.write_text("Here:\n```json\n" + json.dumps({**body, "findings": []}) + "\n```\n")

        status, _, _ = run("listing", "gate", write_listing(), path, "--out", tmp_path / "k")

        assert status == EXIT_OK

    def test_an_answer_that_is_no_object_is_refused(
        self, run: Run, write_listing: WriteListing, tmp_path: Path
    ) -> None:
        path = tmp_path / "answer.json"
        path.write_text("no judge spoke", encoding="utf-8")

        status, _, err = run("listing", "gate", write_listing(), path, "--out", tmp_path / "k")

        assert status == EXIT_USAGE
        assert "holds no object" in err
