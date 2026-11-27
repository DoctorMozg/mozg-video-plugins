"""`dramakit series ruling record`: a judged finding ruled wrong on the owner's words, canon left
as it is, and the rulings counted per rule by `show`."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 13, 0, tzinfo=UTC)
WORDS = "The judge is wrong: Noor never said that line."
# A rule a reviewer judges, and one a script decides.
JUDGED = "CHR-006"
SCRIPTED = "CHR-001"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


QUOTE = "Noor's line in s03 contradicts her voice in e01."
# What the canon round kept in the package of episode 3: a judged finding at a place, in the shape
# the judge answers with.
FINDINGS: list[Json] = [
    {
        "rule": rule,
        "tier": "reviewed_invariant",
        "severity": "warning",
        "message": "Noor's line does not sound like her.",
        "quote": QUOTE,
        "status": "unverified",
        "path": path,
        "fix_kind": "creative",
        "suggested_fix": "Give the line to the skipper.",
        "refs": ["noor", "s03"],
    }
    for rule, path in (("CHR-006", "shots[2]"), ("CHR-006", "shots[4]"), ("DLG-005", "shots[2]"))
]
# The same place, another rule, another words: a ruling on one rule never borrows the other's quote.
FINDINGS[2] = {**FINDINGS[2], "quote": "Noor's reply is out of order."}


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    """The fiction series with episode 3 open and its package holding the kept findings."""
    document = edited(
        example_bible("fiction"),
        {
            "episodes[2].status": "open",
            "episodes[2].folder": "../episodes/e03",
            "episodes[2].story_time": {
                "start": {"day": 3, "order": 1},
                "end": {"day": 3, "order": 2},
            },
        },
    )
    path = write_series(document)
    package = path.parent.parent / "episodes" / "e03" / "drama" / "package.json"
    package.parent.mkdir(parents=True)
    package.write_text(json.dumps({"tail": {"findings": FINDINGS}}), encoding="utf-8")
    return path


@pytest.fixture
def quote(tmp_path: Path) -> Path:
    path = tmp_path / "quote.txt"
    path.write_text(QUOTE + "\n", encoding="utf-8")
    return path


def quote_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "given.txt"
    path.write_text(text, encoding="utf-8")
    return path


def rule_on(
    bible_path: Path, quote: Path, rule: str, path: str = "shots[2]", episode: str = "3"
) -> tuple[int, str, str]:
    return run(
        "ruling",
        "record",
        "--rule",
        rule,
        "--episode",
        episode,
        "--path",
        path,
        "--quote-file",
        str(quote),
        "--words",
        WORDS,
        "--series",
        str(bible_path.parents[1]),
    )


class TestRuling:
    def test_a_judged_finding_is_ruled_wrong_and_canon_stays(
        self, bible_path: Path, quote: Path
    ) -> None:
        before = read(bible_path)

        status, out, _ = rule_on(bible_path, quote, JUDGED)

        assert status == EXIT_OK
        assert out == f"recorded ruling-1: {JUDGED} at shots[2] in e03 is wrong\n"
        after = read(bible_path)
        assert after["rulings"] == [
            {
                "id": "ruling-1",
                "log": 4,
                "rule": JUDGED,
                "episode": 3,
                "path": "shots[2]",
                "quote": QUOTE,
            }
        ]
        assert after["log"][-1]["words"] == WORDS
        unchanged = {key: value for key, value in after.items() if key not in ("rulings", "log")}
        assert unchanged == {key: value for key, value in before.items() if key != "log"}

    def test_a_ruling_on_a_scripted_rule_is_refused(self, bible_path: Path, quote: Path) -> None:
        before = bible_path.read_bytes()

        status, _, err = rule_on(bible_path, quote, SCRIPTED)

        assert status == EXIT_USAGE
        assert "a ruling clears judged findings only" in err
        assert bible_path.read_bytes() == before

    def test_an_unknown_rule_and_a_second_ruling_on_one_finding_are_refused(
        self, bible_path: Path, quote: Path
    ) -> None:
        rule_on(bible_path, quote, JUDGED)

        unknown = rule_on(bible_path, quote, "CHR-999")
        again = rule_on(bible_path, quote, JUDGED)

        assert unknown[0] == again[0] == EXIT_USAGE
        assert "there is no rule 'CHR-999'" in unknown[2]
        assert f"ruling-1 already rules on {JUDGED} at shots[2] in e03" in again[2]

    def test_show_counts_the_rulings_per_rule(
        self, bible_path: Path, quote: Path, tmp_path: Path
    ) -> None:
        rule_on(bible_path, quote, JUDGED)
        rule_on(bible_path, quote, JUDGED, path="shots[4]")
        rule_on(bible_path, quote_file(tmp_path, json.dumps(FINDINGS[2])), "DLG-005")

        _, out, _ = run("show", "--series", str(bible_path.parents[1]))

        assert out.endswith(f"rulings per rule: {JUDGED} 2, DLG-005 1\n")


class TestTheQuoteMatchesAFinding:
    def test_the_whole_finding_as_judged_records_like_its_bare_quote(
        self, bible_path: Path, tmp_path: Path
    ) -> None:
        whole = quote_file(tmp_path, json.dumps(FINDINGS[0], indent=2))

        status, _, _ = rule_on(bible_path, whole, JUDGED)

        assert status == EXIT_OK
        assert read(bible_path)["rulings"][0]["quote"] == QUOTE

    def test_a_quote_that_matches_no_finding_is_refused_naming_both_and_writes_nothing(
        self, bible_path: Path, tmp_path: Path
    ) -> None:
        before = bible_path.read_bytes()
        wrong = quote_file(tmp_path, "Noor never said that line.")

        status, _, err = rule_on(bible_path, wrong, JUDGED)

        assert status == EXIT_USAGE
        assert 'given "Noor never said that line."' in err
        assert f'wanted "{QUOTE}"' in err
        assert bible_path.read_bytes() == before

    def test_a_finding_json_with_another_quote_is_refused_too(
        self, bible_path: Path, tmp_path: Path
    ) -> None:
        other = quote_file(tmp_path, json.dumps({**FINDINGS[0], "quote": "a paraphrase"}))

        status, _, err = rule_on(bible_path, other, JUDGED)

        assert status == EXIT_USAGE
        assert 'given "a paraphrase"' in err

    def test_a_path_the_package_keeps_no_finding_at_is_refused(
        self, bible_path: Path, quote: Path
    ) -> None:
        status, _, err = rule_on(bible_path, quote, JUDGED, path="shots[9]")

        assert status == EXIT_USAGE
        assert f"the package of e03 keeps no {JUDGED} finding at shots[9]" in err

    def test_an_episode_without_a_package_is_refused(self, bible_path: Path, quote: Path) -> None:
        status, _, err = rule_on(bible_path, quote, JUDGED, episode="2")

        assert status == EXIT_USAGE
        assert "e02 has no package to read the finding from" in err

    @pytest.mark.parametrize("decoded", [{"rule": JUDGED}, {"quote": "  "}, {"quote": 4}])
    def test_a_json_that_is_no_finding_is_refused(
        self, bible_path: Path, tmp_path: Path, decoded: Json
    ) -> None:
        status, _, err = rule_on(bible_path, quote_file(tmp_path, json.dumps(decoded)), JUDGED)

        assert status == EXIT_USAGE
        assert "no quote" in err

    def test_the_quote_of_another_rule_at_the_same_place_is_refused(
        self, bible_path: Path, tmp_path: Path
    ) -> None:
        theirs = quote_file(tmp_path, "Noor's reply is out of order.")

        status, _, err = rule_on(bible_path, theirs, JUDGED)

        assert status == EXIT_USAGE
        assert f'wanted "{QUOTE}"' in err

    def test_the_ruling_keeps_the_quote_as_the_package_wrote_it(
        self, bible_path: Path, quote: Path
    ) -> None:
        package = bible_path.parents[1] / "episodes" / "e03" / "drama" / "package.json"
        padded = {**FINDINGS[0], "quote": f"  {QUOTE} "}
        package.write_text(json.dumps({"tail": {"findings": [padded]}}), encoding="utf-8")

        status, _, _ = rule_on(bible_path, quote, JUDGED)

        assert status == EXIT_OK
        assert read(bible_path)["rulings"][0]["quote"] == f"  {QUOTE} "


class TestALaterRoundRewordsTheFinding:
    REWORDED = "Noor's line in s03 contradicts her voice in e01; the skipper should say it"

    @pytest.fixture
    def reworded(self, bible_path: Path, quote: Path, tmp_path: Path) -> Path:
        """Ruling-1 recorded, then a new canon round kept the same finding in other words."""
        rule_on(bible_path, quote, JUDGED)
        package = bible_path.parents[1] / "episodes" / "e03" / "drama" / "package.json"
        findings = [{**FINDINGS[0], "quote": self.REWORDED}, *FINDINGS[1:]]
        package.write_text(json.dumps({"tail": {"findings": findings}}), encoding="utf-8")
        return quote_file(tmp_path, self.REWORDED)

    def test_recording_it_again_renews_the_ruling_and_counts_it_once(
        self, bible_path: Path, reworded: Path
    ) -> None:
        status, out, _ = rule_on(bible_path, reworded, JUDGED)

        assert status == EXIT_OK
        assert out == f"renewed ruling-1: {JUDGED} at shots[2] in e03 is wrong\n"
        after = read(bible_path)
        assert [(each["id"], each["log"], each["quote"]) for each in after["rulings"]] == [
            ("ruling-1", 5, self.REWORDED)
        ]
        _, shown, _ = run("show", "--series", str(bible_path.parents[1]))
        assert shown.endswith(f"rulings per rule: {JUDGED} 1\n")

    def test_the_old_words_match_no_kept_finding(self, bible_path: Path, quote: Path) -> None:
        rule_on(bible_path, quote, JUDGED)
        package = bible_path.parents[1] / "episodes" / "e03" / "drama" / "package.json"
        package.write_text(
            json.dumps({"tail": {"findings": [{**FINDINGS[0], "quote": self.REWORDED}]}}),
            encoding="utf-8",
        )

        status, _, err = rule_on(bible_path, quote, JUDGED)

        assert status == EXIT_USAGE
        assert f'wanted "{self.REWORDED}"' in err
