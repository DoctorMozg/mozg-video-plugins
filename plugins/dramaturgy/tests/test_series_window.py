"""`dramakit series window`: three to five slots on the owner's words, every id named, the loops
past their window listed."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)
WORDS = "Plan three to five: Noor reads it, then Vera, then the crossing."
LETTER = "what-the-letter-says"

Plan = Callable[..., tuple[int, str, str]]


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def slot(episode: int, **more: object) -> Json:
    return {
        "episode": episode,
        "purpose": f"Episode {episode}.",
        "focus": "noor",
        "tension": 3,
    } | more


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def plan(bible_path: Path, tmp_path: Path) -> Plan:
    """Runs window with a draft written from the given object and gives what the run printed."""

    def window(draft: object, words: str = WORDS) -> tuple[int, str, str]:
        path = tmp_path / "window.json"
        path.write_text(json.dumps(draft), encoding="utf-8")
        series = str(bible_path.parents[1])
        return run("window", "--from", str(path), "--words", words, "--series", series)

    return window


class TestWindow:
    def test_the_slots_replace_the_window_and_the_words_are_logged(
        self, bible_path: Path, plan: Plan, tmp_path: Path
    ) -> None:
        slots = [slot(3, loops=[LETTER], tension=4), slot(4, focus="vera"), slot(5), slot(6)]

        status, out, _ = plan({"window": slots})

        assert status == EXIT_OK
        bible = read(bible_path)
        assert bible["window"] == slots
        assert bible["log"][-1] == {
            "at": "2026-11-06T09:00:00Z",
            "command": f"dramakit series window --from {tmp_path / 'window.json'}",
            "words": WORDS,
        }
        assert out.splitlines() == [
            "window of last-ferry: e03 to e06, 4 slots",
            f"  e03, focus noor, tension 4: Episode 3.; loops {LETTER}",
            "  e04, focus vera, tension 3: Episode 4.",
            "  e05, focus noor, tension 3: Episode 5.",
            "  e06, focus noor, tension 3: Episode 6.",
            "past their window going into e03: none",
        ]

    @pytest.mark.parametrize("count", [2, 6])
    def test_fewer_than_three_or_more_than_five_slots_are_refused(
        self, bible_path: Path, plan: Plan, count: int
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = plan({"window": [slot(3 + each) for each in range(count)]})

        assert status == EXIT_USAGE
        assert f"a window plans 3 to 5 episodes; the draft has {count}" in err
        assert bible_path.read_bytes() == before

    @pytest.mark.parametrize(
        ("field", "value", "refusal"),
        [
            ("loops", ["who-sent-it"], "window[1].loops[0] names no loop: 'who-sent-it'"),
            ("secrets", ["gone"], "window[1].secrets[0] names no secret: 'gone'"),
            ("payoffs", ["nothing"], "window[1].payoffs[0] names no payoff: 'nothing'"),
            ("focus", "bram", "window[1].focus names no character: 'bram'"),
        ],
    )
    def test_a_slot_naming_what_the_bible_lacks_is_refused(
        self, bible_path: Path, plan: Plan, field: str, value: object, refusal: str
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = plan({"window": [slot(3), slot(4, **{field: value}), slot(5)]})

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before

    def test_a_slot_for_a_closed_episode_is_refused(self, bible_path: Path, plan: Plan) -> None:
        status, _, err = plan({"window": [slot(2), slot(3), slot(4)]})

        assert status == EXIT_USAGE
        assert "window[0] plans episode 2, which is closed already" in err

    def test_a_draft_that_is_not_a_window_is_refused(self, plan: Plan) -> None:
        for draft, refusal in (
            ([slot(3), slot(4), slot(5)], "the draft window is not a JSON object"),
            ({"slots": []}, "the draft window has slots; it holds window and loops only"),
            ({"loops": []}, "the draft window has no window list of slots"),
        ):
            status, _, err = plan(draft)

            assert status == EXIT_USAGE
            assert refusal in err

    def test_empty_words_write_nothing(self, bible_path: Path, plan: Plan) -> None:
        before = bible_path.read_bytes()

        status, _, err = plan({"window": [slot(3), slot(4), slot(5)]}, words=" ")

        assert status == EXIT_USAGE
        assert "the owner's words are empty" in err
        assert bible_path.read_bytes() == before


class TestOverdueLoops:
    @pytest.fixture
    def bible_path(self, write_series: WriteSeries) -> Path:
        document = example_bible("fiction")
        document["loops"][0]["window"] = {"first": 2, "last": 2}
        return write_series(document)

    def test_a_loop_past_its_window_is_listed_with_whether_a_slot_moves_it(
        self, plan: Plan
    ) -> None:
        _, in_no_slot, _ = plan({"window": [slot(3), slot(4), slot(5)]})
        _, in_the_window, _ = plan({"window": [slot(3, loops=[LETTER]), slot(4), slot(5)]})

        assert in_no_slot.endswith(
            f"past their window going into e03: {LETTER} (window e02 to e02, in no slot)\n"
        )
        assert in_the_window.endswith(f"{LETTER} (window e02 to e02, in the window)\n")

    def test_a_moved_window_takes_the_loop_off_the_list(self, bible_path: Path, plan: Plan) -> None:
        moves = [{"id": LETTER, "window": {"first": 3, "last": 5}}]

        status, out, _ = plan({"window": [slot(3), slot(4), slot(5)], "loops": moves})

        assert status == EXIT_OK
        assert read(bible_path)["loops"][0]["window"] == {"first": 3, "last": 5}
        assert f"moved: {LETTER} (window e03 to e05)" in out
        assert out.endswith("past their window going into e03: none\n")

    @pytest.mark.parametrize(
        ("moves", "refusal"),
        [
            (
                [{"id": "who-sent-it", "window": {"first": 3, "last": 4}}],
                "loops[0].id names no loop of the bible: 'who-sent-it'",
            ),
            (
                [{"id": LETTER, "window": {"first": 3, "last": 4}}] * 2,
                f"the draft window moves the loop {LETTER} twice",
            ),
            (
                [{"id": LETTER, "window": {"first": 5, "last": 3}}],
                "loops[0].window ends before it starts",
            ),
            ([{"id": LETTER}], "the loops of the draft window are a list of {id, window"),
        ],
        ids=["unknown", "twice", "backwards", "no-window"],
    )
    def test_a_move_that_cannot_hold_is_refused(
        self, bible_path: Path, plan: Plan, moves: list[Json], refusal: str
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = plan({"window": [slot(3), slot(4), slot(5)], "loops": moves})

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before

    def test_a_closed_loop_does_not_move(self, write_series: WriteSeries, tmp_path: Path) -> None:
        document = example_bible("fiction")
        document["loops"][0]["closed_in"] = 2
        series = str(write_series(document, folder="closed").parents[1])
        draft = tmp_path / "moves.json"
        moves = [{"id": LETTER, "window": {"first": 3, "last": 5}}]
        draft.write_text(
            json.dumps({"window": [slot(3), slot(4), slot(5)], "loops": moves}), encoding="utf-8"
        )

        status, _, err = run("window", "--from", str(draft), "--words", WORDS, "--series", series)

        assert status == EXIT_USAGE
        assert f"the loop {LETTER} closed in e02; only an open loop moves" in err
