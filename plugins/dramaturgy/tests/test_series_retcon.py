"""`dramakit series retcon`: the departure of a character in the fiction example taken back from
day 3, which lifts the canon finding of the open episode that casts him."""

from __future__ import annotations

import io
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.package import StoryTime
from dramakit.series_canon import CanonIndex
from dramakit.series_terms import CastStatus
from fixtures_package import MakeDocument
from series_docs import WriteSeries, example_bible, typed
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 15, 0, tzinfo=UTC)
WORDS = "Bo never left; the crew saw him on the next crossing."
DRAFT: Json = {
    "id": "bo-stays",
    "reason": "Bo missed the far shore and is still aboard.",
    "from_story_time": {"day": 3},
    "facts": [
        {
            "id": "bo-still-aboard",
            "subject": "Bo",
            "subject_id": "bo",
            "kind": "free",
            "value": "Bo is still aboard the ferry.",
        }
    ],
    "supersedes": [{"fact": "bo-leaves", "by": "bo-still-aboard"}],
}


def with_open_e03() -> Json:
    """The fiction example with its third episode opened on day 3, Bo gone since day 2."""
    bible = example_bible("fiction")
    bible["episodes"][2] = {
        "number": 3,
        "title": "The Letter",
        "status": "open",
        "story_time": {"start": {"day": 3}, "end": {"day": 3}},
        "folder": "../episodes/e03-the-letter",
    }
    return bible


def e03_edits(bible_path: Path, package_path: Path) -> Json:
    """The harbour example made into e03 of the series, casting Bo."""
    link = {
        "series_id": "last-ferry",
        "episode": 3,
        "bible": Path(os.path.relpath(bible_path, package_path.parent)).as_posix(),
        "story_time": {"start": {"day": 3}, "end": {"day": 3}},
        "bible_sha": "0" * 64,
    }
    return {
        "brief.series": link,
        "characters": lambda old: [*old, {**old[0], "id": "bo", "name": "Bo"}],
    }


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(with_open_e03())


@pytest.fixture
def package_path(bible_path: Path, make_document: MakeDocument, examples_dir: Path) -> Path:
    path = bible_path.parents[1] / "episodes" / "e03-the-letter" / "drama" / "package.json"
    path.parent.mkdir(parents=True)
    document = make_document(e03_edits(bible_path, path))
    script = document["script"]["file"]
    (path.parent / script).write_text((examples_dir / script).read_text(encoding="utf-8"))
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


@pytest.fixture
def draft(tmp_path: Path) -> Path:
    path = tmp_path / "draft-retcon.json"
    path.write_text(json.dumps(DRAFT), encoding="utf-8")
    return path


def series(bible_path: Path) -> list[str]:
    return ["--series", str(bible_path.parents[1])]


def propose(bible_path: Path, draft: Path) -> tuple[int, str, str]:
    return run("retcon", "propose", "--from", str(draft), *series(bible_path))


def record(bible_path: Path, words: str = WORDS) -> tuple[int, str, str]:
    return run("retcon", "record", "--words", words, *series(bible_path))


class TestPropose:
    def test_it_lists_what_it_adds_supersedes_and_reaches_and_changes_no_canon(
        self, bible_path: Path, package_path: Path, draft: Path
    ) -> None:
        before = bible_path.read_bytes()

        status, out, _ = propose(bible_path, draft)

        assert status == EXIT_OK
        assert out.splitlines()[1:] == [
            "  adds fact bo-still-aboard: Bo is still aboard the ferry.",
            "  supersedes fact bo-leaves by bo-still-aboard",
            "  reaches e03: names bo",
        ]
        assert bible_path.read_bytes() == before
        proposal = read(bible_path.parent / "retcon.json")
        assert (proposal["episodes"], proposal["recorded"]) == ([3], False)

    def test_an_episode_that_ends_before_the_retcon_is_not_reached(
        self, bible_path: Path, package_path: Path, draft: Path
    ) -> None:
        late = {**DRAFT, "from_story_time": {"day": 9}}
        draft.write_text(json.dumps(late), encoding="utf-8")

        _, out, _ = propose(bible_path, draft)

        assert out.splitlines()[-1] == "  reaches no episode"

    @pytest.mark.parametrize(
        ("change", "refusal"),
        [
            (
                {"supersedes": [{"fact": "no-such", "by": "bo-still-aboard"}]},
                "has no fact 'no-such'",
            ),
            (
                {"supersedes": [{"fact": "bo-leaves", "by": "other"}]},
                "'other', which the retcon does not add",
            ),
            (
                {"facts": [{**DRAFT["facts"][0], "id": "bo-saw-name"}]},
                "holds the fact bo-saw-name already",
            ),
            ({"reason": " "}, "needs a reason"),
            ({"colour": "red"}, "the draft retcon holds colour"),
        ],
        ids=["unknown fact", "foreign replacement", "id clash", "no reason", "unknown key"],
    )
    def test_a_draft_that_does_not_hold_together_is_refused_and_writes_nothing(
        self, bible_path: Path, draft: Path, change: Json, refusal: str
    ) -> None:
        draft.write_text(json.dumps({**DRAFT, **change}), encoding="utf-8")

        status, _, err = propose(bible_path, draft)

        assert status == EXIT_USAGE
        assert refusal in err
        assert not (bible_path.parent / "retcon.json").exists()


class TestRecord:
    def test_a_retcon_of_the_departure_lifts_can_001_on_the_episode_that_casts_him(
        self, bible_path: Path, package_path: Path, draft: Path
    ) -> None:
        propose(bible_path, draft)

        status, out, _ = record(bible_path)

        assert status == EXIT_OK
        lines = out.splitlines()
        assert lines[0] == "recorded the retcon bo-stays"
        assert any(
            line.startswith("e03: CAN-001 now passes (it failed at characters[") for line in lines
        )
        assert not any(
            "CAN-001 still fails" in line or "CAN-001 now fails" in line for line in lines
        )
        recorded = read(bible_path)
        assert recorded["retcons"] == [
            {
                "id": "bo-stays",
                "log": 4,
                "reason": DRAFT["reason"],
                "from_story_time": {"day": 3},
                "episodes": [3],
            }
        ]
        assert recorded["log"][-1]["words"] == WORDS
        added = next(fact for fact in recorded["facts"] if fact["id"] == "bo-still-aboard")
        assert (added["source"], added["retcon"]) == ("retcon", "bo-stays")
        index = CanonIndex(typed(recorded))
        assert index.status_of("bo", StoryTime(day=3)) is CastStatus.ACTIVE
        assert index.status_of("bo", StoryTime(day=2, order=3)) is CastStatus.EXITED
        assert read(bible_path.parent / "retcon.json")["recorded"] is True

    def test_a_record_without_words_writes_nothing(
        self, bible_path: Path, package_path: Path, draft: Path
    ) -> None:
        propose(bible_path, draft)
        before = bible_path.read_bytes()

        status, _, err = record(bible_path, words=" ")

        assert status == EXIT_USAGE
        assert "the owner's words are empty" in err
        assert bible_path.read_bytes() == before

    def test_a_record_without_a_proposal_is_refused(self, bible_path: Path) -> None:
        status, _, err = record(bible_path)

        assert status == EXIT_USAGE
        assert "no retcon is proposed" in err

    def test_a_retcon_is_recorded_once(
        self, bible_path: Path, package_path: Path, draft: Path
    ) -> None:
        propose(bible_path, draft)
        record(bible_path)

        status, _, err = record(bible_path)

        assert status == EXIT_USAGE
        assert "the retcon bo-stays is recorded already" in err
