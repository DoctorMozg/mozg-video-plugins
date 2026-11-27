"""SHT-097: an ad that sells a product closes on a packshot of it alone, in every cut."""

from __future__ import annotations

from dramakit.plan_packshot import packshot
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example plays four shots, s01 to s04; its one prop, the boat, is in s03 and s04.
SOLD = {"props[0].product": True, "shots[3].characters": []}


def version(*shot_ids: str) -> dict[str, object]:
    return {
        "brief.versions": [{"id": "v6", "runtime_s": 6}],
        "versions": [{"id": "v6", "shots": [{"shot_id": each} for each in shot_ids]}],
    }


class TestAClosingPackshot:
    def test_the_last_shot_as_a_packshot_passes(self, make_subject: MakeSubject) -> None:
        assert packshot(make_subject({**SOLD, "shots[3].packshot": True})) == []

    def test_a_packshot_before_the_shot_with_the_card_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SOLD, "shots[2].packshot": True, "shots[2].characters": []}

        assert packshot(make_subject(edits)) == []

    def test_a_version_that_keeps_the_packshot_passes(self, make_subject: MakeSubject) -> None:
        edits = {**SOLD, "shots[3].packshot": True, **version("s01", "s04")}

        assert packshot(make_subject(edits)) == []


class TestAMissingPackshot:
    def test_an_ad_without_a_packshot_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(packshot(make_subject(SOLD)))

        assert (issue.path, "it has no packshot" in issue.message) == ("shots", True)

    def test_a_packshot_that_opens_the_piece_is_named_as_too_early(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SOLD, "shots[0].packshot": True, "shots[0].characters": []}

        assert "its packshot 's01' comes earlier" in one(packshot(make_subject(edits))).message

    def test_a_version_that_cuts_the_packshot_out_is_named(self, make_subject: MakeSubject) -> None:
        edits = {**SOLD, "shots[3].packshot": True, **version("s01", "s02")}

        assert paths(packshot(make_subject(edits))) == ["versions[0].shots"]

    def test_a_packshot_with_a_character_is_named(self, make_subject: MakeSubject) -> None:
        edits = {**SOLD, "shots[3].packshot": True, "shots[3].characters": ["fisherman"]}

        assert paths(packshot(make_subject(edits))) == ["shots[3].characters"]


class TestNoProduct:
    def test_a_piece_without_a_product_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: packshot(make_subject())) == "no prop is the product"
