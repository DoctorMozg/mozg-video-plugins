"""SHT-056: a shot that opens on a first frame names a drawn asset of that kind or the end of a
generated take before it, goes to a generator whose request takes a first frame, continues from no
shot before it and names no subject.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.package_first_frame import first_frame
from export_docs import LIP_SYNC
from fixtures_package import MakeSubject
from frame_docs import FRAME_ASSET, ON_FRAME, WITH_FRAME
from insert_docs import insert_of, with_inserts
from issue_docs import one, paths, skipped

# Shot s02 of harbour-morning opens where the take of s01, the shot before it in scene sc1, ends.
ON_TAKE_END = {"shots[1].first_frame_source": "take_end"}
# Shot s03 opens on the end of a take and joins by a cut; it is the first shot of scene sc2.
S03_ON_TAKE_END = {"shots[2].first_frame_source": "take_end", "shots[2].transition": "cut"}
NO_TAKE_FIX = (
    "Name a generated shot that plays before it in continuity_from, or take first_frame_source "
    "out of the shot."
)


def judged(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    catalog: Catalog | None = None,
) -> list[Issue]:
    return first_frame(make_subject(edits, catalog=catalog))


@pytest.fixture
def without_frame_field(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator whose request has no first frame field."""
    generator = next(
        each for each in shipped_catalog.profiles.generators if each.name == "seedance-2.5"
    )
    return with_generator(
        shipped_catalog, request=replace(generator.request, first_frame=None, last_frame=None)
    )


class TestAShotOnAFrame:
    def test_a_shot_that_names_a_frame_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, ON_FRAME) == []

    def test_the_kind_is_read_whatever_its_case_and_spacing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets": lambda old: [*old, {**FRAME_ASSET, "kind": " First   FRAME "}]}

        assert judged(make_subject, {**edits, "shots[1].first_frame": "frame-1"}) == []

    def test_one_frame_may_open_two_shots(self, make_subject: MakeSubject) -> None:
        edits = {**ON_FRAME, "shots[3].first_frame": "frame-1"}

        assert judged(make_subject, edits) == []

    def test_a_cut_into_the_shot_holds_even_when_it_names_the_shot_before(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].continuity_from": "s01"}

        assert judged(make_subject, edits) == []

    def test_an_insert_may_open_on_a_frame(self, make_subject: MakeSubject) -> None:
        edits = {**WITH_FRAME, **with_inserts(insert_of("s02", 1, first_frame="frame-1"))}

        assert judged(make_subject, edits) == []

    def test_a_package_with_no_such_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, WITH_FRAME))

        assert reason == "no generated shot of the package opens on a first frame"


class TestAShotOnTheEndOfATake:
    def test_a_shot_after_a_generated_shot_of_its_scene_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, ON_TAKE_END) == []

    def test_a_source_named_in_another_scene_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, S03_ON_TAKE_END) == []

    def test_a_title_between_is_passed_over_for_the_generated_shot_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **S03_ON_TAKE_END,
            "shots[1].origin": "title",
            "shots[2].scene_id": "sc1",
            "shots[2].continuity_from": None,
        }

        assert judged(make_subject, edits) == []

    def test_an_insert_opens_on_the_take_before_it_in_its_scene(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_inserts(insert_of("s02", 1, first_frame_source="take_end"))

        assert judged(make_subject, edits) == []

    def test_the_first_shot_of_a_scene_with_no_source_named_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {"shots[0].first_frame_source": "take_end"}))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "shots[0].first_frame_source",
            "Shot s01 opens on the end of a take, and no generated shot plays before it in "
            "scene 'sc1'.",
            FixKind.CREATIVE,
        )
        assert issue.quote == (
            "shots[0].first_frame_source is 'take_end', shots[0].continuity_from is absent and "
            "no generated shot of scene 'sc1' plays before it on the main line"
        )

    def test_a_generated_shot_of_another_scene_is_no_source_unless_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**S03_ON_TAKE_END, "shots[2].continuity_from": None}

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message) == (
            "shots[2].first_frame_source",
            "Shot s03 opens on the end of a take, and no generated shot plays before it in "
            "scene 'sc2'.",
        )

    def test_an_insert_before_it_is_no_source_since_it_is_off_the_main_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[0].origin": "title",
            **with_inserts(insert_of("s01", 0, origin="generated")),
            "shots[2].first_frame_source": "take_end",
        }

        assert paths(judged(make_subject, edits)) == ["shots[2].first_frame_source"]

    def test_a_named_source_that_has_no_generated_take_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_TAKE_END, "shots[0].origin": "title", "shots[1].continuity_from": "s01"}

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].first_frame_source",
            "Shot s02 opens on the end of the take of 's01', a title shot, which has no "
            "generated take.",
            NO_TAKE_FIX,
        )
        assert issue.quote.endswith(
            "shots[1].continuity_from is 's01' and shots[0].origin is title"
        )

    @pytest.mark.parametrize("named", ["s04", "s02"], ids=["later shot", "itself"])
    def test_a_named_source_that_does_not_play_before_it_is_found(
        self, make_subject: MakeSubject, named: str
    ) -> None:
        issue = one(judged(make_subject, {**ON_TAKE_END, "shots[1].continuity_from": named}))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].first_frame_source",
            f"Shot s02 opens on the end of the take of '{named}', which does not play before it.",
            NO_TAKE_FIX,
        )

    def test_a_source_that_is_no_shot_is_left_to_the_check_of_ids(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, {**ON_TAKE_END, "shots[1].continuity_from": "s09"}) == []

    def test_a_title_on_the_end_of_a_take_is_left_to_the_schema(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[0].origin": "title", "shots[0].first_frame_source": "take_end"}

        reason = skipped(lambda: judged(make_subject, edits))

        assert reason == "no generated shot of the package opens on a first frame"


class TestTheAsset:
    def test_a_name_that_is_no_asset_is_found(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, {"shots[1].first_frame": "frame-9"}))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "shots[1].first_frame",
            "Shot s02 opens on the first frame 'frame-9', which is no asset of the package.",
            FixKind.CREATIVE,
        )

    def test_an_asset_of_another_kind_is_found(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, {"shots[1].first_frame": "harbour-plate"}))

        assert (issue.path, issue.message) == (
            "shots[1].first_frame",
            "Shot s02 opens on 'harbour-plate', which is an asset of kind 'location plate', "
            "not a 'first frame'.",
        )

    def test_every_shot_with_a_wrong_name_is_found_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[3].first_frame": "nope", "shots[0].first_frame": "harbour-plate"}

        assert paths(judged(make_subject, edits)) == [
            "shots[0].first_frame",
            "shots[3].first_frame",
        ]

    def test_a_frame_that_names_a_subject_is_found_once_at_the_field(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "assets": lambda old: [*old, {**FRAME_ASSET, "subject_id": "fisherman"}],
            "shots[1].first_frame": "frame-1",
            "shots[3].first_frame": "frame-1",
        }

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "assets[2].subject_id",
            "The first frame 'frame-1' names the subject 'fisherman', so the checks of plates "
            "would count the frame as a plate of it.",
            FixKind.MECHANICAL,
        )


class TestTheGenerator:
    def test_a_profile_with_no_first_frame_field_is_found(
        self, make_subject: MakeSubject, without_frame_field: Catalog
    ) -> None:
        issue = one(judged(make_subject, ON_FRAME, catalog=without_frame_field))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].first_frame",
            "Shot s02 opens on a first frame, and seedance-2.5 takes no first frame in a request.",
            "Choose a generator profile whose image-to-video endpoint takes a first frame, or "
            "take first_frame out of the shot.",
        )

    def test_a_shot_on_the_end_of_a_take_is_held_to_the_same_field(
        self, make_subject: MakeSubject, without_frame_field: Catalog
    ) -> None:
        issue = one(judged(make_subject, ON_TAKE_END, catalog=without_frame_field))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].first_frame_source",
            "Shot s02 opens on the end of a take, and seedance-2.5 takes no first frame in a "
            "request.",
            "Choose a generator profile whose image-to-video endpoint takes a first frame, or "
            "take first_frame_source out of the shot.",
        )

    def test_both_shipped_generators_take_a_first_frame(self, make_subject: MakeSubject) -> None:
        for name in ("seedance-2.5@1", "h3-max@1"):
            assert judged(make_subject, {**ON_FRAME, "brief.generator_profile": name}) == []

    def test_a_brief_that_names_no_generator_is_still_held_to_its_assets(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.generator_profile": None, "shots[1].first_frame": "frame-9"}

        assert paths(judged(make_subject, edits)) == ["shots[1].first_frame"]


class TestAContinuation:
    def test_a_continuous_shot_cannot_open_on_a_frame(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, {**WITH_FRAME, "shots[2].first_frame": "frame-1"}))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "shots[2].transition",
            "Shot s03 opens on a first frame and also continues the shot before it (s02); a "
            "request has one picture to start from.",
            FixKind.CREATIVE,
        )

    def test_a_continuous_shot_cannot_open_on_the_end_of_a_take(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {"shots[2].first_frame_source": "take_end"}))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[2].transition",
            "Shot s03 opens on the end of a take and also continues the shot before it (s02); a "
            "request has one picture to start from.",
            "Set transition to 'cut' so that the frame opens the take, or take first_frame_source "
            "out of the shot to continue the clip before it.",
        )

    def test_a_continuation_with_no_source_named_is_still_found(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].transition": "continuous"}

        assert paths(judged(make_subject, edits)) == ["shots[1].transition"]


class TestAVoiceOnAFrame:
    def test_a_voice_sent_as_a_reference_has_no_place_in_a_request_on_a_frame(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {**ON_FRAME, **LIP_SYNC}))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].audio_content",
            "Shot s02 opens on a first frame and lip-syncs a voice, and seedance-2.5 takes the "
            "voice as a reference, which a request that opens on a first frame does not send.",
            "Take first_frame out of the shot so that the voice goes with the plates, or choose a "
            "generator profile that takes a voice as target audio (h3-max@1, h3@1).",
        )

    def test_a_voice_sent_as_target_audio_is_carried_by_the_request(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, **LIP_SYNC, "brief.generator_profile": "h3-max@1"}

        assert judged(make_subject, edits) == []

    def test_a_shot_on_the_end_of_a_take_sends_no_voice_as_a_reference_either(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {**ON_TAKE_END, **LIP_SYNC}))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].audio_content",
            "Shot s02 opens on the end of a take and lip-syncs a voice, and seedance-2.5 takes the "
            "voice as a reference, which a request that opens on a first frame does not send.",
            "Take first_frame_source out of the shot so that the voice goes with the plates, or "
            "choose a generator profile that takes a voice as target audio (h3-max@1, h3@1).",
        )
