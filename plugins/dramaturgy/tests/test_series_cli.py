"""`dramakit series`: init from a draft, show the canon as of a day, the handbook, the check."""

from __future__ import annotations

import hashlib
import io
import json
import textwrap
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit import series_cli
from dramakit.app import build_command_line, main
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.series_handbook import HANDBOOK_FILE
from dramakit.series_write import bible_text
from series_docs import BIBLE_FILE, MakeBible, WriteSeries, example_bible
from series_docs import make_bible as make_bible  # the fixture
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 5, 9, 30, tzinfo=UTC)
WORDS = "Yes, start the series from this draft."


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def draft_of(document: Json) -> Json:
    """A bible without its log, which is what init is given."""
    return {key: value for key, value in document.items() if key != "log"}


def with_files(document: Json, bible_path: Path) -> Json:
    """Writes every file the bible records beside it and records the sha256 of what was written."""

    def visit(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("file"), str) and "sha256" in node:
                path = bible_path.parent / node["file"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(node["file"].encode())
                node["sha256"] = hashlib.sha256(node["file"].encode()).hexdigest()
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(document)
    return document


@pytest.fixture
def draft(tmp_path: Path) -> Path:
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(draft_of(example_bible("fiction"))), encoding="utf-8")
    return path


class TestHelp:
    def test_the_help_starts_with_its_usage(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["series", "--help"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_OK
        help_text = capsys.readouterr().out
        assert help_text.startswith("usage: dramakit series")
        for action in ("init", "show", "handbook", "check"):
            assert f"    {action} " in help_text


class TestInit:
    def test_init_writes_the_bible_with_the_owners_words_and_the_handbook(
        self, tmp_path: Path, draft: Path
    ) -> None:
        folder = tmp_path / "last-ferry"

        status, out, _ = run(["init", str(folder), "--from", str(draft), "--words", WORDS])

        assert status == EXIT_OK
        bible = json.loads((folder / BIBLE_FILE).read_text(encoding="utf-8"))
        assert bible["log"] == [
            {
                "at": "2026-11-05T09:30:00Z",
                "command": f"dramakit series init {folder} --from {draft}",
                "words": WORDS,
            }
        ]
        assert draft_of(bible) == json.loads(draft.read_text(encoding="utf-8"))
        handbook = folder / "series" / HANDBOOK_FILE
        assert "<h1>Last Ferry</h1>" in handbook.read_text(encoding="utf-8")
        assert out == f"started last-ferry: {folder / BIBLE_FILE}\nhandbook: {handbook}\n"

    def test_a_second_init_is_refused_and_leaves_the_bible_as_it_was(
        self, tmp_path: Path, draft: Path
    ) -> None:
        folder = str(tmp_path / "last-ferry")
        run(["init", folder, "--from", str(draft), "--words", WORDS])
        before = (tmp_path / "last-ferry" / BIBLE_FILE).read_bytes()

        status, _, err = run(["init", folder, "--from", str(draft), "--words", "Again."])

        assert status == EXIT_USAGE
        assert "already exists; a series is started once" in err
        assert (tmp_path / "last-ferry" / BIBLE_FILE).read_bytes() == before

    def test_a_path_with_spaces_is_recorded_as_typed(self, tmp_path: Path, draft: Path) -> None:
        folder = tmp_path / "the ferry"

        run(["init", str(folder), "--from", str(draft), "--words", WORDS])

        logged = json.loads((folder / BIBLE_FILE).read_text(encoding="utf-8"))["log"][0]
        assert logged["command"] == f"dramakit series init '{folder}' --from {draft}"

    @pytest.mark.parametrize(
        ("draft_text", "words", "refusal"),
        [
            (
                json.dumps(example_bible("fiction")),
                WORDS,
                "the draft has a log; the first entry is written from the words",
            ),
            ("[]", WORDS, "is not a JSON object"),
            (
                json.dumps(draft_of(example_bible("fiction")) | {"premise": ""}),
                WORDS,
                "breaks the series-bible contract: premise",
            ),
            (json.dumps(draft_of(example_bible("fiction"))), "  ", "the owner's words are empty"),
            ("{", WORDS, "the draft bible"),
        ],
        ids=["log", "not-an-object", "contract", "no-words", "not-json"],
    )
    def test_a_draft_that_cannot_start_a_series_writes_nothing(
        self, tmp_path: Path, draft_text: str, words: str, refusal: str
    ) -> None:
        draft = tmp_path / "draft.json"
        draft.write_text(draft_text, encoding="utf-8")

        status, _, err = run(["init", str(tmp_path / "s"), "--from", str(draft), "--words", words])

        assert status == EXIT_USAGE
        assert refusal in err
        assert not (tmp_path / "s").exists()

    def test_a_broken_reference_is_refused_with_its_place(self, tmp_path: Path) -> None:
        document = draft_of(example_bible("fiction"))
        document["library"]["plates"][1]["parent_plate"] = "nobody-front"
        draft = tmp_path / "draft.json"
        draft.write_text(json.dumps(document), encoding="utf-8")

        status, _, err = run(["init", str(tmp_path / "s"), "--from", str(draft), "--words", WORDS])

        assert status == EXIT_USAGE
        assert "library.plates[1].parent_plate names no plate: 'nobody-front'" in err


@pytest.fixture
def fiction(write_series: WriteSeries) -> str:
    """The series folder of the fiction example."""
    return str(write_series(example_bible("fiction")).parents[1])


class TestShow:
    def test_without_a_day_it_reads_the_latest_moment(self, fiction: str) -> None:
        status, out, _ = run(["show", "--series", fiction])

        assert status == EXIT_OK
        assert out.splitlines()[0] == "Last Ferry (last-ferry), as of day 2 · 3"
        assert "  bo (Bo): exited; state base from day 1; plates bo-base-front" in out
        assert (
            "  noor (Noor): active; state oilskin from day 2 · 2; plates noor-oilskin-front" in out
        )
        assert "  letter (the sealed letter): intact; no state yet; held by vera" in out
        assert "  line-closes: known to vera" in out
        assert out.endswith(
            "loops open going into e03: what-the-letter-says (major, window e02 to e04)\n"
        )

    def test_a_day_alone_reads_the_end_of_it(self, fiction: str) -> None:
        _, whole_day, _ = run(["show", "--series", fiction, "--as-of", "2"])
        _, before_bo_leaves, _ = run(["show", "--series", fiction, "--as-of", "2.2"])

        assert "as of day 2 · 3" in whole_day
        assert "bo (Bo): exited" in whole_day
        assert "bo (Bo): active" in before_bo_leaves

    def test_a_flashback_day_reads_the_earlier_state(self, write_series: WriteSeries) -> None:
        series = str(write_series(example_bible("flashback")).parents[1])

        _, then, _ = run(["show", "--series", series, "--as-of", "-14600"])
        _, now, _ = run(["show", "--series", series])

        assert "ida (Ida): active; state young from day -14600; plates ida-young-front" in then
        assert "ida (Ida): dead; state old from day 1; plates ida-old-front" in now

    def test_a_loop_past_its_window_is_named(
        self, make_bible: MakeBible, write_series: WriteSeries
    ) -> None:
        document = make_bible({"loops[0].window.last": 2})
        series = str(write_series(document).parents[1])

        _, out, _ = run(["show", "--series", series])

        assert out.endswith("past their window: what-the-letter-says\n")

    @pytest.mark.parametrize("day", ["4.x", "four", "4.-1"])
    def test_a_day_that_is_no_number_is_a_usage_error(
        self, fiction: str, day: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run(["show", "--series", fiction, "--as-of", day])

        assert stop.value.code == EXIT_USAGE
        assert "a story day is a whole number such as 4 or 4.2" in capsys.readouterr().err

    def test_a_folder_without_a_bible_is_refused(self, tmp_path: Path) -> None:
        status, _, err = run(["show", "--series", str(tmp_path)])

        assert status == EXIT_USAGE
        assert "not found" in err


class TestHandbook:
    def test_the_handbook_is_rendered_again(self, fiction: str) -> None:
        handbook = Path(fiction) / "series" / HANDBOOK_FILE

        status, out, _ = run(["handbook", "--series", fiction])

        assert (status, out) == (EXIT_OK, f"handbook: {handbook}\n")
        assert handbook.read_text(encoding="utf-8").startswith("<!doctype html>")


class TestCheck:
    @pytest.fixture
    def whole(self, write_series: WriteSeries) -> Path:
        """The fiction series with every recorded file in place and its handbook rendered."""
        bible_path = write_series(example_bible("fiction"))
        document = with_files(example_bible("fiction"), bible_path)
        bible_path.write_text(bible_text(document), encoding="utf-8")
        run(["handbook", "--series", str(bible_path.parents[1])])
        return bible_path

    def test_a_whole_series_passes(self, whole: Path) -> None:
        status, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert status == EXIT_OK
        assert out.splitlines() == [
            "[ok  ] bible: last-ferry holds together: 3 characters, 2 places, 1 prop, 4 facts, "
            "3 episodes",
            "[ok  ] files: 17 recorded files, each with the bytes recorded",
            f"[ok  ] handbook: {whole.parent / HANDBOOK_FILE} is the one the bible renders",
            "[ok  ] loops: no loop is open past its window at e03",
            "[ok  ] episodes: each open episode records the bible as it stands",
            "[ok  ] order: no episode is under way behind an earlier one that is not closed",
            "series check: 6 ok, 0 warn, 0 fail",
        ]

    def test_a_changed_or_missing_file_fails(self, whole: Path) -> None:
        (whole.parent / "../library/plates/bo/base/front.png").write_bytes(b"repainted")
        (whole.parent / "../library/plates/vera/base/front.png").unlink()

        status, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert status == EXIT_FAILED
        assert (
            "[FAIL] files: ../library/plates/bo/base/front.png has changed since the bible " in out
        )
        assert "; the file was not found at " in out
        assert "../library/plates/vera/base/front.png" in out

    def test_a_changed_or_missing_library_file_of_any_kind_fails(self, whole: Path) -> None:
        document = json.loads(whole.read_text(encoding="utf-8"))
        library = document["library"]
        changed = [library["music"][0], library["sounds"][0], library["graphics"][1]]
        for item in changed:
            (whole.parent / item["file"]).write_bytes(b"made again")
        (whole.parent / library["footage"][0]["file"]).unlink()
        voice = library["voices"][0]
        (whole.parent / voice["embedding"]["file"]).write_bytes(b"another voice")

        status, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert status == EXIT_FAILED
        for file in [item["file"] for item in changed] + [voice["embedding"]["file"]]:
            assert f"{file} has changed since the bible recorded it" in out
        assert "the file was not found at " in out
        assert library["footage"][0]["file"] in out

    def test_a_stale_handbook_and_an_overdue_loop_warn(self, whole: Path) -> None:
        document = json.loads(whole.read_text(encoding="utf-8"))
        document["loops"][0]["window"]["last"] = 2
        whole.write_text(bible_text(document), encoding="utf-8")

        status, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert status == EXIT_OK
        assert "[warn] handbook: " in out
        assert "fix: dramakit series handbook" in out
        assert "[warn] loops: open past their window at e03: what-the-letter-says" in out

    @staticmethod
    def open_up(bible_path: Path, episode: Json) -> None:
        """Gives the episode a package file that records no bible sha, so it is never stale."""
        text = "{}"
        (bible_path.parent / episode["package"]["file"]).write_text(text)
        episode["package"]["sha256"] = hashlib.sha256(text.encode()).hexdigest()

    @pytest.mark.parametrize("behind", ["open", "released"])
    def test_an_episode_under_way_behind_an_open_one_warns(self, whole: Path, behind: str) -> None:
        document = json.loads(whole.read_text(encoding="utf-8"))
        for episode, state in zip(document["episodes"], ("open", behind), strict=False):
            episode["status"] = state
            self.open_up(whole, episode)
        whole.write_text(bible_text(document), encoding="utf-8")

        status, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert status == EXIT_OK
        assert f"[warn] order: e02 is {behind} while the earlier e01 is not closed" in out
        assert "fix: dramakit series close 1" in out

    def test_a_planned_episode_behind_an_open_one_is_in_order(self, whole: Path) -> None:
        document = json.loads(whole.read_text(encoding="utf-8"))
        document["episodes"][0]["status"] = "open"
        self.open_up(whole, document["episodes"][0])
        whole.write_text(bible_text(document), encoding="utf-8")

        _, out, _ = run(["check", "--series", str(whole.parents[1])])

        assert "[ok  ] order: " in out

    def test_a_bible_that_does_not_hold_together_fails(
        self, make_bible: MakeBible, write_series: WriteSeries
    ) -> None:
        series = write_series(make_bible({"cast[0].states[1].parent": "gone"})).parents[1]

        status, out, _ = run(["check", "--series", str(series)])

        assert status == EXIT_FAILED
        assert out.startswith("[FAIL] bible: ")
        assert "cast[0].states[1].parent names no state of noor: 'gone'" in out

    def test_a_folder_without_a_bible_cannot_be_checked(self, tmp_path: Path) -> None:
        status, _, err = run(["check", "--series", str(tmp_path)])

        assert status == EXIT_USAGE
        assert f"there is no series bible at {tmp_path / BIBLE_FILE}" in err


class TestActionTable:
    def test_an_action_in_a_module_of_its_own_is_built_from_one_line(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "series_hello.py").write_text(
            textwrap.dedent(
                """
                from dramakit.cli import Command

                def action(context):
                    def configure(parser):
                        parser.set_defaults(handler=lambda args, out, err: out.write("hi") and 0)

                    return Command("hello", "say hello", configure)
                """
            ),
            encoding="utf-8",
        )
        monkeypatch.syspath_prepend(str(tmp_path))
        hello = series_cli._action_in("series_hello")
        monkeypatch.setattr(series_cli, "ACTIONS", (*series_cli.ACTIONS, hello))

        assert run(["hello"]) == (EXIT_OK, "hi", "")

    def test_a_module_whose_action_makes_no_command_is_a_bug(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "series_broken.py").write_text("def action(context):\n    return 1\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        broken = series_cli._action_in("series_broken")
        monkeypatch.setattr(series_cli, "ACTIONS", (*series_cli.ACTIONS, broken))

        with pytest.raises(TypeError, match=r"series_broken\.action made 1, not a command"):
            run(["show"])
