"""CHR-036: one product prop, with a plate drawn from the user's photo, shown by every packshot."""

from __future__ import annotations

from dramakit.findings import FixKind
from dramakit.package_product import product_prop
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The harbour example has one prop, the boat, which shots s03 and s04 show, and no plate of it.
HARBOUR_ASSETS: list[dict[str, object]] = [
    {
        "id": "harbour-plate",
        "kind": "location plate",
        "subject_id": "harbour",
        "brief": "the harbour at dawn",
        "source": "generate",
    },
    {
        "id": "fisherman-ref",
        "kind": "character reference",
        "subject_id": "fisherman",
        "brief": "the fisherman",
        "source": "generate",
        "depends_on": ["harbour-plate"],
    },
]
PHOTO: dict[str, object] = {
    "id": "boat-photo",
    "kind": "source photo",
    "subject_id": "boat",
    "source": "user",
    "file": "photos/boat.jpg",
}


def plate(**fields: object) -> dict[str, object]:
    return {
        "id": "boat-plate",
        "kind": "prop plate",
        "subject_id": "boat",
        "brief": "the boat",
        "source": "generate",
        **fields,
    }


def sold(*assets: dict[str, object], **edits: object) -> dict[str, object]:
    return {"props[0].product": True, "assets": [*HARBOUR_ASSETS, *assets], **edits}


class TestAProductThatHolds:
    def test_a_plate_drawn_from_the_photo_and_shown_by_the_packshot_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = sold(PHOTO, plate(depends_on=["boat-photo"]), **{"shots[3].packshot": True})

        assert product_prop(make_subject(edits)) == []

    def test_a_plate_without_a_photo_to_start_from_passes(self, make_subject: MakeSubject) -> None:
        assert product_prop(make_subject(sold(plate()))) == []


class TestAProductThatBreaks:
    def test_a_product_without_a_plate_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(product_prop(make_subject(sold())))

        assert (issue.path, issue.fix_kind) == ("assets", FixKind.CREATIVE)
        assert "The product 'boat' has no plate" in issue.message

    def test_a_plate_drawn_past_the_photo_is_named_at_its_parents(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(product_prop(make_subject(sold(PHOTO, plate()))))

        assert issue.path == "assets[3].depends_on"
        assert issue.suggested_fix == (
            "Name 'boat-photo' in depends_on of 'boat-plate', so the plate is an edit of the photo."
        )

    def test_a_second_product_is_named(self, make_subject: MakeSubject) -> None:
        net = {"id": "net", "name": "the net", "product": True}
        edits = sold(plate(), props=[{"id": "boat", "name": "the boat", "product": True}, net])

        assert paths(product_prop(make_subject(edits))) == ["props[1].product"]

    def test_a_packshot_that_leaves_the_product_out_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = sold(plate(), **{"shots[0].packshot": True})

        assert paths(product_prop(make_subject(edits))) == ["shots[0].props"]

    def test_a_packshot_without_a_product_is_named(self, make_subject: MakeSubject) -> None:
        issues = product_prop(make_subject({"shots[3].packshot": True}))

        assert paths(issues) == ["shots[3].packshot"]


class TestNoProduct:
    def test_a_piece_that_sells_nothing_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: product_prop(make_subject())) == (
            "no prop is the product and no shot is a packshot"
        )
