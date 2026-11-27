"""CAN-017: a series whose rules say episodes stand alone sets `continuity` to standalone."""

from __future__ import annotations

from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.canon_continuity import rules_continuity
from dramakit.findings import FixKind
from issue_docs import one, skipped

STANDS_ALONE = {
    "id": "r-standalone",
    "text": "Each episode stands alone; no continuity between episodes is needed.",
}
RULES = {"rules": lambda old: [*old, STANDS_ALONE]}


class TestARuleThatSaysEpisodesStandAlone:
    def test_a_serial_series_is_flagged_at_its_continuity_with_the_rule_quoted(
        self, make_episode: MakeEpisode
    ) -> None:
        issue = one(rules_continuity(make_episode(bible=RULES)))

        assert issue.path == "series.format.continuity"
        assert "r-standalone" in issue.message
        assert "stands alone" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert "standalone" in (issue.suggested_fix or "")

    def test_a_series_that_sets_standalone_passes(self, make_episode: MakeEpisode) -> None:
        bible = {**RULES, "format.continuity": "standalone"}

        assert rules_continuity(make_episode(bible=bible)) == []

    def test_rules_that_say_nothing_of_episodes_pass(self, make_episode: MakeEpisode) -> None:
        assert rules_continuity(make_episode()) == []

    def test_a_series_with_no_rules_is_skipped(self, make_episode: MakeEpisode) -> None:
        assert "rule" in skipped(lambda: rules_continuity(make_episode(bible={"rules": []})))

    def test_a_rule_that_asks_for_continuity_is_no_finding(self, make_episode: MakeEpisode) -> None:
        asks = {"id": "r-serial", "text": "Each episode picks up where the last one stopped."}

        assert rules_continuity(make_episode(bible={"rules": lambda old: [*old, asks]})) == []
