"""TIM-021: the end card closes each cut it belongs to and holds long enough to be read."""

from __future__ import annotations

from dramakit.plan_end_card import end_card_hold
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example plays four shots of 4 s, s01 to s04, a master of 16 s.


def card(**fields: object) -> dict[str, object]:
    return {"id": "end", "kind": "end_card", "rendered_in": "post", **fields}


def ad(*cards: dict[str, object], kept: list[dict[str, object]] | None = None) -> dict[str, object]:
    """The harbour example as an ad with a 6 s version that keeps s01 and s04 (or `kept`)."""
    shots = kept if kept is not None else [{"shot_id": "s01"}, {"shot_id": "s04"}]
    return {
        "brief.call_to_action": {"text": "Book a table tonight"},
        "brief.versions": [{"id": "v6", "runtime_s": 6}],
        "versions": [{"id": "v6", "shots": shots}],
        "overlays": list(cards),
    }


class TestACardThatClosesItsCuts:
    def test_a_card_over_the_last_shot_closes_the_master_and_the_version(
        self, make_subject: MakeSubject
    ) -> None:
        assert end_card_hold(make_subject(ad(card(shot_id="s04")))) == []

    def test_a_card_over_the_last_two_seconds_holds_exactly_enough(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(card(range_s={"start_s": 14, "end_s": 16}))

        assert end_card_hold(make_subject(edits)) == []


class TestACardThatDoesNotClose:
    def test_a_card_before_the_last_shot_is_named_in_the_master_and_the_version(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(card(shot_id="s01"), kept=[{"shot_id": "s01"}, {"shot_id": "s04"}])

        issues = end_card_hold(make_subject(edits))

        assert paths(issues) == ["overlays[0]", "overlays[0]"]
        assert issues[0].message == (
            "The end card 'end' ends at 4 s, before the master ends at 16 s, and an end card "
            "closes its cut."
        )
        assert "the version 'v6' ends on another shot" in issues[1].message


class TestAShortCard:
    def test_a_card_of_one_second_is_under_the_family_hold(self, make_subject: MakeSubject) -> None:
        issue = one(end_card_hold(make_subject(ad(card(range_s={"start_s": 15, "end_s": 16})))))

        assert issue.message == (
            "The end card 'end' holds 1 s in the master, under the 2 s the family gives an end "
            "card to be read."
        )

    def test_a_version_that_keeps_one_second_of_the_card_shot_is_too_short(
        self, make_subject: MakeSubject
    ) -> None:
        kept: list[dict[str, object]] = [{"shot_id": "s01"}, {"shot_id": "s04", "out_s": 1}]

        issue = one(end_card_hold(make_subject(ad(card(shot_id="s04"), kept=kept))))

        assert "holds 1 s in the version 'v6'" in issue.message

    def test_the_own_card_of_a_version_is_measured_by_its_range(
        self, make_subject: MakeSubject
    ) -> None:
        own = card(id="end-v6", shot_id="s04", version="v6", range_s={"start_s": 4, "end_s": 5.5})

        issue = one(end_card_hold(make_subject(ad(card(shot_id="s04"), own))))

        assert "holds 1.5 s in the version 'v6'" in issue.message


class TestNothingToHold:
    def test_a_piece_without_an_end_card_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: end_card_hold(make_subject())) == (
            "no overlay is an end card that sits on a shot of the piece"
        )
