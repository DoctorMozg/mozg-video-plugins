"""CAN-018: an episode of a series that asks for a next card names the next episode on it."""

from __future__ import annotations

from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.canon_next import next_card
from dramakit.findings import FixKind
from issue_docs import one, skipped

# The episode under test is number 3; the bible lists a fourth with a title.
NEXT = {
    "format.next_card": True,
    "episodes": lambda old: [*old, {"number": 4, "title": "Low Tide", "status": "planned"}],
}


def calling(text: str) -> dict[str, object]:
    return {"brief.call_to_action": {"text": text}}


class TestTheNextCard:
    def test_a_call_that_names_the_number_and_the_title_passes(
        self, make_episode: MakeEpisode
    ) -> None:
        episode = make_episode(calling("Watch episode 4, Low Tide, on Friday"), bible=NEXT)

        assert next_card(episode) == []

    def test_a_short_form_of_the_number_counts(self, make_episode: MakeEpisode) -> None:
        episode = make_episode(calling("Next: E04 Low Tide"), bible=NEXT)

        assert next_card(episode) == []

    def test_a_call_without_the_title_is_named(self, make_episode: MakeEpisode) -> None:
        issue = one(next_card(make_episode(calling("Watch episode 4 on Friday"), bible=NEXT)))

        assert issue.path == "brief.call_to_action.text"
        assert "episode 4, 'Low Tide'" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE

    def test_a_call_that_names_another_episode_is_named(self, make_episode: MakeEpisode) -> None:
        issue = one(next_card(make_episode(calling("Watch episode 5, Low Tide"), bible=NEXT)))

        assert "does not name it" in issue.message

    def test_a_next_episode_with_no_title_needs_the_number_only(
        self, make_episode: MakeEpisode
    ) -> None:
        bible = {
            "format.next_card": True,
            "episodes": lambda old: [*old, {"number": 4, "status": "planned"}],
        }

        assert next_card(make_episode(calling("Episode 4 is coming"), bible=bible)) == []

    def test_an_episode_with_no_call_to_action_is_named(self, make_episode: MakeEpisode) -> None:
        issue = one(next_card(make_episode(bible=NEXT)))

        assert issue.path == "brief.call_to_action"
        assert "has no call to action" in issue.message


class TestWhenTheRuleIdles:
    def test_a_series_that_sets_no_next_card_is_skipped(self, make_episode: MakeEpisode) -> None:
        bible = {"episodes": NEXT["episodes"]}

        assert "next_card" in skipped(lambda: next_card(make_episode(bible=bible)))

    def test_the_last_listed_episode_is_skipped(self, make_episode: MakeEpisode) -> None:
        assert "episode 4" in skipped(
            lambda: next_card(make_episode(bible={"format.next_card": True}))
        )
