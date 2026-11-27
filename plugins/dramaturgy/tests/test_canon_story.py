"""CAN-002, CAN-005 and CAN-007: the secrets, loops, exits and facts of an episode's series delta
held to the canon of its series."""

from __future__ import annotations

import pytest
from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.canon_story import flashback_facts, loop_windows, secret_known
from dramakit.findings import Issue
from dramakit.subject import Unavailable

# In the fiction bible Vera knows the secret from day 1; the loop opened in episode 1 should close
# in episodes 2 to 4; Bo leaves on day 2, order 3, and Bo sees the letter on day 1, order 2.
SECRET = "line-closes"
LOOP = "what-the-letter-says"
NOOR_LEARNS_ON_DAY_2 = {
    "secrets[0].known_by": lambda known: [*known, {"who": "noor", "since": {"day": 2}}]
}
DAY_2 = {"day": 2}
ACTIVE_FROM_DAY_1 = {"status": "active", "from_story_time": {"day": 1}}
SEASICK = {"id": "seasick", "from_story_time": DAY_2, "parent": "base", "reason": "Rough water."}
NOOR_HOLDS_LETTER = {
    "id": "noor-holds-letter",
    "subject": "Noor",
    "subject_id": "noor",
    "kind": "holds",
    "object_id": "letter",
    "value": "Noor had the letter all along.",
    "story_time": {"day": 1, "order": 1},
    "source": "retcon",
    "retcon": "retcon-1",
}
RETCON = {
    "id": "retcon-1",
    "log": 4,
    "reason": "The owner takes the letter from Vera.",
    "from_story_time": {"day": 1, "order": 1},
    "episodes": [1],
}
RETCON_WORDS = {
    "at": "2026-11-05T16:00:00Z",
    "command": "dramakit series retcon record proposal.json",
    "words": "Noor had the letter all along.",
}


def delta(**members: object) -> dict[str, object]:
    return {"series_delta": members}


def reveal(*to: str, secret: str = SECRET) -> dict[str, object]:
    return delta(secrets_revealed=[{"secret": secret, "to": list(to), "at": "s02"}])


def closes(*loops: str, **more: object) -> dict[str, object]:
    return delta(loops_closed=[{"loop": loop, "at": "s03"} for loop in loops], **more)


def leaves(who: str, status: str = "dead", **more: object) -> dict[str, object]:
    return delta(exits=[{"subject": who, "status": status, "at": "s02"}], **more)


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


class TestSecretKnown:
    def test_a_secret_someone_knows_may_be_revealed(self, make_episode: MakeEpisode) -> None:
        assert secret_known(make_episode(reveal("noor"))) == []

    @pytest.mark.parametrize(
        ("start", "end", "found"),
        [
            ((0, 0), (0, 0), ["series_delta.secrets_revealed[0].secret"]),
            ((0, 0), (0, 9), ["series_delta.secrets_revealed[0].secret"]),
            ((0, 0), (1, 0), []),
            ((1, 0), (1, 0), []),
        ],
        ids=["the day before", "late the day before", "until the day", "on the day"],
    )
    def test_a_secret_revealed_before_anyone_knows_it_is_found(
        self,
        make_episode: MakeEpisode,
        start: tuple[int, int],
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        subject = make_episode(reveal("noor"), start=start, end=end)

        assert paths(secret_known(subject)) == found

    def test_the_finding_names_who_learns_it_first(self, make_episode: MakeEpisode) -> None:
        issues = secret_known(make_episode(reveal("noor"), start=(0, 0)))

        assert issues[0].message == (
            "Episode 3 reveals the secret line-closes by day 0, and in the bible of last-ferry "
            "nobody knows it yet: the first character learns it at day 1."
        )

    @pytest.mark.parametrize(("end", "found"), [((1, 2), 0), ((1, 1), 1)])
    def test_the_order_within_the_day_counts(
        self, make_episode: MakeEpisode, end: tuple[int, int], found: int
    ) -> None:
        bible = {"secrets[0].known_by[0].since": {"day": 1, "order": 2}}

        subject = make_episode(reveal("noor"), bible=bible, start=(1, 0), end=end)

        assert len(secret_known(subject)) == found

    def test_the_first_of_several_knowers_is_named(self, make_episode: MakeEpisode) -> None:
        subject = make_episode(reveal("bo"), bible=NOOR_LEARNS_ON_DAY_2, start=(0, 0))

        assert secret_known(subject)[0].message.endswith("the first character learns it at day 1.")

    def test_a_secret_nobody_ever_knows_is_found(self, make_episode: MakeEpisode) -> None:
        bible: dict[str, object] = {"secrets[0].known_by": []}

        issues = secret_known(make_episode(reveal("noor"), bible=bible))

        assert issues[0].message.endswith("nobody knows it yet: no character ever knows it.")

    def test_a_secret_the_bible_does_not_hold_is_found(self, make_episode: MakeEpisode) -> None:
        issues = secret_known(make_episode(reveal("noor", secret="the-wreck")))

        assert paths(issues) == ["series_delta.secrets_revealed[0].secret"]
        assert issues[0].message == (
            "Episode 3 names the secret 'the-wreck', which the bible of last-ferry does not hold."
        )

    @pytest.mark.parametrize("edits", [{}, delta()], ids=["no delta", "an empty delta"])
    def test_an_episode_that_reveals_nothing_is_not_checked(
        self, make_episode: MakeEpisode, edits: dict[str, object]
    ) -> None:
        with pytest.raises(Unavailable, match="reveals no secret"):
            secret_known(make_episode(edits))


class TestLoopWindows:
    def test_an_open_loop_may_be_closed_or_left_open_within_its_window(
        self, make_episode: MakeEpisode
    ) -> None:
        assert loop_windows(make_episode(closes(LOOP))) == []
        assert loop_windows(make_episode()) == []

    @pytest.mark.parametrize(("last", "found"), [(2, ["series_delta.loops_closed"]), (3, [])])
    def test_a_loop_past_its_window_and_left_open_is_found(
        self, make_episode: MakeEpisode, last: int, found: list[str]
    ) -> None:
        bible = {"loops[0].window.last": last}

        assert paths(loop_windows(make_episode(bible=bible))) == found
        assert loop_windows(make_episode(closes(LOOP), bible=bible)) == []

    def test_the_overdue_finding_quotes_the_loop_and_its_window(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = loop_windows(make_episode(bible={"loops[0].window.last": 2}))

        assert issues[0].message == (
            "The loop what-the-letter-says ('What does the letter addressed to Noor say?') "
            "should have closed by episode 2, and episode 3 leaves it open."
        )

    def test_a_loop_the_bible_does_not_hold_is_found(self, make_episode: MakeEpisode) -> None:
        issues = loop_windows(make_episode(closes("who-sank-the-ferry")))

        assert paths(issues) == ["series_delta.loops_closed[0].loop"]
        assert "names the loop 'who-sank-the-ferry'" in issues[0].message

    @pytest.mark.parametrize(
        ("bible", "why"),
        [
            ({"loops[0].closed_in": 2}, "episode 2 closed it already"),
            ({"loops[0].opened_in": 3}, "the bible has it open in episode 3"),
        ],
        ids=["closed already", "not opened yet"],
    )
    def test_a_loop_that_is_not_open_cannot_be_closed(
        self, make_episode: MakeEpisode, bible: dict[str, object], why: str
    ) -> None:
        issues = loop_windows(make_episode(closes(LOOP), bible=bible))

        assert paths(issues) == ["series_delta.loops_closed[0].loop"]
        assert issues[0].message == (
            "Episode 3 closes the loop what-the-letter-says, which is not open as it begins: "
            f"{why}."
        )

    def test_a_loop_the_episode_opens_itself_may_be_closed(self, make_episode: MakeEpisode) -> None:
        opened = {
            "loop": "who-wrote-it",
            "text": "Who wrote the letter?",
            "weight": "minor",
            "window": {"first": 3, "last": 3},
            "at": "s01",
        }

        assert loop_windows(make_episode(closes("who-wrote-it", loops_opened=[opened]))) == []

    def test_an_episode_with_no_open_loop_that_closes_none_is_not_checked(
        self, make_episode: MakeEpisode
    ) -> None:
        with pytest.raises(Unavailable, match="no loop is open as the episode begins"):
            loop_windows(make_episode(bible={"loops[0].closed_in": 2}))


class TestFlashbackFacts:
    @pytest.mark.parametrize(
        ("who", "start", "end", "found"),
        [
            ("bo", (3, 0), (3, 0), []),
            ("bo", (1, 0), (1, 0), ["series_delta.exits[0]"]),
            ("bo", (1, 0), (2, 2), ["series_delta.exits[0]"]),
            ("bo", (1, 0), (2, 3), []),
            ("vera", (1, 0), (1, 0), ["series_delta.exits[0]"]),
            ("vera", (1, 0), (1, 1), []),
            ("noor", (1, 0), (2, 1), ["series_delta.exits[0]"]),
            ("noor", (1, 0), (2, 2), []),
        ],
        ids=[
            "after canon",
            "before his last mark",
            "an order before it",
            "up to it",
            "before her last fact",
            "up to her fact",
            "before her last state",
            "up to her state",
        ],
    )
    def test_a_death_before_the_bible_last_shows_the_character_is_found(
        self,
        make_episode: MakeEpisode,
        who: str,
        start: tuple[int, int],
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        subject = make_episode(leaves(who), start=start, end=end)

        assert paths(flashback_facts(subject)) == found

    def test_the_exit_finding_names_the_later_moment(self, make_episode: MakeEpisode) -> None:
        issues = flashback_facts(make_episode(leaves("bo", "exited"), start=(1, 0)))
        dies = flashback_facts(make_episode(leaves("bo", "dead"), start=(1, 0)))

        assert issues[0].message == (
            "Episode 3, set at day 1, has bo leave the story, and the bible of last-ferry holds "
            "them later, at day 2, order 3."
        )
        assert dies[0].message.startswith("Episode 3, set at day 1, has bo die, and")

    @pytest.mark.parametrize(
        "later",
        [
            {"cast[2].states": lambda states: [*states, SEASICK]},
            {"cast[2].status": [ACTIVE_FROM_DAY_1, {"status": "exited", "from_story_time": DAY_2}]},
        ],
        ids=["a state", "a status mark"],
    )
    def test_a_later_state_or_mark_alone_shows_the_character(
        self, make_episode: MakeEpisode, later: dict[str, object]
    ) -> None:
        subject = make_episode(leaves("vera"), bible=later, start=(1, 0), end=(1, 5))

        assert paths(flashback_facts(subject)) == ["series_delta.exits[0]"]
        assert flashback_facts(subject)[0].message.endswith("holds them later, at day 2.")

    def test_an_exit_the_episode_answers_with_a_return_is_kept(
        self, make_episode: MakeEpisode
    ) -> None:
        back = [{"subject": "bo", "at": "s04"}]

        assert (
            flashback_facts(make_episode(leaves("bo", "exited", returns=back), start=(1, 0))) == []
        )
        assert paths(
            flashback_facts(make_episode(leaves("bo", "dead", returns=back), start=(1, 0)))
        ) == ["series_delta.exits[0]"]

    @pytest.mark.parametrize("who", ["letter", "zed"], ids=["a prop", "nobody of the bible"])
    def test_an_exit_of_no_character_of_the_bible_is_not_held_to_it(
        self, make_episode: MakeEpisode, who: str
    ) -> None:
        assert flashback_facts(make_episode(leaves(who), start=(1, 0))) == []

    def test_a_retcon_that_took_a_later_fact_back_leaves_it_out(
        self, make_episode: MakeEpisode
    ) -> None:
        # Vera's one fact after day 1 is replaced at its own moment, so it never held.
        retconned = {
            "facts[0].superseded_by": "noor-holds-letter",
            "facts": lambda facts: [*facts, NOOR_HOLDS_LETTER],
            "retcons": [RETCON],
            "log": lambda log: [*log, RETCON_WORDS],
        }

        assert flashback_facts(make_episode(leaves("vera"), bible=retconned, start=(1, 0))) == []

    @pytest.mark.parametrize(
        ("fact", "end", "found"),
        [
            ("bo-saw-name", (1, 1), ["series_delta.facts_superseded[0].fact"]),
            ("bo-saw-name", (1, 2), []),
            ("no-such-fact", (1, 0), []),
        ],
        ids=["a later fact", "a fact of the episode's own time", "no fact of the bible"],
    )
    def test_a_fact_replaced_that_lies_after_the_episode_is_found(
        self,
        make_episode: MakeEpisode,
        fact: str,
        end: tuple[int, int],
        found: list[str],
    ) -> None:
        replaced = delta(facts_superseded=[{"fact": fact, "by": "f3", "at": "s02"}])

        issues = flashback_facts(make_episode(replaced, start=(1, 0), end=end))

        assert paths(issues) == found

    @pytest.mark.parametrize(
        ("to", "end", "found"),
        [
            (["bo", "noor"], (1, 0), ["series_delta.secrets_revealed[0].to[1]"]),
            (["noor"], (2, 0), []),
            (["vera"], (1, 0), []),
        ],
        ids=["learns it later", "learns it then", "knows it already"],
    )
    def test_a_secret_learnt_before_the_bible_has_it_learnt_is_found(
        self, make_episode: MakeEpisode, to: list[str], end: tuple[int, int], found: list[str]
    ) -> None:
        subject = make_episode(reveal(*to), bible=NOOR_LEARNS_ON_DAY_2, start=(1, 0), end=end)

        assert paths(flashback_facts(subject)) == found

    def test_a_secret_the_bible_does_not_hold_is_left_to_its_own_check(
        self, make_episode: MakeEpisode
    ) -> None:
        assert flashback_facts(make_episode(reveal("noor", secret="the-wreck"), start=(1, 0))) == []

    def test_an_episode_whose_delta_changes_no_canon_is_not_checked(
        self, make_episode: MakeEpisode
    ) -> None:
        with pytest.raises(Unavailable, match="records no exit, replaced fact or revealed secret"):
            flashback_facts(make_episode(closes(LOOP)))
