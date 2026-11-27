"""CAN-003 and CAN-004: the props, tracked levels, plates and states of an episode held to the
canon of its series."""

from __future__ import annotations

import pytest
from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.canon_things import plate_states, prop_standing
from dramakit.findings import Issue, Severity
from dramakit.subject import Unavailable

# The harbour's boat, which shots s03 and s04 show at condition 0: holed on day 2, condition 2.
BOAT = {
    "id": "boat",
    "name": "Small blue boat",
    "states": [
        {
            "id": "base",
            "from_story_time": {"day": 1},
            "tracked": [{"state": "condition", "level": 0}],
        },
        {
            "id": "holed",
            "from_story_time": {"day": 2},
            "parent": "base",
            "changes": {"condition": "holed below the waterline"},
            "tracked": [{"state": "condition", "level": 2}],
        },
    ],
}
WITH_BOAT = {"props": lambda props: [*props, BOAT]}
FIRST_SHOT = "shots[2].props"
NO_LEVELS: dict[str, object] = {"shots[2].tracked": [], "shots[3].tracked": []}


def holds_boat(who: str) -> dict[str, object]:
    return {
        "id": f"{who}-holds-boat",
        "subject": who.title(),
        "subject_id": who,
        "kind": "holds",
        "object_id": "boat",
        "value": f"{who.title()} owns the boat.",
        "story_time": {"day": 1},
        "source": "bible",
    }


def boat_marked(status: str, day: int) -> dict[str, object]:
    mark = {"status": status, "from_story_time": {"day": day}}
    return {"props": lambda props: [*props, {**BOAT, "status": [mark]}]}


def plated(plate: str) -> dict[str, object]:
    asset = {
        "id": "noor-ref",
        "kind": "character reference",
        "subject_id": "noor",
        "source": "library",
        "plate_id": plate,
    }
    return {"assets": lambda assets: [*assets, asset]}


def starts(*states: tuple[str, str, str | None]) -> dict[str, object]:
    started = [
        {"subject": who, "state": state, "at": "s02"}
        | ({} if parent is None else {"parent": parent})
        for who, state, parent in states
    ]
    return {"series_delta": {"states_started": started}}


def established(*facts: str) -> dict[str, object]:
    return {"series_delta": {"facts_established": [{"fact": fact, "at": "s02"} for fact in facts]}}


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


class TestPropStanding:
    def test_a_prop_the_bible_holds_as_it_stands_passes(self, make_episode: MakeEpisode) -> None:
        subject = make_episode(
            {"shots[2].tracked[0].level": 2, "shots[3].tracked[0].level": 3}, bible=WITH_BOAT
        )

        assert prop_standing(subject) == []

    def test_a_prop_held_by_two_characters_is_found_once(self, make_episode: MakeEpisode) -> None:
        bible = {
            **WITH_BOAT,
            "facts": lambda facts: [*facts, holds_boat("noor"), holds_boat("vera")],
        }
        edits = NO_LEVELS

        issues = prop_standing(make_episode(edits, bible=bible))

        assert paths(issues) == [FIRST_SHOT]
        assert issues[0].message.endswith("has noor and vera each holding it.")

    def test_one_holder_is_canon(self, make_episode: MakeEpisode) -> None:
        bible = {**WITH_BOAT, "facts": lambda facts: [*facts, holds_boat("noor")]}
        edits = NO_LEVELS

        assert prop_standing(make_episode(edits, bible=bible)) == []

    @pytest.mark.parametrize(
        ("status", "day", "start", "end", "found"),
        [
            ("destroyed", 3, (3, 0), (3, 0), [FIRST_SHOT]),
            ("destroyed", 3, (2, 9), (2, 9), []),
            ("destroyed", 3, (2, 9), (3, 0), []),
            ("used_up", 2, (3, 0), (3, 0), [FIRST_SHOT]),
            ("intact", 2, (3, 0), (3, 0), []),
        ],
        ids=["destroyed that day", "the day before", "destroyed within", "used up", "intact"],
    )
    def test_a_prop_gone_as_the_episode_starts_is_found_where_it_is_shown(
        self,
        make_episode: MakeEpisode,
        status: str,
        day: int,
        start: tuple[int, int],
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        edits = NO_LEVELS
        bible = boat_marked(status, day)

        issues = prop_standing(make_episode(edits, bible=bible, start=start, end=end))

        assert paths(issues) == found

    def test_the_gone_finding_says_how(self, make_episode: MakeEpisode) -> None:
        edits = NO_LEVELS

        destroyed = prop_standing(make_episode(edits, bible=boat_marked("destroyed", 2)))
        used = prop_standing(make_episode(edits, bible=boat_marked("used_up", 2)))

        assert destroyed[0].message.endswith("marks destroyed as of day 3.")
        assert used[0].message.endswith("marks used up as of day 3.")

    def test_a_level_below_the_bibles_is_found_in_every_shot(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = prop_standing(make_episode(bible=WITH_BOAT))

        assert paths(issues) == ["shots[2].tracked[0].level", "shots[3].tracked[0].level"]
        assert issues[0].quote == "shots[2].tracked[0].level is 0; the bible's level is 2"

    @pytest.mark.parametrize(
        ("start", "end", "found"), [((2, 0), (2, 0), 2), ((1, 9), (1, 9), 0), ((1, 9), (2, 0), 0)]
    )
    def test_the_level_is_the_one_reached_as_the_episode_starts(
        self, make_episode: MakeEpisode, start: tuple[int, int], end: tuple[int, int], found: int
    ) -> None:
        assert len(prop_standing(make_episode(bible=WITH_BOAT, start=start, end=end))) == found

    def test_the_name_of_the_level_is_matched_without_case(self, make_episode: MakeEpisode) -> None:
        subject = make_episode({"shots[2].tracked[0].state": "Condition"}, bible=WITH_BOAT)

        assert paths(prop_standing(subject)) == [
            "shots[2].tracked[0].level",
            "shots[3].tracked[0].level",
        ]

    def test_a_level_of_one_scene_starts_anew(self, make_episode: MakeEpisode) -> None:
        edits = {"shots[2].tracked[0].scope": "scene", "shots[3].tracked[0].scope": "scene"}

        assert prop_standing(make_episode(edits, bible=WITH_BOAT)) == []

    def test_a_level_the_bible_does_not_track_is_free(self, make_episode: MakeEpisode) -> None:
        subject = make_episode({"shots[2].tracked[0].state": "wetness"}, bible=WITH_BOAT)

        assert paths(prop_standing(subject)) == ["shots[3].tracked[0].level"]

    def test_a_level_of_a_subject_alone_is_checked(self, make_episode: MakeEpisode) -> None:
        tracked = {"shots[0].tracked": [{"id": "noor", "state": "health", "level": 1}]}

        assert prop_standing(make_episode(tracked)) == []

    def test_an_episode_with_no_prop_or_level_of_the_bible_is_not_checked(
        self, make_episode: MakeEpisode
    ) -> None:
        with pytest.raises(Unavailable, match="no shot shows a prop of the bible"):
            prop_standing(make_episode())


# Noor wears the oilskin from day 2, order 2; the library has a plate of each of her states.
OILSKIN = "noor-oilskin-front"
BASE = "noor-base-front"


class TestPlateStates:
    @pytest.mark.parametrize(
        ("plate", "start", "end", "found"),
        [
            (OILSKIN, (3, 0), (3, 0), []),
            (BASE, (3, 0), (3, 0), ["assets[2].plate_id"]),
            (OILSKIN, (2, 0), (2, 2), []),
            (OILSKIN, (2, 0), (2, 1), ["assets[2].plate_id"]),
            (BASE, (2, 0), (2, 2), []),
            (BASE, (2, 2), (3, 0), ["assets[2].plate_id"]),
        ],
        ids=[
            "current",
            "an earlier state",
            "begun in the episode",
            "begun after it",
            "left in it",
            "left at its start",
        ],
    )
    def test_a_plate_shows_a_state_of_the_episode(
        self,
        make_episode: MakeEpisode,
        plate: str,
        start: tuple[int, int],
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        subject = make_episode(plated(plate), start=start, end=end)

        assert paths(plate_states(subject)) == found

    def test_the_finding_names_the_states_of_the_episode(self, make_episode: MakeEpisode) -> None:
        issues = plate_states(make_episode(plated(BASE)))

        assert issues[0].message == (
            "The plate noor-base-front shows noor in the state base, and from day 3 to day 3 "
            "the bible has them in the states oilskin."
        )

    def test_a_state_the_episode_starts_may_be_shown(self, make_episode: MakeEpisode) -> None:
        later = {"cast[0].states[1].from_story_time": {"day": 4}}
        edits = {**plated(OILSKIN), **starts(("noor", "oilskin", "base"))}

        assert paths(plate_states(make_episode(plated(OILSKIN), bible=later))) == [
            "assets[2].plate_id"
        ]
        assert plate_states(make_episode(edits, bible=later)) == []
        other = {**plated(OILSKIN), **starts(("vera", "oilskin", "base"))}
        assert paths(plate_states(make_episode(other, bible=later))) == ["assets[2].plate_id"]

    def test_a_plate_before_the_first_state_is_found(self, make_episode: MakeEpisode) -> None:
        issues = plate_states(make_episode(plated(BASE), start=(0, 0)))

        assert issues[0].message.endswith("the bible has them in no state.")

    def test_a_subject_that_lists_no_state_may_show_the_implicit_one(
        self, make_episode: MakeEpisode
    ) -> None:
        # `series plates add` and `series cast` take a plate of `base` for such a subject.
        stateless = {
            "cast[0].states": [],
            "library.plates": lambda plates: [each for each in plates if each["state"] == "base"],
        }

        assert plate_states(make_episode(plated(BASE), bible=stateless)) == []

    def test_a_retired_plate_is_found_with_the_swap_that_mends_it(
        self, make_episode: MakeEpisode
    ) -> None:
        def retired(plates: list[dict[str, object]]) -> list[dict[str, object]]:
            return [
                {**each, "retired": {"words": "The likeness is wrong."}}
                if each["id"] == OILSKIN
                else each
                for each in plates
            ]

        issues = plate_states(make_episode(plated(OILSKIN), bible={"library.plates": retired}))

        assert paths(issues) == ["assets[2].plate_id"]
        assert "is retired" in issues[0].message
        assert "plates swap" in str(issues[0].suggested_fix)

    def test_a_plate_the_library_does_not_hold_is_found(self, make_episode: MakeEpisode) -> None:
        issues = plate_states(make_episode(plated("noor-wet-front")))

        assert paths(issues) == ["assets[2].plate_id"]
        assert issues[0].message == "The library of last-ferry has no plate noor-wet-front."

    @pytest.mark.parametrize(
        ("parent", "found"),
        [("noor-wet-front", ["assets[2].plate_id"]), (BASE, []), ("noor-oilskin-side", [])],
        ids=["another state", "the parent state", "the same state"],
    )
    def test_a_plate_is_an_edit_of_a_plate_of_its_state_or_its_parent(
        self, make_episode: MakeEpisode, parent: str, found: list[str]
    ) -> None:
        bible = {
            "cast[0].states": lambda states: [*states, WET],
            "library.plates": lambda plates: [*plates, NOOR_WET, NOOR_OILSKIN_SIDE],
            "library.plates[1].parent_plate": parent,
        }

        assert paths(plate_states(make_episode(plated(OILSKIN), bible=bible))) == found

    @pytest.mark.parametrize(
        ("states", "found"),
        [
            ((("noor", "wet", "base"),), []),
            ((("noor", "wet", None),), []),
            ((("noor", "wet", "drowned"),), ["series_delta.states_started[0].parent"]),
            ((("noor", "wet", "base"), ("noor", "dry", "wet")), []),
            (
                (("noor", "dry", "wet"), ("noor", "wet", "base")),
                ["series_delta.states_started[0].parent"],
            ),
            (
                (("vera", "dry", "wet"), ("noor", "wet", "base")),
                ["series_delta.states_started[0].parent"],
            ),
            (
                (("vera", "wet", "base"), ("noor", "dry", "wet")),
                ["series_delta.states_started[1].parent"],
            ),
            ((("zed", "wet", None),), ["series_delta.states_started[0].subject"]),
        ],
        ids=[
            "from a state",
            "anew",
            "from no state",
            "from one begun earlier",
            "from one begun later",
            "from another subject's",
            "from one another subject began",
            "of no subject",
        ],
    )
    def test_a_state_the_episode_starts_derives_from_one_the_subject_has(
        self,
        make_episode: MakeEpisode,
        states: tuple[tuple[str, str, str | None], ...],
        found: list[str],
    ) -> None:
        assert paths(plate_states(make_episode(starts(*states)))) == found

    def test_a_subject_with_no_state_says_so(self, make_episode: MakeEpisode) -> None:
        issues = plate_states(make_episode(starts(("letter", "torn", "sealed"))))

        assert (
            issues[0].quote
            == "series_delta.states_started[0].parent is sealed; letter has no state"
        )

    def test_a_fact_of_a_subject_the_bible_lacks_is_a_warning_naming_the_series_edit(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = plate_states(make_episode(established("f3", "f1")))

        assert paths(issues) == ["series_delta.facts_established[0]"]
        assert "'boat'" in issues[0].message
        assert "dramakit series edit" in (issues[0].suggested_fix or "")
        assert issues[0].at_most is Severity.WARNING

    def test_a_fact_of_a_subject_the_bible_holds_passes(self, make_episode: MakeEpisode) -> None:
        assert plate_states(make_episode(established("f3", "f1"), bible=WITH_BOAT)) == []

    def test_an_episode_with_no_library_plate_or_new_state_is_not_checked(
        self, make_episode: MakeEpisode
    ) -> None:
        with pytest.raises(Unavailable, match="no asset is a plate of the library"):
            plate_states(make_episode())


WET = {
    "id": "wet",
    "from_story_time": {"day": 1, "order": 5},
    "parent": "base",
    "changes": {"outfit": "a soaked navy coat"},
}
NOOR_WET = {
    "id": "noor-wet-front",
    "subject": "noor",
    "state": "wet",
    "view": "front",
    "file": "../library/plates/noor/wet/front.png",
    "sha256": "3" * 64,
}
NOOR_OILSKIN_SIDE = {
    "id": "noor-oilskin-side",
    "subject": "noor",
    "state": "oilskin",
    "view": "side",
    "file": "../library/plates/noor/oilskin/side.png",
    "sha256": "4" * 64,
}
