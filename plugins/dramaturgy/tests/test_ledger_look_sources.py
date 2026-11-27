"""CHR-028: a look plate is drawn from the identity master, not from another picture."""

from __future__ import annotations

import pytest
from dramakit.check_ledger import EVALUATORS
from dramakit.check_run import Checker, CheckInputs
from dramakit.findings import FixKind, Issue, Severity
from dramakit.ledger_look_sources import look_sources
from dramakit.rules import RuleRegistry
from export_docs import Json, MakeSubject
from identity_docs import GARMENT, GENERATED_MASTER, PHOTO_MASTER, town_from_master, with_assets
from issue_docs import one, skipped
from look_docs import DRY, LOOKS, TOWN, look_plate

PHOTO_OF_TOWN: Json = {
    "id": "town-photo",
    "kind": "source photo",
    "subject_id": TOWN["id"],
    "source": "user",
    "file": "assets/in-the-suit.png",
}
TOWN_AT = "assets[{at}].depends_on[{place}]"


def judged(make_subject: MakeSubject, edits: Json) -> list[Issue]:
    return look_sources(make_subject({**LOOKS, **edits}))


class TestLooksDrawnFromTheMaster:
    @pytest.mark.parametrize("master", [PHOTO_MASTER, GENERATED_MASTER], ids=["photo", "drawn"])
    def test_the_master_alone_is_a_fair_start(
        self, make_subject: MakeSubject, master: Json
    ) -> None:
        assert judged(make_subject, town_from_master(master)) == []

    def test_the_master_and_a_garment_are_a_fair_start(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, town_from_master(PHOTO_MASTER, GARMENT)) == []

    def test_a_look_plate_made_from_the_sheet_of_the_character_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_assets(PHOTO_MASTER, look_plate(TOWN))

        assert judged(make_subject, edits) == []


class TestAnotherPictureOfThePerson:
    def test_a_given_photo_of_the_person_in_the_outfit_is_told_at_its_depends_on(
        self, make_subject: MakeSubject
    ) -> None:
        plate = look_plate(TOWN, depends_on=["fisherman-master", "town-photo"])
        edits = with_assets(PHOTO_MASTER, PHOTO_OF_TOWN, plate)

        issue = one(judged(make_subject, edits))

        assert issue.path == TOWN_AT.format(at=len(make_subject().package.assets) + 2, place=1)
        assert issue.message == (
            "The look plate 'fisherman-town-ref' starts from 'town-photo', a given picture of "
            "the person that is not the master, so its clothes come along, and the master is "
            "the picture that fixes this person's face."
        )
        assert issue.quote == ("fisherman-town-ref depends on town-photo (source photo)")
        assert issue.fix_kind is FixKind.CREATIVE

    def test_the_plate_of_another_look_is_told(self, make_subject: MakeSubject) -> None:
        dry = look_plate(DRY, depends_on=["fisherman-master"])
        town = look_plate(TOWN, depends_on=["fisherman-master", dry["id"]])
        edits = with_assets(PHOTO_MASTER, dry, town)

        issue = one(judged(make_subject, edits))

        assert "starts from 'fisherman-dry-ref', the plate of another look" in issue.message

    def test_a_character_with_no_master_is_not_read(self, make_subject: MakeSubject) -> None:
        edits = with_assets(PHOTO_OF_TOWN, look_plate(TOWN, depends_on=["town-photo"]))

        assert skipped(lambda: judged(make_subject, edits)) == (
            "no character names an identity master to draw its looks from"
        )


class TestTheShippedRule:
    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["ledger.look_sources"] is look_sources

    def test_a_look_drawn_from_a_photo_is_a_warning_of_the_bible(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        plate = look_plate(TOWN, depends_on=["fisherman-master", "town-photo"])
        subject = make_subject({**LOOKS, **with_assets(PHOTO_MASTER, PHOTO_OF_TOWN, plate)})
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"ledger"}))

        assert [(each.rule, each.severity) for each in run.findings if each.rule == "CHR-028"] == [
            ("CHR-028", Severity.WARNING)
        ]
