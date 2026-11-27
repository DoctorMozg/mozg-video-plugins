"""Canon as of a story time: facts, standing, states and plates, secrets, props and loops."""

from __future__ import annotations

import random
import time
from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.package import StoryTime
from dramakit.series_canon import CanonIndex
from dramakit.series_model import Bible
from dramakit.series_terms import CastStatus, ThingStatus
from series_docs import MakeBible, example_bible, typed
from series_docs import make_bible as make_bible  # the fixture
from series_gen import CHARACTERS, PROPS, SECRETS, long_bible


def at(day: int, order: int = 0) -> StoryTime:
    return StoryTime(day=day, order=order)


def index_of(document: Json) -> CanonIndex:
    return CanonIndex(typed(document))


@pytest.fixture(scope="module")
def fiction() -> CanonIndex:
    return index_of(example_bible("fiction"))


@pytest.fixture(scope="module")
def flashback() -> CanonIndex:
    return index_of(example_bible("flashback"))


# A second holder of the letter on day 3, and a fact on day 4 that takes Bo's exit back.
BO_RETURNS: Json = {
    "id": "bo-returns",
    "subject": "Bo",
    "subject_id": "bo",
    "kind": "alive",
    "value": "Bo comes back on the first morning ferry.",
    "story_time": {"day": 4},
    "source": "episode",
    "episode": 3,
}
NOOR_HOLDS: Json = {
    "id": "noor-holds-letter",
    "subject": "Noor",
    "subject_id": "noor",
    "kind": "holds",
    "value": "Noor takes the letter.",
    "object_id": "letter",
    "story_time": {"day": 3},
    "source": "episode",
    "episode": 3,
}


class TestFacts:
    def test_a_fact_holds_from_its_moment_on(self, fiction: CanonIndex) -> None:
        assert not fiction.holds("bo-leaves", at(2, 2))
        assert fiction.holds("bo-leaves", at(2, 3))
        assert fiction.holds("bo-leaves", at(300))

    def test_a_retcon_at_the_same_moment_replaces_the_fact_outright(
        self, flashback: CanonIndex
    ) -> None:
        assert not flashback.holds("lamp-reason-storm", at(-14600))
        assert not flashback.holds("lamp-reason-storm", at(50))
        assert flashback.holds("lamp-reason-promise", at(-14600))

    def test_a_fact_superseded_later_holds_until_its_successor(self, make_bible: MakeBible) -> None:
        document = make_bible({"facts[0].superseded_by": "noor-holds-letter"})
        document["facts"].append(NOOR_HOLDS)
        index = index_of(document)
        assert index.holds("vera-holds-letter", at(2, 9))
        assert not index.holds("vera-holds-letter", at(3))

    def test_facts_of_a_subject_come_in_story_order(self, flashback: CanonIndex) -> None:
        assert [fact.id for fact in flashback.facts_of("ida")] == ["ida-dies"]
        assert flashback.facts_of("lamp-room") == ()


class TestStatus:
    def test_a_character_stands_as_its_latest_mark(self, fiction: CanonIndex) -> None:
        assert fiction.status_of("bo", at(2, 2)) is CastStatus.ACTIVE
        assert fiction.status_of("bo", at(2, 3)) is CastStatus.EXITED

    def test_with_no_mark_a_character_is_active(self, fiction: CanonIndex) -> None:
        assert fiction.status_of("noor", at(99)) is CastStatus.ACTIVE
        assert fiction.status_of("bo", at(0)) is CastStatus.ACTIVE

    def test_a_flashback_day_reads_the_dead_alive(self, flashback: CanonIndex) -> None:
        assert flashback.status_of("ida", at(-14600)) is CastStatus.ACTIVE
        assert flashback.status_of("ida", at(9)) is CastStatus.ACTIVE
        assert flashback.status_of("ida", at(10)) is CastStatus.DEAD

    def test_a_mark_stands_down_once_its_fact_is_superseded(self, make_bible: MakeBible) -> None:
        document = make_bible({"facts[3].superseded_by": "bo-returns"})
        document["facts"].append(BO_RETURNS)
        index = index_of(document)
        assert index.status_of("bo", at(3)) is CastStatus.EXITED
        assert index.status_of("bo", at(4)) is CastStatus.ACTIVE

    def test_a_place_or_prop_is_intact_until_a_mark_says_otherwise(
        self, make_bible: MakeBible
    ) -> None:
        mark = {"status": "destroyed", "from_story_time": {"day": 3}}
        index = index_of(make_bible({"props[0].status": [mark]}))
        assert index.thing_status("letter", at(2)) is ThingStatus.INTACT
        assert index.thing_status("letter", at(3)) is ThingStatus.DESTROYED
        assert index.thing_status("deck", at(3)) is ThingStatus.INTACT


class TestStates:
    def test_the_state_in_force_is_the_latest_started(self, fiction: CanonIndex) -> None:
        before = fiction.state_of("noor", at(2, 1))
        after = fiction.state_of("noor", at(2, 2))
        assert before is not None
        assert after is not None
        assert (before.id, after.id) == ("base", "oilskin")
        assert [plate.id for plate in fiction.plates_of("noor", at(2, 2))] == ["noor-oilskin-front"]

    def test_a_flashback_day_reads_the_earlier_state_and_its_plates(
        self, flashback: CanonIndex
    ) -> None:
        young = flashback.state_of("ida", at(-14600))
        old = flashback.state_of("ida", at(1))
        assert young is not None
        assert old is not None
        assert (young.id, old.id) == ("young", "old")
        assert [plate.id for plate in flashback.plates_of("ida", at(-14600))] == ["ida-young-front"]

    def test_a_state_that_has_ended_gives_way_to_the_latest_one_still_holding(self) -> None:
        music = index_of(example_bible("music"))

        def held(day: int, order: int = 0) -> str | None:
            state = music.state_of("singer", at(day, order))
            return None if state is None else state.id

        assert [held(119), held(120, 1), held(120, 9), held(121), held(270), held(330)] == [
            "base",
            "swim",
            "swim",
            "base",
            "winter",
            "base",
        ]

    def test_a_subject_whose_only_state_ended_has_none_after_it(
        self, make_bible: MakeBible
    ) -> None:
        index = index_of(make_bible({"cast[1].states[0].until": {"day": 5}}))

        assert index.state_of("bo", at(4)) is not None
        assert index.state_of("bo", at(5)) is None
        assert index.plates_of("bo", at(5)) == ()

    def test_tracked_levels_outlast_the_state_that_set_them(self, make_bible: MakeBible) -> None:
        document = make_bible(
            {
                "props[0].states": [
                    {
                        "id": "base",
                        "from_story_time": {"day": 1},
                        "tracked": [{"state": "dent", "level": 1}],
                        "until": {"day": 3},
                    },
                ]
            }
        )

        assert index_of(document).levels_of("letter", at(9)) == {"dent": 1}

    def test_before_its_first_state_a_subject_has_none(self, fiction: CanonIndex) -> None:
        assert fiction.state_of("noor", at(0)) is None
        assert fiction.plates_of("noor", at(0)) == ()
        assert fiction.state_of("letter", at(5)) is None

    def test_tracked_levels_hold_from_the_state_that_sets_them(self, flashback: CanonIndex) -> None:
        assert flashback.levels_of("logbook", at(10)) == {}
        assert flashback.levels_of("logbook", at(11)) == {"integrity": 1}
        assert flashback.levels_of("logbook", at(400)) == {"integrity": 1}


class TestSecretsAndProps:
    def test_a_character_knows_a_secret_from_its_moment(self, fiction: CanonIndex) -> None:
        assert fiction.knowers_of("line-closes", at(0)) == frozenset()
        assert fiction.knowers_of("line-closes", at(1)) == {"vera"}

    def test_a_prop_is_held_by_the_subject_of_a_holding_fact(self, fiction: CanonIndex) -> None:
        letter = fiction.prop_at("letter", at(1, 1))
        assert letter.holders == ("vera",)
        assert letter.status is ThingStatus.INTACT
        assert fiction.prop_at("letter", at(0)).holders == ()

    def test_two_holding_facts_at_once_give_two_holders(self, make_bible: MakeBible) -> None:
        document = make_bible()
        document["facts"].append(NOOR_HOLDS)
        assert index_of(document).prop_at("letter", at(3)).holders == ("vera", "noor")

    def test_a_handed_over_prop_has_one_holder(self, make_bible: MakeBible) -> None:
        document = make_bible({"facts[0].superseded_by": "noor-holds-letter"})
        document["facts"].append(NOOR_HOLDS)
        index = index_of(document)
        assert index.prop_at("letter", at(3)).holders == ("noor",)
        assert index.prop_at("letter", at(2)).holders == ("vera",)


class TestLoops:
    def test_a_loop_is_open_from_the_episode_after_it_opened(self, fiction: CanonIndex) -> None:
        assert fiction.open_loops(1) == ()
        assert [loop.id for loop in fiction.open_loops(2)] == ["what-the-letter-says"]

    def test_a_loop_closed_in_an_episode_is_open_as_it_begins(self, make_bible: MakeBible) -> None:
        index = index_of(make_bible({"loops[0].closed_in": 3}))
        assert [loop.id for loop in index.open_loops(3)] == ["what-the-letter-says"]
        assert index.open_loops(4) == ()

    def test_an_open_loop_past_its_window_is_overdue(self, fiction: CanonIndex) -> None:
        assert fiction.overdue_loops(4) == ()
        assert [loop.id for loop in fiction.overdue_loops(5)] == ["what-the-letter-says"]


class TestRefusals:
    @pytest.mark.parametrize(
        ("ask", "message"),
        [
            (lambda index: index.status_of("letter", at(1)), "no character 'letter'"),
            (lambda index: index.thing_status("noor", at(1)), "no place or prop 'noor'"),
            (lambda index: index.state_of("ghost", at(1)), "no character, place or prop 'ghost'"),
            (lambda index: index.knowers_of("fare", at(1)), "no secret 'fare'"),
            (lambda index: index.prop_at("deck", at(1)), "no prop 'deck'"),
            (lambda index: index.holds("bo-stays", at(1)), "no fact 'bo-stays'"),
            (lambda index: index.open_loops(0), "a whole number from 1, got 0"),
        ],
    )
    def test_a_question_about_nothing_in_the_bible_is_refused(
        self, fiction: CanonIndex, ask: Callable[[CanonIndex], object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            ask(fiction)

    def test_an_index_is_built_from_a_loaded_bible(self) -> None:
        with pytest.raises(ValueError, match="a loaded Bible"):
            CanonIndex(example_bible("fiction"))  # type: ignore[arg-type]


def status_by_history(bible: Bible, character_id: str, moment: StoryTime) -> CastStatus:
    """The answer worked out from the whole history, as a reader without the index would."""
    character = bible.character(character_id)
    assert character is not None
    standing = CastStatus.ACTIVE
    for mark in character.status:
        fact = None if mark.fact is None else bible.facts_by_id[mark.fact]
        successor = None
        if fact is not None and fact.superseded_by is not None:
            successor = bible.facts_by_id[fact.superseded_by]
        stands = fact is None or successor is None or moment < successor.story_time
        if mark.from_story_time <= moment and stands:
            standing = mark.status
    return standing


def holders_by_history(bible: Bible, prop_id: str, moment: StoryTime) -> tuple[str, ...]:
    held = []
    for fact in sorted(bible.facts, key=lambda each: each.story_time):
        if fact.object_id != prop_id or fact.story_time > moment:
            continue
        successor = None if fact.superseded_by is None else bible.facts_by_id[fact.superseded_by]
        if successor is None or moment < successor.story_time:
            held.append(fact.subject_id or fact.subject)
    return tuple(held)


class TestLongRun:
    @pytest.fixture(scope="class")
    def long_run(self) -> Bible:
        return typed(long_bible(200))

    def test_200_episodes_build_and_answer_1000_questions_quickly(self) -> None:
        document = long_bible(200)
        started = time.perf_counter()
        index = CanonIndex(typed(document))
        pick = random.Random(12)
        for _ in range(250):
            moment = at(pick.randint(-10, 210))
            index.status_of(f"c{pick.randrange(CHARACTERS)}", moment)
            index.plates_of(f"c{pick.randrange(CHARACTERS)}", moment)
            index.prop_at(f"p{pick.randrange(PROPS)}", moment)
            index.knowers_of(f"secret{pick.randrange(SECRETS)}", moment)
        elapsed = time.perf_counter() - started
        assert len(index.bible.episodes) == 200
        # 0.06 s on the build machine (2026-11-05); the bound only catches a reader of history.
        assert elapsed < 10, f"200 episodes took {elapsed:.2f} s"

    def test_the_index_agrees_with_the_history_at_every_sampled_moment(
        self, long_run: Bible
    ) -> None:
        index = CanonIndex(long_run)
        pick = random.Random(5)
        for _ in range(300):
            moment = at(pick.randint(-5, 205))
            character = f"c{pick.randrange(CHARACTERS)}"
            prop = f"p{pick.randrange(PROPS)}"
            assert index.status_of(character, moment) is status_by_history(
                long_run, character, moment
            )
            assert index.prop_at(prop, moment).holders == holders_by_history(long_run, prop, moment)

    def test_a_long_run_keeps_one_holder_and_the_dead_stay_dead(self, long_run: Bible) -> None:
        index = CanonIndex(long_run)
        last = f"c{CHARACTERS - 1}"
        assert index.status_of(last, at(99)) is CastStatus.ACTIVE
        assert index.status_of(last, at(100)) is CastStatus.DEAD
        assert all(len(index.prop_at(f"p{prop}", at(150)).holders) == 1 for prop in range(PROPS))
        state = index.state_of("c0", at(150))
        assert state is not None
        assert state.id == "s7"
        assert len(index.overdue_loops(200)) > 0
