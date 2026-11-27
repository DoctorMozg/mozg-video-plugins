"""`dramakit series open`: the episode's film folder and the package of its brief."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.package import StorySpan, StoryTime
from dramakit.series_handbook import HANDBOOK_FILE
from dramakit.series_open import FOLDERS, Opening
from series_docs import MakeBible, WriteSeries, example_bible
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 8, 0, tzinfo=UTC)
WORDS = "Open the letter episode."


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only=argv[0]).run(list(argv), out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


def open_three(bible_path: Path, *more: str) -> tuple[int, str, str]:
    series = str(bible_path.parents[1])
    return run("series", "open", "3", "--day", "3", "--words", WORDS, "--series", series, *more)


def answers_of(edits: dict[str, object]) -> dict[str, object]:
    """The stored answers by the name a brief gives them."""
    return {path.removeprefix("format."): value for path, value in edits.items()}


def folder_of(bible_path: Path, name: str = "e03-the-letter") -> Path:
    return bible_path.parents[1] / "episodes" / name


class TestOpen:
    def test_the_brief_copies_the_bibles_style_and_format_word_for_word(
        self, bible_path: Path
    ) -> None:
        open_three(bible_path)

        bible = read(bible_path)
        brief = read(folder_of(bible_path) / "drama" / "package.json")["brief"]
        assert brief["style_line"] == bible["style"]["style_line"]
        copied = {key: brief[key] for key in brief if key not in ("film_folder", "series")}
        assert copied == {
            "family": "narrative",
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "platform": "tiktok",
            "language": "en",
            "style_line": bible["style"]["style_line"],
            "palette": "colour",
            "style_family": "animation_3d",
            "structure_template": "micro-drama@1",
        }
        assert brief["film_folder"] == ".."

    def test_the_answers_the_bible_stores_go_into_the_brief_unasked(
        self, write_series: WriteSeries, make_bible: MakeBible
    ) -> None:
        answers = {
            "format.wordless": True,
            "format.text_mode": "visual_first",
            "format.youngest_viewer_age": 12,
            "format.inserts": "none",
        }
        path = write_series(make_bible(answers))

        status, _, _ = open_three(path)

        brief = read(folder_of(path) / "drama" / "package.json")["brief"]
        assert status == EXIT_OK
        assert {key: brief[key] for key in answers_of(answers)} == answers_of(answers)

    def test_the_brief_links_the_series_as_the_bible_now_stands(self, bible_path: Path) -> None:
        open_three(bible_path, "--to", "4.2")

        package = folder_of(bible_path) / "drama" / "package.json"
        document = read(package)
        link = document["brief"]["series"]
        assert document["contract_version"] == "0.27.0"
        assert document["package_id"] == "last-ferry-e03"
        assert link == {
            "series_id": "last-ferry",
            "episode": 3,
            "bible": "../../../series/bible.json",
            "story_time": {"start": {"day": 3}, "end": {"day": 4, "order": 2}},
            "bible_sha": hashlib.sha256(bible_path.read_bytes()).hexdigest(),
        }
        assert (package.parent / link["bible"]).resolve() == bible_path.resolve()

    def test_the_film_folder_has_the_five_folders(self, bible_path: Path) -> None:
        status, out, _ = open_three(bible_path)

        folder = folder_of(bible_path)
        assert status == EXIT_OK
        assert sorted(path.name for path in folder.iterdir()) == sorted(FOLDERS)
        assert [path.name for path in (folder / "drama").iterdir()] == ["package.json"]
        assert out.splitlines()[0].startswith("opened e03, day 3: ")

    def test_the_bible_records_the_episode_open_with_the_words(self, bible_path: Path) -> None:
        before = bible_path.read_bytes()

        open_three(bible_path)

        bible = read(bible_path)
        assert bible["episodes"][2] == {
            "number": 3,
            "title": "The Letter",
            "status": "open",
            "story_time": {"start": {"day": 3}, "end": {"day": 3}},
            "folder": "../episodes/e03-the-letter",
        }
        assert bible["log"][-1] == {
            "at": "2026-11-06T08:00:00Z",
            "command": "dramakit series open 3 --day 3",
            "words": WORDS,
        }
        assert (bible_path.parent / "history" / "3-bible.json").read_bytes() == before
        handbook = (bible_path.parent / HANDBOOK_FILE).read_text(encoding="utf-8")
        assert '<span class="status-open">open</span></h3><p>day 3' in handbook

    def test_an_episode_the_window_did_not_plan_is_added_in_order(self, bible_path: Path) -> None:
        series = str(bible_path.parents[1])

        status, _, _ = run(
            "series", "open", "5", "--day", "6", "--words", WORDS, "--series", series
        )

        assert status == EXIT_OK
        assert [each["number"] for each in read(bible_path)["episodes"]] == [1, 2, 3, 5]
        assert read(bible_path)["episodes"][3]["folder"] == "../episodes/e05"
        assert (folder_of(bible_path, "e05") / "drama" / "package.json").is_file()

    def test_a_flashback_episode_goes_before_the_first_day(self, bible_path: Path) -> None:
        open_three(bible_path)
        series = str(bible_path.parents[1])

        status, _, _ = run(
            "series", "open", "4", "--day", "-300", "--words", WORDS, "--series", series
        )

        assert status == EXIT_OK
        assert read(bible_path)["episodes"][3]["story_time"]["start"] == {"day": -300}


LISTED = {"episodes": lambda old: [*old, {"number": 4, "title": "Low Tide", "status": "planned"}]}


class TestTheNextEpisode:
    def test_the_title_of_the_following_episode_is_printed_for_the_brief(
        self, write_series: WriteSeries
    ) -> None:
        bible_path = write_series(edited(example_bible("fiction"), LISTED))

        _, out, _ = open_three(bible_path)

        assert out.splitlines()[-1] == "next: e04 'Low Tide'"

    def test_a_series_with_a_next_card_says_the_call_to_action_names_it(
        self, write_series: WriteSeries
    ) -> None:
        document = edited(example_bible("fiction"), {**LISTED, "format.next_card": True})
        bible_path = write_series(document)

        _, out, _ = open_three(bible_path)

        assert out.splitlines()[-1] == (
            "next: e04 'Low Tide'; format.next_card asks the call to action to name it"
        )

    def test_the_last_episode_of_the_bible_prints_no_next_line(self, bible_path: Path) -> None:
        _, out, _ = open_three(bible_path)

        assert not any(line.startswith("next:") for line in out.splitlines())


class TestRefusals:
    def test_a_second_open_of_the_episode_is_refused(self, bible_path: Path) -> None:
        open_three(bible_path)
        before = bible_path.read_bytes()

        status, _, err = open_three(bible_path)

        assert status == EXIT_USAGE
        assert "episode 3 of last-ferry is open already; an episode is opened once" in err
        assert bible_path.read_bytes() == before

    def test_a_closed_episode_is_refused(self, bible_path: Path) -> None:
        series = str(bible_path.parents[1])

        status, _, err = run(
            "series", "open", "2", "--day", "9", "--words", WORDS, "--series", series
        )

        assert status == EXIT_USAGE
        assert "episode 2 of last-ferry is closed already" in err

    def test_a_folder_already_there_is_refused_before_any_write(self, bible_path: Path) -> None:
        folder_of(bible_path).mkdir(parents=True)
        before = bible_path.read_bytes()

        status, _, err = open_three(bible_path)

        assert status == EXIT_USAGE
        assert "the folder of episode 3 already exists" in err
        assert bible_path.read_bytes() == before
        assert not (bible_path.parent / "history").exists()

    @pytest.mark.parametrize(
        ("argv", "refusal"),
        [
            (("3", "--day", "4", "--to", "3"), "episode 3 cannot end on day 3 before it starts"),
            (("0", "--day", "4"), "an episode number is a whole number from 1, got 0"),
            (("3", "--day", "4", "--words", " "), "the owner's words are empty"),
        ],
        ids=["backwards", "number", "words"],
    )
    def test_an_opening_that_cannot_be_is_refused_before_any_write(
        self, bible_path: Path, argv: tuple[str, ...], refusal: str
    ) -> None:
        before = bible_path.read_bytes()
        words = () if "--words" in argv else ("--words", WORDS)

        status, _, err = run(
            "series", "open", *argv, *words, "--series", str(bible_path.parents[1])
        )

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before
        assert not (bible_path.parents[1] / "episodes").exists()

    def test_a_backwards_span_is_no_opening(self) -> None:
        with pytest.raises(
            ValueError, match=r"cannot end on day 2 · 1 before it starts on day 2 · 3$"
        ):
            Opening(
                number=1,
                span=StorySpan(start=StoryTime(day=2, order=3), end=StoryTime(day=2, order=1)),
            )


class TestBriefStage:
    def test_once_drama_brief_answers_the_rest_the_brief_is_read(self, bible_path: Path) -> None:
        open_three(bible_path)
        package = folder_of(bible_path) / "drama" / "package.json"
        document = read(package)
        document["brief"] |= {"mode": "generated", "runtime_s": 40, "text_mode": "speech_first"}
        package.write_text(json.dumps(document), encoding="utf-8")

        status, out, err = run("brief", "missing", str(package))

        assert (status, err) == (1, "")
        assert out.startswith("last-ferry-e03 (narrative, generated): ")
