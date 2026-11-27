"""`dramakit series release` and `close`: the fiction example's second episode, taken back out of
its canon, released and closed again from a package that carries it as a series delta."""

from __future__ import annotations

import io
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.package import StoryTime
from dramakit.series_canon import CanonIndex
from fixtures_package import MakeDocument
from series_docs import WriteSeries, example_bible, typed
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 14, 0, tzinfo=UTC)
WORDS = "Close two, the oilskin stays."
E02_FACTS = ("noor-coat-torn", "bo-leaves")
# The moment e02 ends, where close records what the episode changed.
E02_END = {"day": 2, "order": 3}
OILSKIN = "Bo's yellow oilskin over her torn navy coat"


def before_e02_closed() -> Json:
    """The fiction example as it stood with e02 open: none of what e02 established is canon."""
    bible = example_bible("fiction")
    noor, bo = bible["cast"][0], bible["cast"][1]
    noor["states"] = noor["states"][:1]
    bo.pop("status")
    bible["library"]["plates"] = [p for p in bible["library"]["plates"] if p["state"] == "base"]
    bible["facts"] = [fact for fact in bible["facts"] if fact["id"] not in E02_FACTS]
    bible["events"] = bible["events"][:1]
    bible["episodes"][1]["status"] = "open"
    bible["episodes"][1].pop("package")
    bible["log"] = bible["log"][:2]
    return bible


def e02_edits(bible_path: Path, package_path: Path) -> Json:
    """The harbour example made into e02: two characters of the series, its facts and its delta."""
    link = {
        "series_id": "last-ferry",
        "episode": 2,
        "bible": Path(os.path.relpath(bible_path, package_path.parent)).as_posix(),
        "story_time": {"start": {"day": 2, "order": 1}, "end": E02_END},
        "bible_sha": "0" * 64,
    }
    example = {fact["id"]: fact for fact in example_bible("fiction")["facts"]}
    facts = [
        {key: example[name][key] for key in ("id", "subject", "subject_id", "kind", "value")}
        for name in E02_FACTS
    ]
    delta = {
        "facts_established": [{"fact": name, "at": "b2"} for name in E02_FACTS],
        "states_started": [
            {
                "subject": "noor",
                "state": "oilskin",
                "parent": "base",
                "changes": {"outfit": OILSKIN},
                "reason": "The storm tore her coat, and Bo gave her his oilskin before he left.",
                "at": "s03",
            }
        ],
        "exits": [{"subject": "bo", "status": "exited", "fact": "bo-leaves", "at": "s04"}],
    }
    return {
        "brief.series": link,
        "characters": lambda old: [
            *old,
            {**old[0], "id": "noor", "name": "Noor"},
            {**old[0], "id": "bo", "name": "Bo"},
        ],
        "script.facts": lambda old: [*old, *[{**fact, "beat_id": "b2"} for fact in facts]],
        "series_delta": delta,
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
    return write_series(before_e02_closed())


@pytest.fixture
def package_path(bible_path: Path, make_document: MakeDocument, examples_dir: Path) -> Path:
    path = bible_path.parents[1] / "episodes" / "e02-storm" / "drama" / "package.json"
    path.parent.mkdir(parents=True)
    document = make_document(e02_edits(bible_path, path))
    script = document["script"]["file"]
    (path.parent / script).write_text((examples_dir / script).read_text(encoding="utf-8"))
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def series(bible_path: Path) -> list[str]:
    return ["--series", str(bible_path.parents[1])]


def release(bible_path: Path, package_path: Path, number: int = 2) -> tuple[int, str, str]:
    words = ["--words", "Release two."]
    return run("release", str(number), "--package", str(package_path), *words, *series(bible_path))


def close(bible_path: Path, number: int = 2, words: str = WORDS) -> tuple[int, str, str]:
    return run("close", str(number), "--words", words, *series(bible_path))


class TestClose:
    def test_closing_e02_gives_the_canon_of_the_example(
        self, bible_path: Path, package_path: Path
    ) -> None:
        assert release(bible_path, package_path)[0] == EXIT_OK

        status, out, _ = close(bible_path)

        assert status == EXIT_OK
        assert out.splitlines()[0] == "closed e02"
        closed, example = read(bible_path), example_bible("fiction")
        assert closed["episodes"][1]["status"] == "closed"
        assert closed["log"][-1]["words"] == WORDS
        made = {fact["id"]: fact for fact in closed["facts"]}
        for fact in example["facts"]:
            entered = f"e02-{fact['id']}" if fact["id"] in E02_FACTS else fact["id"]
            blank = {"id": None, "story_time": None}
            assert made[entered] | blank == fact | blank
        assert [made[f"e02-{name}"]["story_time"] for name in E02_FACTS] == [E02_END, E02_END]
        ours, theirs = CanonIndex(typed(closed)), CanonIndex(typed(example))
        for moment in (StoryTime(day=2, order=3), StoryTime(day=3)):
            for who in ("noor", "bo", "vera"):
                assert ours.status_of(who, moment) == theirs.status_of(who, moment)
                state, wanted = ours.state_of(who, moment), theirs.state_of(who, moment)
                assert (state and state.id) == (wanted and wanted.id)
        assert ours.open_loops(3) == theirs.open_loops(3)

    def test_a_state_that_ends_and_drops_an_anchor_goes_into_the_bible_as_written(
        self, bible_path: Path, package_path: Path
    ) -> None:
        document = read(package_path)
        started = document["series_delta"]["states_started"][0]
        started["until"] = {"day": 4, "order": 2}
        started["changes"] = {"outfit": OILSKIN, "build": "hunched", "drops": ["hair"]}
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(bible_path, package_path)

        assert close(bible_path)[0] == EXIT_OK

        oilskin = next(s for s in read(bible_path)["cast"][0]["states"] if s["id"] == "oilskin")
        assert oilskin["until"] == {"day": 4, "order": 2}
        assert oilskin["changes"] == {"outfit": OILSKIN, "build": "hunched", "drops": ["hair"]}

    def test_a_package_changed_since_release_is_refused_and_canon_stays(
        self, bible_path: Path, package_path: Path
    ) -> None:
        release(bible_path, package_path)
        package_path.write_text(package_path.read_text(encoding="utf-8") + "\n")
        before = bible_path.read_bytes()

        status, _, err = close(bible_path)

        assert status == EXIT_USAGE
        assert "changed since e02 was released" in err
        assert bible_path.read_bytes() == before

    def test_an_episode_not_released_is_not_closed(self, bible_path: Path) -> None:
        status, _, err = close(bible_path, 3)

        assert status == EXIT_USAGE
        assert "e03 of last-ferry is planned; an episode is closed once it is released" in err

    def test_a_close_without_words_writes_nothing(
        self, bible_path: Path, package_path: Path
    ) -> None:
        release(bible_path, package_path)
        before = bible_path.read_bytes()

        status, _, err = close(bible_path, words=" ")

        assert status == EXIT_USAGE
        assert "the owner's words are empty" in err
        assert bible_path.read_bytes() == before


def canon_fact(number: int) -> Json:
    """A fact e01 left in canon under the id its own package gave it."""
    return {
        "id": f"f{number}",
        "subject": "Vera",
        "subject_id": "vera",
        "kind": "holds",
        "value": f"Vera keeps the letter, note {number}.",
        "story_time": {"day": 1, "order": 1},
        "source": "episode",
        "episode": 1,
    }


def package_fact(number: int, subject: str, kind: str) -> Json:
    return {
        "id": f"f{number}",
        "beat_id": "b2",
        "subject": subject.title(),
        "subject_id": subject,
        "kind": kind,
        "value": f"{subject.title()} and note {number} of e02",
    }


@pytest.fixture
def numbered_from_f1(bible_path: Path, package_path: Path) -> Path:
    """e01 closed with f1-f3 in canon; the released e02 package numbers its own facts f1-f4."""
    bible = read(bible_path)
    bible["facts"] += [canon_fact(number) for number in (1, 2, 3)]
    bible_path.write_text(json.dumps(bible, indent=2), encoding="utf-8")
    document = read(package_path)
    document["script"]["facts"] = [
        package_fact(1, "noor", "holds"),
        package_fact(2, "bo", "exited"),
        package_fact(3, "noor", "holds"),
        package_fact(4, "noor", "holds"),
    ]
    delta = document["series_delta"]
    delta["facts_established"] = [{"fact": f"f{number}", "at": "b2"} for number in (1, 2, 3, 4)]
    delta["facts_superseded"] = [{"fact": "f1", "by": "f4", "at": "b2"}]
    delta["exits"] = [{"subject": "bo", "status": "exited", "fact": "f2", "at": "s04"}]
    package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    assert release(bible_path, package_path)[0] == EXIT_OK
    return bible_path


class TestFactIdsFromEveryPackage:
    def test_facts_numbered_from_f1_again_enter_canon_under_the_episode_prefix(
        self, numbered_from_f1: Path
    ) -> None:
        status, _, err = close(numbered_from_f1)

        assert (status, err) == (EXIT_OK, "")
        ids = [fact["id"] for fact in read(numbered_from_f1)["facts"] if fact["id"][0] in "fe"]
        assert ids[-7:] == ["f1", "f2", "f3", "e02-f1", "e02-f2", "e02-f3", "e02-f4"]

    def test_references_land_on_the_package_fact_or_the_canon_fact_by_what_the_field_names(
        self, numbered_from_f1: Path
    ) -> None:
        close(numbered_from_f1)

        closed = read(numbered_from_f1)
        made = {fact["id"]: fact for fact in closed["facts"]}
        assert made["f1"]["superseded_by"] == "e02-f4"
        assert "superseded_by" not in made["e02-f1"]
        bo = next(each for each in closed["cast"] if each["id"] == "bo")
        assert bo["status"][-1]["fact"] == "e02-f2"

    def test_the_bible_loads_clean_after_the_close(self, numbered_from_f1: Path) -> None:
        close(numbered_from_f1)

        assert typed(read(numbered_from_f1)).facts_by_id.keys() >= {"f1", "e02-f4"}

    def test_a_citation_of_a_package_fact_the_delta_does_not_establish_is_refused(
        self, numbered_from_f1: Path, package_path: Path
    ) -> None:
        document = read(package_path)
        document["series_delta"]["facts_established"].pop()
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(numbered_from_f1, package_path)

        status, _, err = close(numbered_from_f1)

        assert status == EXIT_USAGE
        assert "series_delta.facts_superseded[0].by names the package fact 'f4'" in err


class TestAFactOfASubjectTheBibleLacks:
    def test_every_missing_subject_is_named_at_once_and_nothing_is_written(
        self, bible_path: Path, package_path: Path
    ) -> None:
        document = read(package_path)
        document["script"]["facts"] = [
            package_fact(1, "cellar", "holds"),
            package_fact(2, "noor", "holds"),
            package_fact(3, "surgery", "holds"),
        ]
        document["series_delta"]["facts_established"] = [
            {"fact": f"f{number}", "at": "b2"} for number in (1, 2, 3)
        ]
        document["series_delta"].pop("exits")
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(bible_path, package_path)
        before = bible_path.read_text(encoding="utf-8")

        status, _, err = close(bible_path)

        assert status == EXIT_USAGE
        assert "series_delta.facts_established[0], fact f1 with subject_id 'cellar'" in err
        assert "series_delta.facts_established[2], fact f3 with subject_id 'surgery'" in err
        assert "dramakit series edit --from DRAFT" in err
        assert "package stays as released" in err
        assert bible_path.read_text(encoding="utf-8") == before


class TestAnExitOfASubjectTheBibleLacks:
    def test_the_refusal_names_the_delta_entry_and_the_series_edit_that_adds_the_subject(
        self, bible_path: Path, package_path: Path
    ) -> None:
        document = read(package_path)
        document["characters"].append({**document["characters"][0], "id": "guest", "name": "Guest"})
        document["series_delta"]["exits"][0]["subject"] = "guest"
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(bible_path, package_path)

        status, _, err = close(bible_path)

        assert status == EXIT_USAGE
        assert "no character, place or prop 'guest'" in err
        assert "series_delta.exits[0] of e02 names" in err
        assert "dramakit series edit --from DRAFT" in err
        assert read(bible_path)["episodes"][1]["status"] == "released"


class TestRelease:
    def test_the_package_is_recorded_from_the_bible_folder_with_its_hash(
        self, bible_path: Path, package_path: Path
    ) -> None:
        status, _, _ = release(bible_path, package_path)

        assert status == EXIT_OK
        recorded = read(bible_path)["episodes"][1]
        assert recorded["status"] == "released"
        assert recorded["package"]["file"] == "../episodes/e02-storm/drama/package.json"

    def test_a_closed_episode_is_not_released_again(
        self, bible_path: Path, package_path: Path
    ) -> None:
        status, _, err = release(bible_path, package_path, number=1)

        assert status == EXIT_USAGE
        assert "e01 of last-ferry is closed; only an open or a released episode" in err


def record_plate(bible_path: Path, subject: str, state: str) -> tuple[int, str, str]:
    picture = bible_path.parents[1] / "library" / f"{subject}-{state}.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(f"{subject} in {state}".encode())
    return run(
        "plates",
        "add",
        str(picture),
        "--subject",
        subject,
        "--state",
        state,
        "--view",
        "front",
        "--parent",
        "noor-base-front",
        "--words",
        "Keep the oilskin plate.",
        *series(bible_path),
    )


class TestAPlateOfAStateTheEpisodeStarts:
    def test_it_is_recorded_before_the_close_and_waits_for_it(
        self, bible_path: Path, package_path: Path
    ) -> None:
        status, out, _ = record_plate(bible_path, "noor", "oilskin")

        assert status == EXIT_OK
        assert out.endswith("; it waits for the close of e02, which starts the state\n")
        plate = next(
            p
            for p in read(bible_path)["library"]["plates"]
            if p["id"].endswith("-front") and p["state"] == "oilskin"
        )
        assert plate["pending_episode"] == 2

    def test_the_close_takes_the_waiting_off_and_the_plate_is_of_the_new_state(
        self, bible_path: Path, package_path: Path
    ) -> None:
        record_plate(bible_path, "noor", "oilskin")
        release(bible_path, package_path)

        status, out, _ = close(bible_path)

        assert status == EXIT_OK
        assert "plate noor-oilskin-front is of the state oilskin" in out
        plates = {p["id"]: p for p in read(bible_path)["library"]["plates"]}
        assert "pending_episode" not in plates["noor-oilskin-front"]
        index = CanonIndex(typed(read(bible_path)))
        assert [p.id for p in index.plates_of("noor", StoryTime(day=3))] == ["noor-oilskin-front"]

    def test_a_state_no_open_episode_starts_is_still_refused(
        self, bible_path: Path, package_path: Path
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = record_plate(bible_path, "noor", "drowned")

        assert status == EXIT_USAGE
        assert "noor has no state 'drowned'; its states: base" in err
        assert bible_path.read_bytes() == before

    def test_a_plate_waiting_for_a_state_the_delta_drops_stops_the_close(
        self, bible_path: Path, package_path: Path
    ) -> None:
        record_plate(bible_path, "noor", "oilskin")
        document = read(package_path)
        document["series_delta"]["states_started"] = []
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        release(bible_path, package_path)
        before = bible_path.read_bytes()

        status, _, err = close(bible_path)

        assert status == EXIT_USAGE
        assert "the plate noor-oilskin-front waits for e02 to start the state 'oilskin'" in err
        assert bible_path.read_bytes() == before

    def test_the_cast_of_its_episode_has_the_plate(
        self, bible_path: Path, package_path: Path
    ) -> None:
        record_plate(bible_path, "noor", "oilskin")

        status, out, _ = run("cast", str(package_path))

        assert status == EXIT_OK, out
        plate_ids = [a["plate_id"] for a in read(package_path)["assets"] if "plate_id" in a]
        assert "noor-oilskin-front" in plate_ids


LETTER = "what-the-letter-says"


def opens(loop: str) -> dict[str, object]:
    window = {"first": 3, "last": 4}
    return {"loop": loop, "text": "Who sent it?", "weight": "major", "window": window, "at": "b2"}


@pytest.fixture
def opening(
    bible_path: Path, make_document: MakeDocument, package_path: Path
) -> Callable[[str], Path]:
    """Rewrites the e02 package so its delta opens the named loop."""

    def make(loop: str) -> Path:
        edits = e02_edits(bible_path, package_path)
        delta = cast(Json, edits["series_delta"])
        edits["series_delta"] = {**delta, "loops_opened": [opens(loop)]}
        document = make_document(edits)
        package_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return package_path

    return make


class TestALoopTheBibleAlreadyHolds:
    def test_a_loop_planned_for_this_episode_is_taken_once_in_the_deltas_words(
        self, bible_path: Path, opening: Callable[[str], Path]
    ) -> None:
        bible = read(bible_path)
        planned = {"id": "who-sent-it", "text": "Planned.", "weight": "minor", "opened_in": 2,
                   "window": {"first": 2, "last": 3}}  # fmt: skip
        bible["loops"].append(planned)
        bible_path.write_text(json.dumps(bible, indent=2), encoding="utf-8")
        assert release(bible_path, opening("who-sent-it"))[0] == EXIT_OK

        status, out, err = close(bible_path)

        assert status == EXIT_OK, err
        loops = [each for each in read(bible_path)["loops"] if each["id"] == "who-sent-it"]
        assert loops == [planned | {"text": "Who sent it?", "weight": "major",
                                    "window": {"first": 3, "last": 4}}]  # fmt: skip
        assert "loop who-sent-it opened as the bible planned it" in out

    def test_a_loop_open_since_an_earlier_episode_is_refused_and_canon_stays(
        self, bible_path: Path, opening: Callable[[str], Path]
    ) -> None:
        assert release(bible_path, opening(LETTER))[0] == EXIT_OK
        before = bible_path.read_text(encoding="utf-8")

        status, _, err = close(bible_path)

        assert status != EXIT_OK
        assert f"names loop {LETTER}, which the bible already holds from episode 1" in err
        assert bible_path.read_text(encoding="utf-8") == before
