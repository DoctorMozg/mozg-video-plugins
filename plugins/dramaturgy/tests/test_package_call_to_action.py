"""PKG-021: an end card shows the brief's call to action; one closes the master and each cut."""

from __future__ import annotations

from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.package_call_to_action import call_to_action
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from stage_docs import MakeDocument, cut, subject_at

ACTION = {"text": "Book a table tonight", "link": "harbourcafe.example"}


def card(card_id: str, shot_id: str = "s04", **fields: object) -> dict[str, object]:
    return {"id": card_id, "kind": "end_card", "shot_id": shot_id, "rendered_in": "post", **fields}


def ad(*cards: dict[str, object], **edits: object) -> dict[str, object]:
    """The harbour example as an ad with a call to action, a 6 s version and these end cards."""
    return {
        "brief.call_to_action": ACTION,
        "brief.versions": [{"id": "v6", "runtime_s": 6}],
        "versions": [{"id": "v6", "shots": [{"shot_id": "s01"}, {"shot_id": "s04"}]}],
        "overlays": list(cards),
        **edits,
    }


class TestAnAdThatClosesOnItsCard:
    def test_one_card_of_the_master_on_a_shot_the_version_keeps_closes_both(
        self, make_subject: MakeSubject
    ) -> None:
        assert call_to_action(make_subject(ad(card("end")))) == []

    def test_a_version_may_close_on_a_card_of_its_own(self, make_subject: MakeSubject) -> None:
        edits = ad(card("end"), card("end-v6", "s01", version="v6"))
        edits["versions"] = [{"id": "v6", "shots": [{"shot_id": "s01"}]}]

        assert call_to_action(make_subject(edits)) == []


class TestAMissingOrExtraCard:
    def test_an_action_without_a_master_card_names_the_overlays(
        self, make_subject: MakeSubject
    ) -> None:
        issues = call_to_action(make_subject(ad(card("end-v6", version="v6"))))

        assert paths(issues) == ["overlays"]
        assert issues[0].fix_kind is FixKind.CREATIVE

    def test_a_second_master_card_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(call_to_action(make_subject(ad(card("end"), card("again", "s01")))))

        assert (issue.path, issue.message) == (
            "overlays[1]",
            "The master has 2 end cards, and one closes a cut.",
        )

    def test_a_version_that_keeps_no_carded_shot_and_has_no_card_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(card("end"))
        edits["versions"] = [{"id": "v6", "shots": [{"shot_id": "s01"}, {"shot_id": "s02"}]}]

        issue = one(call_to_action(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "versions[0]",
            "The version 'v6' ends on no end card.",
        )

    def test_a_version_with_its_own_card_and_the_masters_has_two(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(call_to_action(make_subject(ad(card("end"), card("own", version="v6")))))

        assert (issue.path, issue.message) == (
            "versions[0]",
            "The version 'v6' shows 2 end cards, and one closes a cut.",
        )

    def test_a_card_of_a_version_the_brief_does_not_ask_for_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        issues = call_to_action(make_subject(ad(card("end"), card("x", version="v15"))))

        assert paths(issues) == ["overlays[1].version"]


class TestNoCallToAction:
    def test_a_card_without_an_action_in_the_brief_is_refused(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(call_to_action(make_subject({"overlays": [card("end")]})))

        assert issue.path == "overlays[0]"
        assert "never write a call to action" in (issue.suggested_fix or "")

    def test_a_piece_with_neither_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: call_to_action(make_subject())) == (
            "the brief gives no call to action, and no overlay is an end card"
        )

    def test_before_the_overlays_are_written_the_check_says_so(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = subject_at(cut(make_document(ad()), "shots"), "shots", shipped_catalog)

        assert "overlays is not written yet" in skipped(lambda: call_to_action(subject))
