"""`dramakit viewer key`: the probes of a package and the leak lint."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main
from dramakit.viewer_key import LeakError, check_leak, content_words
from fixtures_package import WritePackage

Run = Callable[..., tuple[int, str, str]]
Key = dict[str, Any]


@pytest.fixture
def run_viewer(tmp_path: Path) -> Run:
    def run(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["viewer", *(str(each) for each in argv)], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def make_key(run_viewer: Run, write_package: WritePackage, tmp_path: Path) -> Callable[..., Key]:
    def make(edits: dict[str, object] | None = None, *, base: str = "harbour") -> Key:
        package = write_package(edits, base=base)
        out = tmp_path / "key.json"
        status, _, err = run_viewer("key", package, "--out", out)
        assert (status, err) == (0, "")
        key: Key = json.loads(out.read_text(encoding="utf-8"))
        return key

    return make


class TestContentWords:
    def test_case_punctuation_stopwords_and_plurals_are_dropped(self) -> None:
        assert content_words("The Boats, and the fisherman's NET!") == {"boat", "fisherman", "net"}

    def test_ies_and_ss_endings_stem_sensibly(self) -> None:
        assert content_words("stories glass") == {"story", "glass"}


class TestLeakLint:
    def test_a_question_with_a_word_of_its_answer_is_refused_naming_the_probe(self) -> None:
        with pytest.raises(LeakError, match=r"probe P03.*\['pier'\]"):
            check_leak("P03", "Who stands on the pier?", "the fisherman waits at the pier")

    def test_a_plural_in_the_question_still_leaks(self) -> None:
        with pytest.raises(LeakError):
            check_leak("P01", "Where are the boats?", "one boat is out")

    def test_allowed_words_are_no_leak(self) -> None:
        check_leak("P01", "Where is the boat?", "the boat is out at sea", allowed={"boat"})

    def test_a_question_without_the_words_passes(self) -> None:
        check_leak("P01", "What is the film for?", "calm of a slow day")


class TestProbes:
    def test_a_package_with_facts_gets_one_probe_per_fact_then_claim(
        self, make_key: Callable[..., Key]
    ) -> None:
        key = make_key()

        probes = key["probes"]
        assert [(p["id"], p["kind"]) for p in probes] == [
            ("P01", "fact"),
            ("P02", "fact"),
            ("P03", "fact"),
            ("P04", "claim"),
        ]
        assert probes[0]["question"] == "At first, where is the fisherman?"
        assert probes[0]["answer"] == "the fisherman is on the pier"
        assert probes[3]["answer"] == "The harbour is generic; no real place is named."

    def test_a_probe_hangs_under_the_first_probe_of_its_beat(
        self, make_key: Callable[..., Key]
    ) -> None:
        probes = {p["id"]: p for p in make_key()["probes"]}

        assert probes["P01"]["parent"] is None
        assert probes["P02"]["parent"] is None
        assert (probes["P03"]["beat_id"], probes["P03"]["parent"]) == ("b2", "P02")
        assert probes["P04"]["parent"] is None

    def test_carried_by_comes_from_the_beat_and_is_null_without_one(
        self, make_key: Callable[..., Key]
    ) -> None:
        probes = {p["id"]: p for p in make_key()["probes"]}

        assert probes["P01"]["carried_by"] == "visual"
        assert (probes["P04"]["beat_id"], probes["P04"]["carried_by"]) == (None, None)

    def test_the_key_holds_the_package_id_its_hash_and_the_open_questions(
        self, write_package: WritePackage, run_viewer: Run, tmp_path: Path
    ) -> None:
        package = write_package()
        out = tmp_path / "key.json"

        status, text, _ = run_viewer("key", package, "--out", out)

        key = json.loads(out.read_text(encoding="utf-8"))
        assert status == 0
        assert text == f"key: 4 probes written to {out}\n"
        assert key["package_id"] == "harbour-morning"
        assert key["package_sha256"] == hashlib.sha256(package.read_bytes()).hexdigest()
        assert [q["id"] for q in key["open"]] == ["O1", "O2", "O3"]

    def test_the_brief_outcome_is_held_in_the_key_and_is_no_probe(
        self, make_key: Callable[..., Key]
    ) -> None:
        key = make_key()

        assert key["outcome"].startswith("The viewer should feel the calm of a day")
        assert "outcome" not in {p["kind"] for p in key["probes"]}

    def test_a_brief_without_an_outcome_gives_a_null(self, make_key: Callable[..., Key]) -> None:
        assert make_key({"brief.outcome": None})["outcome"] is None

    def test_a_call_to_action_with_its_link_becomes_a_probe(
        self, make_key: Callable[..., Key]
    ) -> None:
        action = {"text": "Book a table tonight", "link": "x.example"}
        key = make_key({"brief.call_to_action": action})

        cta = next(p for p in key["probes"] if p["kind"] == "cta")
        assert cta["answer"] == "Book a table tonight (x.example)"

    def test_several_claims_are_numbered_in_their_questions(
        self, make_key: Callable[..., Key]
    ) -> None:
        key = make_key({"brief.claims": ["It took six weeks.", "It cost little."]})

        claims = [p["question"] for p in key["probes"] if p["kind"] == "claim"]
        assert claims == [
            "What does the film claim to be true? Give claim 1 of 2, in order.",
            "What does the film claim to be true? Give claim 2 of 2, in order.",
        ]


class TestNoFacts:
    def test_each_beat_gets_a_probe_from_its_state_change(
        self, make_key: Callable[..., Key]
    ) -> None:
        key = make_key(base="kitchen")

        beats = [p for p in key["probes"] if p["kind"] == "fact"]
        assert [(p["beat_id"], p["question"]) for p in beats] == [
            ("b1", "What changes during the teardown?"),
            ("b2", "What changes during the result?"),
        ]
        assert beats[0]["answer"] == "the old kitchen is gone"
        assert beats[1]["carried_by"] == "narration"
        assert [p["kind"] for p in key["probes"][2:]] == ["claim"]


class TestLeakingPackage:
    def test_an_answer_that_repeats_its_question_frame_stops_the_key(
        self, run_viewer: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        package = write_package({"brief.call_to_action": {"text": "Stay to the end"}})
        out = tmp_path / "key.json"

        status, text, err = run_viewer("key", package, "--out", out)

        assert (status, text) == (2, "")
        assert err.startswith("dramakit: probe P04: the question 'What is the viewer told")
        assert "['end']" in err
        assert not out.exists()
