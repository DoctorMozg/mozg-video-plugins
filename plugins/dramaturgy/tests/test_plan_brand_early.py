"""TIM-022: an ad shows its product or brand by the family's second in every cut."""

from __future__ import annotations

from dramakit.plan_brand_early import brand_early
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example plays four shots of 4 s, s01 to s04; its one prop, the boat, is in s03 and
# s04, so as the product it first shows at 8 s.
SOLD = {"props[0].product": True}
BRAND = {"brief.brand": {"name": "Harbour Cafe", "logo": "brand/logo.png"}}


def logo(**fields: object) -> dict[str, object]:
    mark = {"brand": True, "position": "top_right", "size": 0.12}
    return {"id": "mark", "kind": "logo", "logo": mark, **fields}


def version(*shots: dict[str, object]) -> dict[str, object]:
    return {
        "brief.versions": [{"id": "v6", "runtime_s": 6}],
        "versions": [{"id": "v6", "shots": list(shots)}],
    }


class TestEarlyEnough:
    def test_a_product_in_the_first_shot_passes(self, make_subject: MakeSubject) -> None:
        edits = {**SOLD, "shots[0].props": ["boat"]}

        assert brand_early(make_subject(edits)) == []

    def test_a_brand_logo_over_the_second_shot_passes(self, make_subject: MakeSubject) -> None:
        edits = {**BRAND, "overlays": [logo(shot_id="s02")]}

        assert brand_early(make_subject(edits)) == []

    def test_a_version_that_opens_on_the_product_passes_though_the_master_is_late(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**SOLD, **version({"shot_id": "s04"}, {"shot_id": "s01"})}

        assert paths(brand_early(make_subject(edits))) == ["shots"]


class TestTooLate:
    def test_a_product_first_shown_at_eight_seconds_is_late(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(brand_early(make_subject(SOLD)))

        assert issue.message == (
            "In the master the product or the brand first shows at 8 s, after the first 5 s in "
            "which the family has an ad show what it sells."
        )

    def test_a_brand_that_never_shows_is_named(self, make_subject: MakeSubject) -> None:
        assert "never shows" in one(brand_early(make_subject(BRAND))).message

    def test_a_logo_late_in_a_kept_shot_counts_from_where_the_version_keeps_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **BRAND,
            "overlays": [logo(shot_id="s02", range_s={"start_s": 7, "end_s": 8})],
            **version({"shot_id": "s01"}, {"shot_id": "s02", "in_s": 1}),
        }

        issues = brand_early(make_subject(edits))

        assert paths(issues) == ["shots", "versions[0]"]
        assert ("at 7 s" in issues[0].message, "at 6 s" in issues[1].message) == (True, True)


class TestNothingSold:
    def test_a_piece_without_a_product_or_a_brand_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: brand_early(make_subject())) == (
            "the piece sells no product and the brief names no brand"
        )
