"""The canon sheet of an episode: numbered questions, each with the canon of the series as of the
episode's start, quoted from the bible under its ids."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from canon_docs import canon_of
from document_edits import Json, edited
from dramakit.package import SeriesLink, StorySpan, StoryTime
from dramakit.series_sheet import CANON_SHEET_FILE, canon_sheet
from dramakit.series_subject import CanonFacts
from fixtures_package import WritePackage
from review_cli_docs import Run
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture
from series_docs import BIBLE_FILE, MakeBible, WriteSeries, example_bible
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture

# The fiction example's third episode: Bo left the ferry on day 2, so on day 3 he is gone.
DAY_3 = StorySpan(start=StoryTime(day=3), end=StoryTime(day=3, order=2))
EXIT_FACT = "fact bo-leaves (exited, day 2, order 3): Bo leaves the ferry at the far shore and"
SERIES_FOLDER = "the-series"

Sheet = Callable[..., list[str]]
WriteEpisode = Callable[[], Path]


def fiction_canon(edits: Mapping[str, object] | None = None, span: StorySpan = DAY_3) -> CanonFacts:
    link = SeriesLink(
        series_id="last-ferry",
        episode=3,
        bible="../series/bible.json",
        story_time=span,
        bible_sha="0" * 64,
    )
    return canon_of(edited(example_bible("fiction"), edits or {}), link)


@pytest.fixture
def sheet() -> Sheet:
    """The lines of the sheet of the fiction example's third episode, with bible `edits`, for a
    package view that casts `cast` and holds `delta` as its series_delta when given."""

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        cast: tuple[str, ...] = ("noor",),
        delta: Json | None = None,
        span: StorySpan = DAY_3,
    ) -> list[str]:
        view: dict[str, object] = {"characters": [{"id": each} for each in cast]}
        if delta is not None:
            view["series_delta"] = delta
        return canon_sheet(fiction_canon(edits, span), view).text.splitlines()

    return make


def question(lines: list[str], number: int) -> list[str]:
    """The canon lines under question `number`, without their indent."""
    start = next(at for at, line in enumerate(lines) if line.startswith(f"{number}. "))
    found = []
    for line in lines[start + 1 :]:
        if not line.startswith("   "):
            break
        found.append(line.strip())
    return found


class TestTheSheet:
    def test_five_numbered_questions_each_of_one_rule(self, sheet: Sheet) -> None:
        asked = [line.split(" ", 2)[:2] for line in sheet() if line[:1].isdigit()]

        assert asked == [
            ["1.", "CAN-012"],
            ["2.", "CAN-013"],
            ["3.", "CAN-014"],
            ["4.", "CAN-015"],
            ["5.", "CAN-016"],
        ]

    def test_the_head_names_the_episode_and_the_moment_of_canon(self, sheet: Sheet) -> None:
        assert sheet()[:2] == [
            "Canon sheet of episode 3 of last-ferry (Last Ferry).",
            "Canon as of day 3, where the episode starts; it ends at day 3, order 2.",
        ]

    def test_the_exit_fact_is_quoted_under_the_motive_question(self, sheet: Sheet) -> None:
        motive = question(sheet(), 2)

        assert any(line.startswith(EXIT_FACT) for line in motive)
        assert (
            "cast bo (Bo): status exited, state base since day 1; As designed for the series."
            in motive
        )

    def test_a_fact_that_does_not_hold_yet_is_left_out(self, sheet: Sheet) -> None:
        earlier = StorySpan(start=StoryTime(day=2, order=1), end=StoryTime(day=2, order=1))

        assert not any(line.startswith(EXIT_FACT) for line in sheet(span=earlier))

    def test_a_state_quotes_what_it_changes_and_why(self, sheet: Sheet) -> None:
        assert (
            "cast noor (Noor): status active, state oilskin since day 2, order 2; outfit: Bo's "
            "yellow oilskin over her torn navy coat; The storm tore her coat, and Bo gave her his "
            "oilskin before he left."
        ) in question(sheet(), 2)

    def test_every_voice_is_quoted_and_the_cast_of_the_episode_marked(self, sheet: Sheet) -> None:
        voices = question(sheet(cast=("noor",)), 1)

        assert voices[0] == (
            "cast noor (Noor, in this episode): voice: Low and dry; her catchphrase is "
            "'Ropes first, questions later.'"
        )
        assert any(line.startswith("cast bo (Bo): voice: ") for line in voices)
        assert "episode 2 (Storm): day 2, order 1 to day 2, order 3" in voices

    def test_the_world_rules_are_quoted_by_id(self, sheet: Sheet) -> None:
        assert question(sheet(), 3) == [
            "rule one-crossing: The ferry makes one crossing a night and never turns back "
            "mid-strait.",
            "rule no-phones: Phones have no signal on the water; news reaches the ferry only by "
            "hand.",
        ]

    def test_a_recorded_exception_is_quoted_with_its_rule(self, sheet: Sheet) -> None:
        edits = {
            "rules[1].exception": "No real image exists for a printed prop: it is drawn from words."
        }

        assert question(sheet(edits), 3)[1] == (
            "rule no-phones: Phones have no signal on the water; news reaches the ferry only by "
            "hand. Exception recorded for the series: No real image exists for a printed prop: "
            "it is drawn from words."
        )

    def test_a_series_without_world_rules_says_so(self, sheet: Sheet) -> None:
        assert question(sheet({"rules": []}), 3) == ["no world rule"]

    def test_the_tone_question_quotes_the_premise_format_and_style(self, sheet: Sheet) -> None:
        tone = question(sheet(), 4)

        assert tone[0].startswith("premise: The last ferry of the night")
        assert "format: narrative, micro-drama@1, 30-45 s, tiktok 9:16" in tone

    def test_the_delta_question_quotes_the_delta_loops_and_secrets(self, sheet: Sheet) -> None:
        delta = {"exits": [{"character": "vera", "status": "exited", "at": "b3"}]}

        found = question(sheet(delta=delta), 5)

        assert found[:3] == [
            "series_delta.exits[0].character: vera",
            "series_delta.exits[0].status: exited",
            "series_delta.exits[0].at: b3",
        ]
        assert (
            "open loop what-the-letter-says (major): What does the letter addressed to Noor say?"
        ) in found
        assert (
            "secret line-closes (known by vera): The letter orders the ferry line closed at the "
            "end of the month."
        ) in found

    def test_a_package_without_a_delta_is_told_so(self, sheet: Sheet) -> None:
        assert question(sheet(), 5)[0] == "series_delta: not written"


class TestEpisodeLocalStates:
    """A look or a tracked state that an episode wears for itself is no series state."""

    @staticmethod
    def asked(lines: list[str]) -> str:
        return next(line for line in lines if line.startswith("5. CAN-016"))

    def test_a_serial_series_asks_for_states_that_outlast_the_episode(self, sheet: Sheet) -> None:
        lines = sheet({"format.continuity": "serial"})

        assert (
            question(lines, 5)[-1]
            == "series continuity: serial; a state may carry to the next episode"
        )
        assert "ends before its last shot" in self.asked(lines)
        assert "no state of this episode carries" not in self.asked(lines)

    def test_a_standalone_series_asks_for_no_state_at_all(self, sheet: Sheet) -> None:
        lines = sheet({"format.continuity": "standalone"})

        assert question(lines, 5)[-1] == (
            "series continuity: standalone; no state carries to the next episode"
        )
        assert "no state of this episode carries to the next" in self.asked(lines)

    def test_a_bible_that_says_nothing_is_serial(self, sheet: Sheet) -> None:
        without = {"format": lambda old: {k: v for k, v in old.items() if k != "continuity"}}
        lines = sheet(without)

        assert question(lines, 5)[-1].startswith("series continuity: serial")

    def test_both_questions_still_ask_for_facts_exits_loops_and_secrets(self, sheet: Sheet) -> None:
        for continuity in ("serial", "standalone"):
            asked = self.asked(sheet({"format.continuity": continuity}))

            assert "a new fact, an exit," in asked
            assert "a loop opened or closed, a secret revealed" in asked


@pytest.fixture
def write_episode(
    make_bible: MakeBible, write_series: WriteSeries, write_package: WritePackage
) -> WriteEpisode:
    """The harbour example written as the fiction series' third episode, its bible beside it."""

    def write() -> Path:
        bible = write_series(make_bible(), folder=SERIES_FOLDER)
        link = {
            "series_id": "last-ferry",
            "episode": 3,
            "bible": f"{SERIES_FOLDER}/{BIBLE_FILE.as_posix()}",
            "story_time": {"start": {"day": 3}, "end": {"day": 3, "order": 2}},
            "bible_sha": hashlib.sha256(bible.read_bytes()).hexdigest(),
        }
        return write_package({"brief.series": link})

    return write


class TestTheReviewView:
    def test_an_episode_gets_its_canon_sheet(
        self, run_review: Run, write_episode: WriteEpisode, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"

        status, out, err = run_review("view", write_episode(), folder)

        lines = (folder / CANON_SHEET_FILE).read_text(encoding="utf-8").splitlines()
        assert (status, err) == (0, "")
        assert any(line.strip().startswith(EXIT_FACT) for line in lines)
        assert out.endswith(
            f"canon: 5 questions on the series canon in {folder / CANON_SHEET_FILE}\n"
        )

    def test_a_piece_that_is_no_episode_gets_none(
        self, run_review: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"

        _, out, _ = run_review("view", write_package(), folder)

        assert not (folder / CANON_SHEET_FILE).exists()
        assert "canon:" not in out
