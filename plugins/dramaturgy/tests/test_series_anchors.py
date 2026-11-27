"""The anchors of a series character as the state in force at an episode's start changes them."""

from __future__ import annotations

import pytest
from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from dramakit.export_anchors import identity_sentences
from dramakit.package import IdentityAnchors, Package
from dramakit.series_anchors import package_in_state

BASE = [{"id": "base", "from_story_time": {"day": 1}, "reason": "As designed."}]
COATLESS = {
    "id": "coatless",
    "from_story_time": {"day": 1, "order": 5},
    "parent": "base",
    "changes": {
        "outfit": "a grey jumper",
        "base_expression": "shivering",
        "drops": ["hair"],
    },
    "reason": "He left the coat on the pier.",
}


def fisherman(package: Package) -> IdentityAnchors:
    anchors = package.characters[0].identity_anchors
    assert anchors is not None
    return anchors


class TestThePackageInTheState:
    def test_the_anchors_a_state_replaces_and_drops_are_changed_and_gone(
        self, make_episode: MakeEpisode
    ) -> None:
        subject = make_episode(bible={"cast[3].states": [*BASE, COATLESS]})
        before = fisherman(subject.package)

        after = fisherman(package_in_state(subject.package, subject.canon))

        assert (after.outfit, after.base_expression, after.hair) == (
            "a grey jumper",
            "shivering",
            None,
        )
        assert (after.sex, after.age_range) == (before.sex, before.age_range)

    def test_the_line_of_the_exporter_follows_the_state(self, make_episode: MakeEpisode) -> None:
        subject = make_episode(bible={"cast[3].states": [*BASE, COATLESS]})
        exported = package_in_state(subject.package, subject.canon)
        coat = fisherman(subject.package).outfit
        assert coat is not None

        told = " ".join(identity_sentences(exported.characters[0], None))
        plain = " ".join(identity_sentences(subject.package.characters[0], None))

        assert "a grey jumper" in told
        assert coat in plain
        assert coat not in told

    def test_a_state_that_has_not_begun_changes_nothing(self, make_episode: MakeEpisode) -> None:
        later = {**COATLESS, "from_story_time": {"day": 4}}
        subject = make_episode(bible={"cast[3].states": [*BASE, later]})

        assert package_in_state(subject.package, subject.canon) == subject.package

    def test_a_state_that_has_ended_changes_nothing(self, make_episode: MakeEpisode) -> None:
        ended = {**COATLESS, "until": {"day": 2}}
        subject = make_episode(bible={"cast[3].states": [*BASE, ended]})

        assert package_in_state(subject.package, subject.canon) == subject.package

    def test_a_package_of_no_series_is_as_it_is(self, make_episode: MakeEpisode) -> None:
        subject = make_episode()

        assert package_in_state(subject.package, None) is subject.package

    @pytest.mark.parametrize("anchor", ["outfit", "hair"])
    def test_a_dropped_anchor_is_gone_from_the_line(
        self, make_episode: MakeEpisode, anchor: str
    ) -> None:
        state = {**COATLESS, "changes": {"drops": [anchor]}}
        subject = make_episode(bible={"cast[3].states": [*BASE, state]})
        exported = package_in_state(subject.package, subject.canon)

        assert getattr(fisherman(exported), anchor) is None
