"""The canon gate on the export of an episode: scripted canon faults, the stamp of the canon round
and the judged findings it kept that no ruling clears."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from canon_docs import MakeEpisode, harbour_bible
from canon_docs import make_episode as make_episode  # the fixture
from document_edits import Json
from dramakit.export_model import ExportProblem
from dramakit.rules import RuleRegistry
from dramakit.series_gate import canon_gate
from dramakit.series_write import HISTORY_DIR, bible_text

SCRIPT = b"INT. HARBOUR - DAWN\n"
JUDGED = "CAN-012, CAN-013, CAN-014, CAN-015, CAN-016"
# On day 1 the fisherman is alive, so the harbour as an episode breaks no scripted canon rule.
DAY_1 = (1, 0)
VOICE_PATH = "harbour-morning.fountain:7"
VOICE_QUOTE = 'line 7 reads "Ropes first" and the line is Noor\'s'
VOICE: Json = {
    "rule": "CAN-012",
    "tier": "reviewed_invariant",
    "severity": "warning",
    "message": "The fisherman says Noor's catchphrase.",
    "quote": VOICE_QUOTE,
    "status": "unverified",
    "path": VOICE_PATH,
}

Gate = Callable[..., list[ExportProblem]]

RERUN = (
    f"run the canon pass ({JUDGED}) again inside the current review round and record it: "
    "dramakit review plan --skill drama-review, then view, rules, one judge, gate and record. "
    "That is the canon re-check of an applied fix, not a third round."
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stamp(bible: Mapping[str, object] | None = None, **changes: str) -> Json:
    """The stamp of a canon round that judged the harbour bible with `bible` edits and SCRIPT."""
    judged = sha256(bible_text(harbour_bible(bible)).encode())
    made: Json = {
        "bible_sha": judged,
        "script_sha256": sha256(SCRIPT),
        "at": "2026-11-05T10:00:00Z",
    }
    return made | changes


def ruling(**changes: object) -> Json:
    made: Json = {
        "id": "ruling-1",
        "log": 2,
        "rule": "CAN-012",
        "episode": 3,
        "path": VOICE_PATH,
        "quote": VOICE_QUOTE,
    }
    return made | changes


@pytest.fixture
def gate(make_episode: MakeEpisode, shipped_registry: RuleRegistry, tmp_path: Path) -> Gate:
    """The problems of the gate on the harbour as episode 3 with package `edits`, its bible the
    harbour bible with `bible` edits, written under `tmp_path`; the canon round judged SCRIPT and
    the bible with `judged` edits, kept in the bible's history when it differs."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        bible: Mapping[str, object] | None = None,
        judged: Mapping[str, object] | None = None,
        start: tuple[int, int] = DAY_1,
        script: bytes = SCRIPT,
    ) -> list[ExportProblem]:
        judged = bible if judged is None else judged
        folder = tmp_path / "series"
        (folder / HISTORY_DIR).mkdir(parents=True, exist_ok=True)
        (folder / "bible.json").write_text(bible_text(harbour_bible(bible)), encoding="utf-8")
        kept = folder / HISTORY_DIR / "1-bible.json"
        kept.write_text(bible_text(harbour_bible(judged)), encoding="utf-8")
        subject = make_episode(
            {"tail.canon": stamp(judged), **(edits or {})}, bible=bible, start=start
        )
        assert subject.canon is not None
        subject = replace(subject, canon=replace(subject.canon, path=folder / "bible.json"))
        return list(canon_gate(subject, script, shipped_registry))

    return run


def lines(problems: list[ExportProblem]) -> list[str]:
    return [problem.line for problem in problems]


def paths(problems: list[ExportProblem]) -> list[str]:
    return [problem.path for problem in problems]


def with_finding(entry: Json) -> dict[str, object]:
    return {"tail.findings": lambda found: [*found, entry]}


class TestAnEpisodeThatKeepsCanon:
    def test_it_passes_once_its_canon_round_judged_what_is_on_disk(self, gate: Gate) -> None:
        assert gate() == []

    def test_a_piece_that_is_no_episode_is_not_held(
        self, make_subject: Callable[..., object], shipped_registry: RuleRegistry
    ) -> None:
        subject = make_subject()

        assert canon_gate(subject, SCRIPT, shipped_registry) == ()  # type: ignore[arg-type]


class TestScriptedFaults:
    def test_a_scripted_fault_found_now_holds_it_with_its_rule_and_path(self, gate: Gate) -> None:
        assert lines(gate(start=(3, 0))) == [
            "characters[0]: CAN-001: 'The fisherman' is dead as of day 3 in the bible of "
            "last-ferry, and episode 3, which starts then, casts them and names them in 2 shots."
        ]

    def test_a_scripted_warning_does_not_hold_it(self, gate: Gate) -> None:
        # CAN-004 warns of a fact about a subject the bible lacks; the owner decides at the close.
        facts = [{"fact": fact, "at": "s02"} for fact in ("f3", "f1")]

        assert gate({"series_delta": {"facts_established": facts}}) == []

    def test_every_scripted_rule_runs_past_those_that_do_not_apply(self, gate: Gate) -> None:
        found = gate({"brief.platform": "tiktok"})

        assert paths(found) == ["brief.platform"]
        assert found[0].message.startswith("CAN-011: ")

    def test_a_retcon_that_mends_canon_clears_it_on_the_next_run(self, gate: Gate) -> None:
        # The round judged the bible before the retcon, so only its stamp is left to renew.
        alive = {"cast[3].status": [{"status": "active", "from_story_time": {"day": 1}}]}

        assert paths(gate(bible=alive, judged={}, start=(3, 0))) == ["tail.canon.bible_sha"]

    def test_a_scripted_finding_recorded_earlier_is_judged_by_the_run_now(self, gate: Gate) -> None:
        old = {"rule": "CAN-001", "message": "An old finding.", "status": "verified"}

        assert gate(with_finding(old)) == []


class TestTheStamp:
    def test_an_episode_no_canon_round_judged_is_held(self, gate: Gate) -> None:
        assert lines(gate({"tail.canon": None})) == [
            f"tail.canon: no canon round has judged this episode; {RERUN}"
        ]

    def test_a_bible_changed_since_the_round_holds_it(self, gate: Gate) -> None:
        problems = lines(gate({"tail.canon": stamp(bible_sha="b" * 64)}))

        assert len(problems) == 1
        assert problems[0].startswith(
            "tail.canon.bible_sha: the canon round judged the bible at bbbbbbbbbbbb, and "
        )

    def test_a_script_changed_since_the_round_holds_it(self, gate: Gate) -> None:
        problems = lines(gate(script=SCRIPT + b"\nINT. QUAY - DAY\n"))

        assert len(problems) == 1
        assert problems[0].startswith(
            f"tail.canon.script_sha256: the canon round judged the script at {sha256(SCRIPT)[:12]}"
        )

    def test_both_changed_are_both_named(self, gate: Gate) -> None:
        problems = gate({"tail.canon": stamp(bible_sha="b" * 64, script_sha256="c" * 64)})

        assert paths(problems) == [
            "tail.canon.bible_sha",
            "tail.canon.script_sha256",
        ]


class TestJudgedFindings:
    def test_a_judged_finding_the_round_kept_holds_it_at_its_path(self, gate: Gate) -> None:
        assert lines(gate(with_finding(VOICE))) == [
            f"{VOICE_PATH}: CAN-012: The fisherman says Noor's catchphrase. The canon round kept "
            "it, and only a ruling of the owner on it (dramakit series ruling record) or a fix and "
            "a new round clears it."
        ]

    def test_a_resolved_finding_does_not_hold_it(self, gate: Gate) -> None:
        resolved = {**VOICE, "resolution": {"note": "Line 7 rewritten.", "on": "2026-11-10"}}

        assert gate(with_finding(resolved)) == []

    def test_a_ruling_of_the_owner_on_it_clears_it(self, gate: Gate) -> None:
        assert gate(with_finding(VOICE), bible={"rulings": [ruling()]}) == []

    def test_a_ruling_written_after_the_round_needs_no_new_round(self, gate: Gate) -> None:
        ruled = {"rulings": [ruling()]}

        assert gate(with_finding(VOICE), bible=ruled, judged={}) == []

    def test_canon_changed_beside_the_ruling_needs_a_new_round(self, gate: Gate) -> None:
        ruled = {"rulings": [ruling()], "premise": "A harbour wakes, and one boat never returns."}

        assert paths(gate(with_finding(VOICE), bible=ruled, judged={})) == ["tail.canon.bible_sha"]

    def test_a_round_on_a_bible_the_history_does_not_keep_needs_a_new_round(
        self, gate: Gate
    ) -> None:
        stale = stamp({"premise": "A harbour that no history keeps."})

        assert paths(gate({"tail.canon": stale})) == ["tail.canon.bible_sha"]

    @pytest.mark.parametrize(
        "other",
        [
            {"rule": "CAN-013"},
            {"episode": 2},
            {"path": "harbour-morning.fountain:8"},
            {"quote": 'line 7 reads "Ropes"'},
        ],
        ids=["rule", "episode", "path", "quote"],
    )
    def test_a_ruling_on_anything_else_does_not(self, gate: Gate, other: dict[str, object]) -> None:
        problems = gate(with_finding(VOICE), bible={"rulings": [ruling(**other)]})

        assert paths(problems) == [VOICE_PATH]

    @pytest.mark.parametrize(
        "decision",
        [
            {"waiver": {"reason": "It reads fine.", "on": "2026-11-05", "by": "agent"}},
            {"waiver": {"reason": "It reads fine.", "on": "2026-11-05", "by": "user"}},
            {"status": "contradicted"},
        ],
        ids=["agent waiver", "user waiver", "dismissal"],
    )
    def test_a_waiver_or_dismissal_does_not_clear_it(
        self, gate: Gate, decision: dict[str, object]
    ) -> None:
        assert paths(gate(with_finding(VOICE | decision))) == [VOICE_PATH]

    def test_a_finding_with_no_path_is_named_by_its_place_in_the_tail(self, gate: Gate) -> None:
        unplaced = {key: value for key, value in VOICE.items() if key != "path"}

        assert lines(gate(with_finding(unplaced)))[0].startswith("tail.findings[2]: CAN-012: ")

    def test_a_judged_finding_of_another_area_does_not_hold_it(self, gate: Gate) -> None:
        assert gate(with_finding(VOICE | {"rule": "SCR-009"})) == []
