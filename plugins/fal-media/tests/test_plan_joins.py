"""The joins of a plan: each entry read from the contract, and the two sides of a joint paired."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from fal_contract_docs import as_list, as_object, contract_schema
from fal_plan_docs import ABSENT, Json, parsed, plan, plate, request, without_absent
from falkit.plan_joins import (
    CAMERA_SIDES,
    JOIN_FIELDS,
    JOIN_KINDS,
    JOIN_SIDES,
    Join,
    Joint,
    join_problems,
    joint_of,
    joints,
    read_joins,
)
from falkit.plan_loader import parse_plan
from falkit.plan_model import Plan
from falkit.plan_shows import ShownLight
from falkit.shows_reading import ShowsError

WHERE = "requests[1]/joins"
FULL_ENTRY: Json = {
    "id": "j-s1-s2",
    "with": "s2-take",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 3.5,
    "scene": "pier",
    "carried": ["the fisherman wears a yellow oilskin", "the rope in his right hand"],
    "axis": "a",
    "light": [{"source": "the low sun", "side": "left"}],
}
SIDE_RULE = "one of before, after"
KIND_RULE = "one of cut, continuous"
POINT_RULE = "a number, 0 or more"
CARRIED_RULE = "a list of at least one non-empty text, all different"
ID_RULE = "must start with a letter or digit and hold only letters, digits, _ . and -"


def side(joint: str, with_request: str, shot: str, with_shot: str, /, **changes: object) -> Json:
    """One entry of `joins`: the before side of a cut at 4 s unless `changes` say otherwise."""
    body: Json = {
        "id": joint,
        "with": with_request,
        "shot": shot,
        "with_shot": with_shot,
        "side": "before",
        "kind": "cut",
        "at_s": 4,
    }
    return without_absent(body | changes)


def take(name: str, *joins: Json) -> Json:
    return request(id=name, joins=list(joins) or ABSENT)


def earlier(**changes: object) -> Json:
    """Take `a`, whose shot s1 ends at 4 s at the cut j1 into shot s2 of take `b`."""
    return take("a", side("j1", "b", "s1", "s2", **changes))


def later(**changes: object) -> Json:
    """Take `b`, whose shot s2 starts at 0 s at the cut j1 out of shot s1 of take `a`."""
    return take("b", side("j1", "a", "s2", "s1", **({"side": "after", "at_s": 0} | changes)))


def cut_between() -> list[Json]:
    return [earlier(), later()]


def problems(*requests: Json) -> tuple[str, ...]:
    return parse_plan(plan(*requests, contract_version="0.7.0")).problems


def joined(*requests: Json) -> Plan:
    return parsed(plan(*requests, contract_version="0.7.0"))


class TestReadingAJoin:
    def test_every_key_comes_from_its_own_value(self) -> None:
        assert read_joins([FULL_ENTRY], WHERE) == (
            Join(
                id="j-s1-s2",
                with_request="s2-take",
                shot="s1",
                with_shot="s2",
                side="before",
                kind="cut",
                at_s=3.5,
                scene="pier",
                carried=("the fisherman wears a yellow oilskin", "the rope in his right hand"),
                axis="a",
                light=(ShownLight("the low sun", "left"),),
            ),
        )

    def test_the_reader_knows_the_keys_and_words_of_the_shipped_schema(self) -> None:
        definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
        fields = as_object(as_object(definitions["join"], "join")["properties"], "properties")

        assert tuple(fields) == JOIN_FIELDS
        assert tuple(as_list(as_object(fields["side"], "side")["enum"], "sides")) == JOIN_SIDES
        assert tuple(as_list(as_object(fields["kind"], "kind")["enum"], "kinds")) == JOIN_KINDS
        assert tuple(as_list(as_object(fields["axis"], "axis")["enum"], "axes")) == CAMERA_SIDES

    def test_an_entry_with_only_the_required_keys_leaves_the_rest_unset(self) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2")], WHERE)

        assert (found.scene, found.carried, found.axis, found.light) == (None, None, None, None)

    def test_a_joint_at_the_very_start_of_a_take_is_at_zero(self) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2", side="after", at_s=0)], WHERE)

        assert found.at_s == 0

    def test_a_whole_number_of_seconds_is_kept_as_written(self) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2", at_s=4)], WHERE)

        assert found.at_s == 4
        assert isinstance(found.at_s, int)

    @pytest.mark.parametrize("joint_side", JOIN_SIDES)
    def test_each_side_of_the_contract_is_read(self, joint_side: str) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2", side=joint_side)], WHERE)

        assert found.side == joint_side

    @pytest.mark.parametrize("kind", JOIN_KINDS)
    def test_each_kind_of_the_contract_is_read(self, kind: str) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2", kind=kind)], WHERE)

        assert found.kind == kind

    @pytest.mark.parametrize("axis", CAMERA_SIDES)
    def test_each_camera_side_of_the_contract_is_read(self, axis: str) -> None:
        (found,) = read_joins([side("j1", "b", "s1", "s2", axis=axis)], WHERE)

        assert found.axis == axis

    def test_the_entries_keep_their_order(self) -> None:
        found = read_joins([side("j2", "c", "s2", "s3"), side("j1", "a", "s2", "s1")], WHERE)

        assert [join.id for join in found] == ["j2", "j1"]

    def test_a_read_entry_writes_back_the_object_it_came_from(self) -> None:
        (found,) = read_joins([FULL_ENTRY], WHERE)

        assert found.as_dict() == FULL_ENTRY
        assert list(found.as_dict()) == list(JOIN_FIELDS)

    def test_only_the_keys_that_are_set_are_written(self) -> None:
        entry = side("j1", "b", "s1", "s2")

        assert read_joins([entry], WHERE)[0].as_dict() == entry

    def test_a_join_cannot_be_changed_once_read(self) -> None:
        (found,) = read_joins([FULL_ENTRY], WHERE)

        with pytest.raises(FrozenInstanceError):
            found.at_s = 1  # type: ignore[misc]
        assert isinstance(found.carried, tuple)


class TestRefusedJoins:
    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            pytest.param([], f"{WHERE} must be a list of at least one join, got []", id="empty"),
            pytest.param(
                {"id": "j1"},
                f"{WHERE} must be a list of at least one join, got {{'id': 'j1'}}",
                id="one entry not in a list",
            ),
            pytest.param(None, f"{WHERE} must be a list of at least one join, got null", id="null"),
            pytest.param(["j1"], f"{WHERE}[0] must be an object, got 'j1'", id="entry as text"),
            pytest.param(
                [side("j1", "b", "s1", "s2", gap_s=0.5)],
                f"{WHERE}[0] has fields the contract does not know: gap_s",
                id="an unknown key",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2"), side("j2", "c", "s1", "s3", side=ABSENT)],
                f"{WHERE}[1] needs a side",
                id="the second entry with no side",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", id=ABSENT)], f"{WHERE}[0] needs an id", id="no id"
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", **{"with": ABSENT})],
                f"{WHERE}[0] needs a with",
                id="no with",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", with_shot=ABSENT)],
                f"{WHERE}[0] needs a with_shot",
                id="no with_shot",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", kind=ABSENT)], f"{WHERE}[0] needs a kind", id="kind"
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", at_s=ABSENT)], f"{WHERE}[0] needs an at_s", id="at_s"
            ),
            pytest.param(
                [side("j 1", "b", "s1", "s2")],
                f"{WHERE}[0]/id {ID_RULE}, got 'j 1'",
                id="a space in the id",
            ),
            pytest.param(
                [side("j1", "x" * 129, "s1", "s2")],
                f"{WHERE}[0]/with must be at most 128 characters, got '{'x' * 56}...",
                id="a with that is too long",
            ),
            pytest.param(
                [side("j1", "", "s1", "s2")],
                f"{WHERE}[0]/with must be a non-empty text, got ''",
                id="an empty with",
            ),
            pytest.param(
                [side("j1", "b", " ", "s2")],
                f"{WHERE}[0]/shot must be a non-empty text, got ' '",
                id="a blank shot",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", side="end")],
                f"{WHERE}[0]/side must be {SIDE_RULE}, got 'end'",
                id="a side that is no word of the contract",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", kind="dissolve")],
                f"{WHERE}[0]/kind must be {KIND_RULE}, got 'dissolve'",
                id="a kind that is no word of the contract",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", at_s=-0.5)],
                f"{WHERE}[0]/at_s must be {POINT_RULE}, got -0.5",
                id="a point before the take",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", at_s=True)],
                f"{WHERE}[0]/at_s must be {POINT_RULE}, got True",
                id="a point that is a flag",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", at_s="4")],
                f"{WHERE}[0]/at_s must be {POINT_RULE}, got '4'",
                id="a point as text",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", scene="")],
                f"{WHERE}[0]/scene must be a non-empty text, got ''",
                id="an empty scene",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", carried=[])],
                f"{WHERE}[0]/carried must be {CARRIED_RULE}, got []",
                id="nothing carried",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", carried=["wet", "wet"])],
                f"{WHERE}[0]/carried must be {CARRIED_RULE}, got ['wet', 'wet']",
                id="the same state twice",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", carried="wet")],
                f"{WHERE}[0]/carried must be {CARRIED_RULE}, got 'wet'",
                id="carried as text",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", axis="c")],
                f"{WHERE}[0]/axis must be one of a, b, got 'c'",
                id="a camera side that is no word of the contract",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", light=[])],
                f"{WHERE}[0]/light must be a list of at least one source, got []",
                id="an empty list of light",
            ),
            pytest.param(
                [side("j1", "b", "s1", "s2", light=[{"source": "sun", "side": "below"}])],
                f"{WHERE}[0]/light[0]/side must be one of left, right, front, back, above, "
                "got 'below'",
                id="a light from a side that is no word of the contract",
            ),
        ],
    )
    def test_a_value_the_contract_does_not_allow_is_refused_naming_its_place(
        self, raw: object, message: str
    ) -> None:
        with pytest.raises(ShowsError) as caught:
            read_joins(raw, WHERE)

        assert str(caught.value) == message


class TestBuildingJoins:
    @pytest.mark.parametrize(
        ("changes", "wanted"),
        [
            pytest.param({"id": "j 1"}, f"id {ID_RULE}", id="id"),
            pytest.param({"with_request": ""}, "with must be a non-empty text", id="with"),
            pytest.param({"shot": " "}, "shot must be a non-empty text", id="shot"),
            pytest.param({"side": "end"}, f"side must be {SIDE_RULE}", id="side"),
            pytest.param({"kind": "wipe"}, f"kind must be {KIND_RULE}", id="kind"),
            pytest.param({"at_s": -1.0}, f"at_s must be {POINT_RULE}", id="at_s"),
            pytest.param({"carried": ()}, "carried must be a list of at least one", id="carried"),
            pytest.param({"axis": "c"}, "axis must be one of a, b", id="axis"),
            pytest.param({"light": ()}, "light must hold at least one source", id="no light"),
        ],
    )
    def test_the_same_rules_hold_for_a_value_built_in_code(
        self, changes: dict[str, object], wanted: str
    ) -> None:
        values: dict[str, object] = {
            "id": "j1",
            "with_request": "b",
            "shot": "s1",
            "with_shot": "s2",
            "side": "before",
            "kind": "cut",
            "at_s": 4.0,
        }

        with pytest.raises(ShowsError, match=wanted):
            Join(**(values | changes))  # type: ignore[arg-type]


class TestPairing:
    def test_two_sides_that_name_each_other_pair_and_stay_on_their_own_requests(self) -> None:
        found = joined(*cut_between())

        assert [(step.id, [join.side for join in step.joins]) for step in found.steps] == [
            ("a", ["before"]),
            ("b", ["after"]),
        ]

    def test_a_request_without_joins_has_none(self) -> None:
        assert joined(request()).steps[0].joins == ()

    @pytest.mark.parametrize("version", ["0.1.0", "0.6.0", "0.7.0"])
    def test_a_plan_of_any_series_that_carries_joins_is_read_as_it_says(self, version: str) -> None:
        found = parsed(plan(*cut_between(), contract_version=version))

        assert [len(step.joins) for step in found.steps] == [1, 1]

    def test_two_windows_of_one_take_meet_at_a_joint_both_sides_on_that_request(self) -> None:
        found = joined(
            take(
                "long",
                side("j1", "long", "s1", "s2", at_s=3),
                side("j1", "long", "s2", "s1", side="after", at_s=5),
            )
        )

        assert [join.shot for join in found.steps[0].joins] == ["s1", "s2"]

    def test_a_take_between_two_others_carries_both_of_its_joints(self) -> None:
        found = joined(
            take("a", side("j1", "b", "s1", "s2")),
            take(
                "b",
                side("j1", "a", "s2", "s1", side="after", at_s=0),
                side("j2", "c", "s2", "s3", kind="continuous"),
            ),
            take("c", side("j2", "b", "s3", "s2", side="after", at_s=0, kind="continuous")),
        )

        assert [joint.id for joint in joints(found)] == ["j1", "j2"]

    def test_scene_axis_light_and_point_belong_to_each_side_and_may_differ(self) -> None:
        light = [{"source": "the sun", "side": "right"}]

        found = problems(
            earlier(scene="pier", axis="a"), later(scene="water", axis="b", light=light)
        )

        assert found == ()

    def test_a_side_that_joins_an_unknown_request_is_named(self) -> None:
        assert problems(take("a", side("j1", "ghost", "s1", "s2"))) == (
            "requests[0]/joins[0] joins 'ghost', but no request has that id",
        )

    def test_a_side_that_joins_a_picture_is_named(self) -> None:
        assert problems(plate(), take("a", side("j1", "plate", "s1", "s2"))) == (
            "requests[1]/joins[0] joins 'plate', which makes image; only a take joins another",
        )

    def test_joins_on_a_picture_are_named(self) -> None:
        found = problems(plate(joins=[side("j1", "a", "s1", "s2")]), take("a"))

        assert found == (
            "requests[0]/joins[0]: the request makes image, and only a take joins another",
        )

    def test_a_shot_joined_to_itself_is_named(self) -> None:
        found = problems(take("a", side("j1", "a", "s1", "s1")))

        assert found == ("requests[0]/joins[0] joins the shot 's1' to itself",)

    def test_a_side_whose_partner_is_missing_is_named(self) -> None:
        found = problems(take("a", side("j1", "b", "s1", "s2")), take("b"))

        assert found == (
            "requests[0]/joins[0]: the joint 'j1' has no other side; 'b' carries no join "
            "with that id",
        )

    def test_a_partner_under_another_id_leaves_both_sides_alone(self) -> None:
        assert problems(earlier(), later(id="j9")) == (
            "requests[0]/joins[0]: the joint 'j1' has no other side; 'b' carries no join "
            "with that id",
            "requests[1]/joins[0]: the joint 'j9' has no other side; 'a' carries no join "
            "with that id",
        )

    def test_a_joint_written_three_times_is_named_once(self) -> None:
        found = problems(
            *cut_between(),
            take("c", side("j1", "a", "s3", "s1", side="after", at_s=0)),
        )

        assert found == (
            "requests[0]/joins[0]: the joint 'j1' is written 3 times; a joint has two sides, "
            "each written once",
        )

    @pytest.mark.parametrize(
        ("field", "value", "clause"),
        [
            pytest.param("with", "c", "name each other's request in with", id="with"),
            pytest.param("with_shot", "s9", "name each other's shot", id="with_shot"),
            pytest.param("shot", "s9", "name each other's shot", id="shot"),
            pytest.param("side", "before", "stand on opposite sides", id="side"),
            pytest.param("kind", "continuous", "have the same kind", id="kind"),
            pytest.param("carried", ["dry"], "carry the same states", id="carried"),
        ],
    )
    def test_two_sides_that_disagree_are_named_with_both_places(
        self, field: str, value: object, clause: str
    ) -> None:
        found = problems(
            earlier(carried=["wet"]), later(**({"carried": ["wet"]} | {field: value})), take("c")
        )

        assert len(found) == 1
        assert found[0].startswith(
            "the two sides of joint 'j1' (requests[0]/joins[0] and requests[1]/joins[0]) must "
            f"{clause}"
        )

    def test_carried_on_one_side_alone_is_a_disagreement(self) -> None:
        assert problems(earlier(carried=["wet"]), later()) == (
            "the two sides of joint 'j1' (requests[0]/joins[0] and requests[1]/joins[0]) must "
            "carry the same states",
        )

    def test_every_clause_a_pair_breaks_is_named(self) -> None:
        assert len(problems(earlier(), later(side="before", kind="continuous"))) == 2

    def test_pairing_waits_until_every_request_is_read(self) -> None:
        assert problems(earlier(), later(at_s=-1)) == (
            f"requests[1]/joins[0]/at_s must be {POINT_RULE}, got -1",
        )

    def test_a_side_with_no_take_is_named_before_any_pairing(self) -> None:
        found = problems(take("a", side("j1", "ghost", "s1", "s2")), take("b"))

        assert found == ("requests[0]/joins[0] joins 'ghost', but no request has that id",)

    def test_pairing_of_steps_built_in_code_names_the_same_faults(self) -> None:
        steps = joined(*cut_between()).steps

        assert join_problems(steps[:1]) == (
            "requests[0]/joins[0] joins 'b', but no request has that id",
        )


class TestJointsSeenFromBothSides:
    def test_a_joint_shows_the_side_that_ends_and_the_side_that_starts(self) -> None:
        (joint,) = joints(joined(*cut_between()))

        assert (joint.id, joint.kind) == ("j1", "cut")
        assert (joint.earlier_request, joint.later_request) == ("a", "b")
        assert (joint.before.shot, joint.before.at_s) == ("s1", 4)
        assert (joint.after.shot, joint.after.at_s) == ("s2", 0)

    def test_the_sides_are_found_whichever_request_comes_first_in_the_file(self) -> None:
        (joint,) = joints(joined(later(), earlier()))

        assert (joint.earlier_request, joint.later_request) == ("a", "b")

    def test_a_joint_is_found_by_its_id(self) -> None:
        found = joint_of(joined(*cut_between()), "j1")

        assert found is not None
        assert found.before.with_request == "b"

    def test_an_unknown_joint_is_none(self) -> None:
        assert joint_of(joined(*cut_between()), "j7") is None

    def test_a_plan_without_joins_has_no_joints(self) -> None:
        assert joints(joined(request())) == ()

    def test_a_joint_id_that_is_no_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="joint_id must be a non-empty text, got ''"):
            joint_of(joined(*cut_between()), "")

    def test_a_plan_built_in_code_whose_joins_do_not_pair_is_refused(self) -> None:
        found = joined(*cut_between())
        alone = Plan(found.plan_id, found.project, found.steps[:1])

        with pytest.raises(ValueError, match=r"^the joins of plan demo do not pair: "):
            joints(alone)

    def test_something_that_is_no_plan_is_refused(self) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            joints("plan.json")  # type: ignore[arg-type]

    def test_a_joint_holds_its_before_side_first(self) -> None:
        (joint,) = joints(joined(*cut_between()))

        with pytest.raises(ValueError, match="needs its before side first"):
            Joint(joint.after, joint.before)

    def test_the_two_sides_of_a_joint_share_one_id(self) -> None:
        (before,) = read_joins([side("j1", "b", "s1", "s2")], WHERE)
        (after,) = read_joins([side("j2", "a", "s2", "s1", side="after")], WHERE)

        with pytest.raises(ValueError, match="share one id"):
            Joint(before, after)
