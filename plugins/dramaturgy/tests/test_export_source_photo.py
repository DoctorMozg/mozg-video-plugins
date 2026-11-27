"""A source photo is the edit input of the plates that name it and a reference of no shot."""

from __future__ import annotations

import pytest
from dramakit.catalog import Catalog
from dramakit.package_assets import asset_graph, asset_subjects
from dramakit.place_setting import plates_of_place
from dramakit.profile_values import ReferenceCounts
from export_docs import Json, MakeSubject, adding, plan_of, problem_paths, request, with_profile
from issue_docs import paths
from look_docs import LOOKS, TOWN, look_plate

PHOTO_FILE = "photos/fisherman.jpg"
PHOTO_MARKER = f"@file:{PHOTO_FILE}"
TOWN_ID = str(TOWN["id"])


def photo(subject: str = "fisherman", *, kind: str = "source photo", name: str = "photo-1") -> Json:
    taken = {"photo-1": PHOTO_FILE}
    return {
        "id": name,
        "kind": kind,
        "subject_id": subject,
        "brief": "A photo of the fisherman in town clothes.",
        "source": "user",
        "file": taken.get(name, f"photos/{name}.jpg"),
    }


def from_photo(kind: str, subject: str = "fisherman") -> Json:
    """The photo and the town look plate drawn from it; shot s02 wears the look."""
    plate = look_plate(TOWN, depends_on=["photo-1"], priority=1)
    assets = adding("assets", photo(subject, kind=kind), plate)
    return {**LOOKS, **assets, "shots[1].looks": [TOWN_ID]}


def nine_pictures(catalog: Catalog) -> Catalog:
    counts = ReferenceCounts(images=9, videos=10, audios=10, files=50)
    return with_profile(catalog, "generators", reference_counts=counts)


def sent(make_subject: MakeSubject, edits: Json, request_id: str) -> list[str]:
    return list(request(plan_of(make_subject, edits), request_id)["input"].get("image_urls", []))


class TestAShotDoesNotSendThePhoto:
    @pytest.mark.parametrize("subject", ["fisherman", TOWN_ID])
    def test_a_source_photo_of_a_subject_goes_with_none_of_its_shots(
        self, make_subject: MakeSubject, subject: str
    ) -> None:
        edits = from_photo("source photo", subject)

        assert PHOTO_MARKER not in sent(make_subject, edits, "s02")
        assert PHOTO_MARKER not in sent(make_subject, edits, "s03")

    def test_a_photo_of_any_other_kind_still_goes_with_the_shots_of_its_subject(
        self, make_subject: MakeSubject
    ) -> None:
        edits = from_photo("character photo")

        assert PHOTO_MARKER in str(request(plan_of(make_subject, edits), "s03")["input"])

    def test_ten_photos_of_one_character_do_not_fill_the_references_of_a_shot(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        refused = ["shots[1]", "shots[2].continuity_from", "shots[2]"]
        kept = {"source photo": [], "character photo": refused}
        found = {}
        for kind in kept:
            photos = [photo(kind=kind, name=f"photo-{n}") for n in range(10)]
            edits = adding("assets", *photos)
            export = plan_of(make_subject, edits, catalog=nine_pictures(shipped_catalog))
            found[kind] = problem_paths(export)

        assert found == kept


class TestThePlateThatNamesIt:
    def test_the_plate_is_an_edit_of_the_photo(self, make_subject: MakeSubject) -> None:
        drawn = request(plan_of(make_subject, from_photo("source photo")), look_plate(TOWN)["id"])

        assert (drawn["endpoint"], drawn["input"]["image_urls"]) == (
            "fal-ai/nano-banana-pro/edit",
            [PHOTO_MARKER],
        )

    def test_the_plate_of_the_look_is_still_what_a_shot_wearing_it_sends(
        self, make_subject: MakeSubject
    ) -> None:
        edits = from_photo("source photo", TOWN_ID)

        assert sent(make_subject, edits, "s02") == [
            "@ref:harbour-plate",
            f"@ref:{look_plate(TOWN)['id']}",
        ]


class TestTheRulesAcceptIt:
    def test_the_asset_graph_accepts_a_photo_and_the_plate_that_starts_from_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert asset_graph(make_subject(from_photo("source photo"))) == []

    def test_a_photo_that_no_plate_starts_from_reaches_no_shot(
        self, make_subject: MakeSubject
    ) -> None:
        generated = {**photo(), "source": "generate", "file": None}
        subject = make_subject(adding("assets", generated))

        assert paths(asset_subjects(subject)) == ["assets[2].kind"]

    def test_a_photo_that_a_plate_starts_from_is_not_reported(
        self, make_subject: MakeSubject
    ) -> None:
        edits = from_photo("source photo")
        edits["assets"] = lambda old: [
            *old,
            {**photo(), "source": "generate", "file": None},
            look_plate(TOWN, depends_on=["photo-1"]),
        ]

        assert asset_subjects(make_subject({**LOOKS, **edits})) == []


class TestAPlaceDoesNotTakeItAsAPlate:
    def test_a_photo_that_names_a_place_is_no_plate_of_it(self, make_subject: MakeSubject) -> None:
        subject = make_subject(adding("assets", photo("harbour")))

        plates = plates_of_place(subject.package, "harbour")

        assert [each.id for each in plates] == ["harbour-plate"]


class TestAShotWithOnlyAPhotoOfItsSubject:
    @pytest.mark.parametrize(
        ("kind", "endpoint"),
        [
            ("place plate", "bytedance/seedance-2.5/reference-to-video"),
            ("source photo", "bytedance/seedance-2.5/text-to-video"),
        ],
    )
    def test_it_is_made_from_text_since_the_photo_is_sent_with_no_shot(
        self, make_subject: MakeSubject, kind: str, endpoint: str
    ) -> None:
        edits = {"assets[0].kind": kind, "assets[0].source": "user", "assets[0].file": "p.jpg"}

        assert request(plan_of(make_subject, edits), "s01")["endpoint"] == endpoint
