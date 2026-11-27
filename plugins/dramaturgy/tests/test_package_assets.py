"""CHR-013 and CHR-016: an asset points at what exists, and a picture made reaches a shot or opens
one.
"""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_assets import asset_graph, asset_subjects, making_order
from frame_docs import ON_FRAME, WITH_FRAME
from issue_docs import one, paths, skipped
from look_docs import LOOKS, TOWN, with_plate
from package_docs import Json, MakeSubject

NO_ASSET = "the package lists no asset"
NO_PLATE = "no asset of the package is to be generated"


def asset(name: str, *, depends_on: list[str] | None = None, source: str = "generate") -> Json:
    """A record of the asset list that shows nothing, for a test of the order alone."""
    return {
        "id": name,
        "kind": "photo",
        "brief": "x",
        "source": source,
        "depends_on": depends_on or [],
    }


def listing(*assets: Json) -> dict[str, object]:
    return {"assets": list(assets)}


class TestAssetsThatPointAtWhatExists:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_start_every_asset_from_assets_they_have(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert asset_graph(make_subject(base=base)) == []

    def test_a_package_with_no_asset_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: asset_graph(make_subject(BARE))) == NO_ASSET

    @pytest.mark.parametrize("shown", ["fisherman", "harbour", "boat", "narrator"])
    def test_an_asset_may_show_a_character_a_location_or_a_prop(
        self, make_subject: MakeSubject, shown: str
    ) -> None:
        assert asset_graph(make_subject({"assets[0].subject_id": shown})) == []

    def test_an_asset_may_show_a_look(self, make_subject: MakeSubject) -> None:
        assert asset_graph(make_subject({**LOOKS, **with_plate(TOWN)})) == []

    def test_a_look_the_character_does_not_list_is_no_subject(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters[0].looks": [], **with_plate(TOWN)})

        assert paths(asset_graph(subject)) == ["assets[2].subject_id"]

    def test_an_asset_that_shows_nothing_points_at_nothing(self, make_subject: MakeSubject) -> None:
        assert asset_graph(make_subject({"assets[0].subject_id": None})) == []


class TestADanglingReference:
    def test_a_subject_nobody_declared_is_a_finding_at_the_field(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_graph(make_subject({"assets[0].subject_id": "ghost"})))

        assert (issue.path, issue.message) == (
            "assets[0].subject_id",
            "Asset 'harbour-plate' shows 'ghost', "
            "which is no character, look, location or prop of the package.",
        )

    def test_the_quote_of_a_subject_gives_the_lists_it_could_come_from(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_graph(make_subject({"assets[0].subject_id": "ghost"})))

        assert issue.quote == (
            "assets[0].subject_id is 'ghost'; the ids in characters[].id, locations[].id, "
            "props[].id and characters[].looks[].id are 'fisherman', 'narrator', 'harbour', 'boat'"
        )

    def test_the_quote_lists_the_looks_after_the_props(self, make_subject: MakeSubject) -> None:
        issue = one(asset_graph(make_subject({**LOOKS, "assets[0].subject_id": "ghost"})))

        assert issue.quote == (
            "assets[0].subject_id is 'ghost'; the ids in characters[].id, locations[].id, "
            "props[].id and characters[].looks[].id are 'fisherman', 'narrator', 'harbour', "
            "'boat', 'fisherman-dry', 'fisherman-town'"
        )

    def test_the_id_of_a_shot_is_no_subject(self, make_subject: MakeSubject) -> None:
        assert paths(asset_graph(make_subject({"assets[0].subject_id": "s01"}))) == [
            "assets[0].subject_id"
        ]

    def test_an_asset_that_starts_from_an_asset_nobody_listed_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[1].depends_on": ["harbour-plate", "ghost"]})

        issue = one(asset_graph(subject))

        assert (issue.path, issue.message) == (
            "assets[1].depends_on[1]",
            "Asset 'fisherman-ref' depends on the asset 'ghost', which the package does not have.",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(asset_graph(make_subject({"assets[0].subject_id": "ghost"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name an id the package has, or add a record with the id 'ghost'.",
        )

    def test_both_faults_of_one_asset_are_reported_subject_after_parent(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[1].depends_on": ["ghost"], "assets[1].subject_id": "none"})

        assert paths(asset_graph(subject)) == ["assets[1].depends_on[0]", "assets[1].subject_id"]

    def test_the_parent_that_is_not_generated_but_supplied_is_an_asset_all_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"assets": lambda old: [{**old[0], "source": "user", "file": "a.png"}, old[1]]}
        )

        assert asset_graph(subject) == []


class TestAssetsThatWaitForOneAnother:
    def test_an_asset_that_starts_from_itself_waits_for_itself(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BARE | listing(asset("a", depends_on=["a"])))

        issue = one(asset_graph(subject))

        assert (issue.path, issue.message) == (
            "assets[0].depends_on",
            "The asset 'a' waits for itself, so it can never be made.",
        )

    def test_an_asset_that_starts_from_one_that_waits_for_itself_waits_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].depends_on": ["harbour-plate"]})

        assert paths(asset_graph(subject)) == ["assets[0].depends_on", "assets[1].depends_on"]

    def test_two_assets_that_start_from_each_other_are_both_findings(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].depends_on": ["fisherman-ref"]})

        issues = asset_graph(subject)

        assert paths(issues) == ["assets[0].depends_on", "assets[1].depends_on"]
        assert {issue.message for issue in issues} == {
            "The assets 'harbour-plate', 'fisherman-ref' wait for one another, "
            "so none of them can be made first."
        }

    def test_the_quote_gives_the_parents_of_the_asset_and_the_assets_in_the_circle(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets[0].depends_on": ["fisherman-ref"]})

        assert asset_graph(subject)[0].quote == (
            "assets[0].depends_on is 'fisherman-ref'; 'harbour-plate', 'fisherman-ref' each wait, "
            "directly or through the assets between, for another of them"
        )

    def test_an_asset_that_starts_from_the_circle_waits_with_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            BARE
            | listing(
                asset("a", depends_on=["b"]),
                asset("b", depends_on=["a"]),
                asset("c", depends_on=["a"]),
                asset("d"),
            )
        )

        assert paths(asset_graph(subject)) == [
            "assets[0].depends_on",
            "assets[1].depends_on",
            "assets[2].depends_on",
        ]

    def test_the_fix_names_what_to_take_out(self, make_subject: MakeSubject) -> None:
        subject = make_subject(BARE | listing(asset("a", depends_on=["a"])))

        issue = one(asset_graph(subject))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Take a depends_on out of the circle, so that every asset follows the assets it "
            "starts from.",
        )

    def test_a_long_circle_is_named_up_to_eight_assets(self, make_subject: MakeSubject) -> None:
        ring = [asset(f"p{n}", depends_on=[f"p{(n + 1) % 11}"]) for n in range(11)]

        message = asset_graph(make_subject(BARE | listing(*ring)))[0].message

        assert message.endswith(
            "'p7' and 3 more wait for one another, so none of them can be made first."
        )

    def test_a_child_listed_before_its_parent_is_made_after_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"assets": lambda old: [old[1], old[0]]})

        assert asset_graph(subject) == []

    def test_a_parent_that_is_supplied_counts_as_made(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            BARE
            | listing(
                asset("photo", depends_on=["child"], source="user"),
                asset("child", depends_on=["photo"]),
            )
        )

        assert asset_graph(subject) == []

    def test_a_supplied_asset_is_not_waited_for_even_in_a_circle(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            BARE
            | listing(
                asset("one", depends_on=["two"], source="user"),
                asset("two", depends_on=["one"], source="library"),
            )
        )

        assert asset_graph(subject) == []


class TestTheMakingOrder:
    @staticmethod
    def order_of(make_subject: MakeSubject, *assets: Json) -> tuple[list[int], list[int]]:
        return making_order(make_subject(BARE | listing(*assets)).package.assets)

    def test_a_chain_is_made_from_its_root_and_the_rest_in_package_order(
        self, make_subject: MakeSubject
    ) -> None:
        made = self.order_of(
            make_subject,
            asset("leaf", depends_on=["mid"]),
            asset("mid", depends_on=["root"]),
            asset("other"),
            asset("root"),
        )

        assert made == ([2, 3, 1, 0], [])

    def test_a_supplied_asset_is_left_out_of_the_order(self, make_subject: MakeSubject) -> None:
        made = self.order_of(make_subject, asset("photo", source="user"), asset("plate"))

        assert made == ([1], [])

    def test_assets_that_wait_for_one_another_are_the_second_part(
        self, make_subject: MakeSubject
    ) -> None:
        made = self.order_of(
            make_subject, asset("free"), asset("a", depends_on=["b"]), asset("b", depends_on=["a"])
        )

        assert made == ([0], [1, 2])

    def test_no_asset_is_no_order(self, make_subject: MakeSubject) -> None:
        assert making_order(make_subject(BARE).package.assets) == ([], [])


class TestAPictureThatReachesNoShot:
    def test_the_harbour_example_shows_a_subject_in_each_plate(
        self, make_subject: MakeSubject
    ) -> None:
        assert asset_subjects(make_subject()) == []

    def test_the_kitchen_example_generates_nothing_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: asset_subjects(make_subject(base="kitchen"))) == NO_PLATE

    def test_a_package_with_no_asset_is_skipped_too(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: asset_subjects(make_subject(BARE))) == NO_PLATE

    def test_a_plate_that_shows_nothing_and_starts_nothing_is_a_finding(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_subjects(make_subject({"assets[1].subject_id": None})))

        assert (issue.path, issue.message) == (
            "assets[1].subject_id",
            "Asset 'fisherman-ref' is to be generated and shows no character, look, location or "
            "prop, and no asset starts from it, so no shot is sent its picture.",
        )

    def test_the_quote_and_the_fix_say_what_decides_it(self, make_subject: MakeSubject) -> None:
        issue = one(asset_subjects(make_subject({"assets[1].subject_id": None})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[1].subject_id is not set and no assets[].depends_on lists 'fisherman-ref'; "
            "a shot is sent the assets of the subjects it shows",
            FixKind.CREATIVE,
            "Set subject_id to the character, look, location or prop the picture shows, or take "
            "the asset out.",
        )

    def test_a_plate_of_a_look_shows_a_subject(self, make_subject: MakeSubject) -> None:
        assert asset_subjects(make_subject({**LOOKS, **with_plate(TOWN)})) == []

    def test_a_plate_of_a_look_nobody_lists_is_left_to_the_graph_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"characters[0].looks": [], **with_plate(TOWN)})

        assert asset_subjects(subject) == []

    def test_a_frame_that_a_shot_opens_on_needs_no_subject(self, make_subject: MakeSubject) -> None:
        assert asset_subjects(make_subject(ON_FRAME)) == []

    def test_a_frame_that_no_shot_opens_on_is_paid_for_and_never_used(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(asset_subjects(make_subject(WITH_FRAME)))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "assets[2]",
            "The first frame 'frame-1' is to be generated and no shot opens on it, so its picture "
            "is paid for and never used.",
            "Name the frame in first_frame of the shot it opens, or take the asset out.",
        )

    def test_a_plate_that_other_plates_start_from_needs_no_subject(
        self, make_subject: MakeSubject
    ) -> None:
        assert asset_subjects(make_subject({"assets[0].subject_id": None})) == []

    def test_a_supplied_asset_with_no_subject_is_not_a_plate_that_is_paid_for(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BARE | listing(asset("photo", source="user"), asset("plate")))

        assert paths(asset_subjects(subject)) == ["assets[1].subject_id"]

    def test_every_such_plate_is_a_finding_in_list_order(self, make_subject: MakeSubject) -> None:
        subject = make_subject(BARE | listing(asset("a"), asset("b"), asset("c")))

        assert paths(asset_subjects(subject)) == [
            "assets[0].subject_id",
            "assets[1].subject_id",
            "assets[2].subject_id",
        ]
