"""SHT-030: every id that a scene or a shot names is one the package defines."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_shot_references import shot_references
from issue_docs import one, paths, skipped
from look_docs import LOOKS
from package_docs import Json, MakeSubject

NOTHING = "the package lists no scene and no shot"

# Each edit makes one scene or shot name an id the example does not define: edits, path, message.
DANGLING = [
    pytest.param(
        {"scenes[0].beat_ids": ["b1", "b9"]},
        "scenes[0].beat_ids[1]",
        "Scene 'sc1' lists the beat 'b9', which the package does not have.",
        id="a beat of a scene",
    ),
    pytest.param(
        {"scenes[1].location_id": "marina"},
        "scenes[1].location_id",
        "Scene 'sc2' is set in the location 'marina', which the package does not have.",
        id="a location of a scene",
    ),
    pytest.param(
        {"shots[1].scene_id": "sc9"},
        "shots[1].scene_id",
        "Shot 's02' belongs to the scene 'sc9', which the package does not have.",
        id="the scene of a shot",
    ),
    pytest.param(
        {"shots[1].beat_id": "b7"},
        "shots[1].beat_id",
        "Shot 's02' serves the beat 'b7', which the package does not have.",
        id="the beat of a shot",
    ),
    pytest.param(
        {"shots[0].props": ["anchor"]},
        "shots[0].props[0]",
        "Shot 's01' shows the prop 'anchor', which the package does not have.",
        id="a prop of a shot",
    ),
    pytest.param(
        {"shots[1].looks": ["fisherman-black"]},
        "shots[1].looks[0]",
        "Shot 's02' puts a character in the look 'fisherman-black', "
        "which the package does not have.",
        id="a look of a shot",
    ),
    pytest.param(
        {"shots[1].looks": ["fisherman"]},
        "shots[1].looks[0]",
        "Shot 's02' puts a character in the look 'fisherman', which the package does not have.",
        id="the id of a character where a look belongs",
    ),
    pytest.param(
        {"shots[2].continuity_from": "s99"},
        "shots[2].continuity_from",
        "Shot 's03' continues from the shot 's99', which the package does not have.",
        id="the shot a shot continues from",
    ),
    pytest.param(
        {"shots[1].staging.subjects[0].id": "cat"},
        "shots[1].staging.subjects[0].id",
        "Shot 's02' stages 'cat', which is not one of its characters or props.",
        id="a staged subject nobody knows",
    ),
    pytest.param(
        {"shots[1].staging.subjects[0].id": "boat"},
        "shots[1].staging.subjects[0].id",
        "Shot 's02' stages 'boat', which is not one of its characters or props.",
        id="a staged prop the shot does not show",
    ),
    pytest.param(
        {"shots[2].tracked": [{"id": "anchor", "state": "condition", "level": 0}]},
        "shots[2].tracked[0].id",
        "Shot 's03' tracks the state of 'anchor', "
        "which is no character, prop or location of the package.",
        id="a tracked state of nobody",
    ),
    pytest.param(
        {"shots[1].place_view": "fisherman-ref"},
        "shots[1].place_view",
        "Shot 's02' is staged from the view 'fisherman-ref', "
        "which is no view of a place in the package.",
        id="a place view that is a plate of someone else",
    ),
    pytest.param(
        {"shots[1].scene_id": "s01"},
        "shots[1].scene_id",
        "Shot 's02' belongs to the scene 's01', which the package does not have.",
        id="the id of a shot where a scene belongs",
    ),
]


class TestAPlanWithSoundReferences:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_name_only_ids_they_define(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert shot_references(make_subject(base=base)) == []

    def test_a_package_with_no_scene_and_no_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: shot_references(make_subject(BARE))) == NOTHING

    def test_a_shot_may_continue_from_itself_or_from_a_shot_that_plays_later(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"shots[0].continuity_from": "s04", "shots[1].continuity_from": "s02"}
        )

        assert shot_references(subject) == []

    def test_a_staged_character_that_the_shot_lists_is_known_to_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].staging.subjects[0].id": "fisherman"})

        assert shot_references(subject) == []

    def test_a_tracked_location_is_a_known_subject(self, make_subject: MakeSubject) -> None:
        tracked = [{"id": "harbour", "state": "condition", "level": 0}]

        assert shot_references(make_subject({"shots[2].tracked": tracked})) == []

    def test_a_tracked_character_is_a_known_subject(self, make_subject: MakeSubject) -> None:
        tracked = [{"id": "fisherman", "state": "health", "level": 3}]

        assert shot_references(make_subject({"shots[1].tracked": tracked})) == []

    def test_a_look_of_a_character_is_known_to_a_shot(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**LOOKS, "shots[1].looks": ["fisherman-dry", "fisherman-town"]})

        assert shot_references(subject) == []

    def test_a_look_whose_wearer_the_shot_does_not_place_is_left_to_the_looks_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, "shots[0].looks": ["fisherman-town"]})

        assert shot_references(subject) == []

    def test_a_clip_the_inventory_lists_is_known(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].clip_id": "A001_C003"}, base="kitchen")

        assert shot_references(subject) == []

    def test_the_characters_of_a_shot_are_left_to_the_cast_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_references(make_subject({"shots[0].characters": ["stranger"]})) == []

    def test_the_location_of_a_beat_is_left_to_the_bible_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_references(make_subject({"script.beats[0].location_id": "marina"})) == []

    def test_the_line_a_shot_plays_is_left_to_the_package_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_references(make_subject({"shots[2].speech_ref": "narration_s09"})) == []

    def test_a_shot_that_names_no_beat_names_nothing_that_is_missing(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_references(make_subject({"shots[1].beat_id": None})) == []

    def test_a_plan_with_scenes_only_is_checked(self, make_subject: MakeSubject) -> None:
        assert shot_references(make_subject({"shots": []})) == []


BOAT_STAGED = "shots[2].staging.subjects[1]"


class TestAFaceOnAProp:
    def test_a_face_on_a_staged_character_is_no_fault(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].staging.subjects[0].face": "out_of_frame"})

        assert shot_references(subject) == []

    def test_a_prop_staged_without_a_face_is_no_fault(self, make_subject: MakeSubject) -> None:
        assert shot_references(make_subject()) == []

    @pytest.mark.parametrize("face", ["out_of_frame", "hidden"])
    def test_a_face_on_a_staged_prop_is_a_finding_at_the_face(
        self, make_subject: MakeSubject, face: str
    ) -> None:
        issue = one(shot_references(make_subject({f"{BOAT_STAGED}.face": face})))

        assert (issue.path, issue.message) == (
            f"{BOAT_STAGED}.face",
            "Shot 's03' stages the prop 'boat' with a face, and a prop has none.",
        )

    def test_the_quote_gives_the_ruling_and_the_list_that_makes_the_subject_a_prop(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({f"{BOAT_STAGED}.face": "hidden"})))

        assert (
            issue.quote
            == "shots[2].staging.subjects[1].face is 'hidden' on 'boat', which shots[2].props lists"
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(shot_references(make_subject({f"{BOAT_STAGED}.face": "hidden"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Leave the face out of the prop, or stage the character whose face the picture "
            "keeps from view.",
        )

    def test_a_staged_subject_the_shot_does_not_list_is_told_once_by_its_id(
        self, make_subject: MakeSubject
    ) -> None:
        # s02 lists no prop, so the boat is unknown to it and its face is not a second fault.
        subject = make_subject(
            {
                "shots[1].staging.subjects[0].id": "boat",
                "shots[1].staging.subjects[0].face": "hidden",
            }
        )

        assert paths(shot_references(subject)) == ["shots[1].staging.subjects[0].id"]

    def test_every_prop_with_a_face_is_a_finding_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[2].staging.subjects[1].face": "hidden",
                "shots[3].staging.subjects[0].face": "out_of_frame",
            }
        )

        assert paths(shot_references(subject)) == [
            "shots[2].staging.subjects[1].face",
            "shots[3].staging.subjects[0].face",
        ]

    def test_a_dangling_reference_and_a_faced_prop_are_both_told(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"{BOAT_STAGED}.face": "hidden", "shots[1].scene_id": "sc9"})

        assert paths(shot_references(subject)) == ["shots[1].scene_id", f"{BOAT_STAGED}.face"]


class TestTheEyesOfAStagedSubject:
    FISHERMAN = "shots[2].staging.subjects[0]"

    def test_a_gaze_at_a_subject_of_the_shot_is_no_fault(self, make_subject: MakeSubject) -> None:
        assert shot_references(make_subject({f"{self.FISHERMAN}.looks_at": "boat"})) == []

    def test_a_gaze_at_something_the_shot_does_not_list_is_a_dangling_reference(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({f"{self.FISHERMAN}.looks_at": "gull"})))

        assert (issue.path, issue.message) == (
            f"{self.FISHERMAN}.looks_at",
            "In shot 's03', 'fisherman' looks at 'gull', which is not one of its characters or "
            "props.",
        )

    @pytest.mark.parametrize(
        ("field", "value", "said"),
        [("eyes", "off_lens", "eyes"), ("looks_at", "fisherman", "a gaze")],
    )
    def test_eyes_on_a_staged_prop_are_a_finding_at_the_field(
        self, make_subject: MakeSubject, field: str, value: str, said: str
    ) -> None:
        issue = one(shot_references(make_subject({f"{BOAT_STAGED}.{field}": value})))

        assert (issue.path, issue.message, issue.fix_kind) == (
            f"{BOAT_STAGED}.{field}",
            f"Shot 's03' stages the prop 'boat' with {said}, and a prop has none.",
            FixKind.CREATIVE,
        )


class TestADanglingReference:
    @pytest.mark.parametrize(("edits", "path", "message"), DANGLING)
    def test_it_is_a_finding_at_the_field_that_names_the_id(
        self, make_subject: MakeSubject, edits: Json, path: str, message: str
    ) -> None:
        issue = one(shot_references(make_subject(edits)))

        assert (issue.path, issue.message) == (path, message)

    def test_a_clip_the_inventory_lacks_is_a_finding(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[0].clip_id": "A001_C099"}, base="kitchen")

        issue = one(shot_references(subject))

        assert (issue.path, issue.message) == (
            "shots[0].clip_id",
            "Shot 'f01' cuts the clip 'A001_C099', which the package does not have.",
        )

    def test_the_quote_gives_the_field_and_the_ids_that_would_have_been_right(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({"shots[1].scene_id": "sc9"})))

        assert issue.quote == "shots[1].scene_id is 'sc9'; the ids in scenes[].id are 'sc1', 'sc2'"

    def test_the_quote_of_a_staged_subject_names_what_the_shot_lists(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({"shots[1].staging.subjects[0].id": "cat"})))

        assert issue.quote == (
            "shots[1].staging.subjects[0].id is 'cat'; "
            "the ids in shots[1].characters and shots[1].props are 'fisherman'"
        )

    def test_the_quote_of_a_look_gives_the_looks_the_characters_have(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({**LOOKS, "shots[1].looks": ["ghost"]})))

        assert issue.quote == (
            "shots[1].looks[0] is 'ghost'; "
            "the ids in characters[].looks[].id are 'fisherman-dry', 'fisherman-town'"
        )

    def test_a_package_whose_characters_have_no_look_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({"shots[1].looks": ["ghost"]})))

        assert issue.quote == "shots[1].looks[0] is 'ghost'; characters[].looks[].id lists no id"

    def test_a_list_with_no_ids_says_so_instead_of_listing_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_references(make_subject({"shots[0].props": ["boat"]}, base="kitchen")))

        assert issue.quote == "shots[0].props[0] is 'boat'; props[].id lists no id"

    def test_a_long_list_of_ids_is_cut_after_eight(self, make_subject: MakeSubject) -> None:
        more = [{"id": f"loc{n}", "name": f"Place {n}"} for n in range(11)]

        subject = make_subject(
            {"locations": lambda old: [*old, *more], "scenes[0].location_id": "x"}
        )

        assert one(shot_references(subject)).quote.endswith("'loc6' and 4 more")

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(shot_references(make_subject({"shots[1].scene_id": "sc9"})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name an id the package has, or add a record with the id 'sc9'.",
        )

    def test_an_id_named_in_several_places_is_a_finding_in_each(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].scene_id": "sc9", "shots[2].scene_id": "sc9"})

        assert paths(shot_references(subject)) == ["shots[0].scene_id", "shots[2].scene_id"]

    def test_the_faults_of_a_scene_come_before_those_of_the_shots(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].scene_id": "sc9", "scenes[1].location_id": "marina"})

        assert paths(shot_references(subject)) == ["scenes[1].location_id", "shots[0].scene_id"]

    def test_the_faults_of_one_shot_are_told_in_the_order_of_its_fields(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                "shots[2].tracked": [{"id": "anchor", "state": "condition", "level": 0}],
                "shots[2].continuity_from": "s99",
                "shots[2].props": ["boat", "anchor"],
                "shots[2].looks": ["ghost"],
                "shots[2].beat_id": "b9",
                "shots[2].scene_id": "sc9",
            }
        )

        assert paths(shot_references(subject)) == [
            "shots[2].scene_id",
            "shots[2].beat_id",
            "shots[2].looks[0]",
            "shots[2].props[1]",
            "shots[2].continuity_from",
            "shots[2].tracked[0].id",
        ]
