"""Gains from targets: the takes' own sound and each stem kind set against its metered body."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Mapping
from dataclasses import FrozenInstanceError, dataclass
from typing import Any

import pytest
from conform_model_docs import (
    bed_stem,
    gap_segment,
    insert_lane,
    insert_placement,
    insert_plan,
    make_plan,
    music_track,
    shot_segment,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.mix_gains import (
    GROUPS,
    MAX_RAISE_DB,
    GainError,
    ProposedGain,
    Targets,
    item_group,
    propose_gains,
)
from dvrkit.mix_levels import ItemLevels
from dvrkit.track_items import PlannedItem, planned_items

LOGGER = "dvrkit.mix_gains"
Summary = tuple[str, str, float | None, float | None, float | None]


@dataclass(frozen=True)
class Reading:
    """A planned item and what the meter found, as dvr-mix hands it over."""

    planned: PlannedItem
    levels: ItemLevels | None


def heard(integrated: float, body: float | None = None) -> ItemLevels:
    """Levels with `body` as the median momentary, `integrated` itself when not given."""
    median = integrated if body is None else body
    return ItemLevels(measured_s=4.0, integrated=integrated, median_momentary=median)


def sounds(plan: ConformPlan) -> list[PlannedItem]:
    return [item for item in planned_items(plan) if item.key.kind == "audio"]


def proposals(
    plan: ConformPlan, levels: Mapping[str, ItemLevels | None], **targets: float
) -> dict[str, ProposedGain]:
    found = propose_gains(
        plan,
        [Reading(item, levels.get(item.key.label)) for item in sounds(plan)],
        Targets(targets),
    )
    return {each.label: each for each in found}


def stem_plan(**changes: Any) -> ConformPlan:  # noqa: ANN401
    """The default plan: s01's sound on A1 and the music bed on A2 at -14 dB."""
    return make_plan(stems=(bed_stem(**changes),))


def lane_plan() -> ConformPlan:
    """Insert i01 adds its own sound on the lane A3, over s01 and the bed."""
    return insert_plan(
        inserts=(insert_placement(sound="add", sound_track=3),),
        audio_tracks=(music_track(), insert_lane()),
    )


def summary(gain: ProposedGain) -> Summary:
    return (gain.group, gain.decision, gain.gain_db, gain.body, gain.wanted_db)


class TestTargets:
    def test_targets_parse_from_group_and_loudness(self) -> None:
        targets = Targets.parse(["takes=-23", " music = -30.5"])

        assert dict(targets.lufs) == {"takes": -23.0, "music": -30.5}

    def test_no_target_is_a_valid_choice(self) -> None:
        assert (dict(Targets.parse([]).lufs), Targets({}).text) == ({}, "none")

    def test_the_text_names_the_targets_in_group_order(self) -> None:
        assert Targets({"music": -30, "takes": -23}).text == "takes -23 LUFS, music -30 LUFS"

    def test_the_groups_are_the_takes_and_the_stem_kinds(self) -> None:
        assert GROUPS == ("takes", "voice", "music", "sfx", "ambience")

    @pytest.mark.parametrize(
        ("texts", "message"),
        [
            (["takes"], "a target is GROUP=LUFS, such as takes=-23, got 'takes'"),
            (["=-23"], "a target is GROUP=LUFS, such as takes=-23, got '=-23'"),
            (["takes=loud"], "the target of takes is no number: 'loud'"),
            (["takes=-23", "takes=-20"], "the target of takes is given twice"),
            (["song=-23"], "no group 'song'; the groups are takes, voice, music, sfx, ambience"),
            (["takes=nan"], "the target of takes must be a loudness above -70 and at most 0 LUFS"),
            (["takes=-70"], "the target of takes must be a loudness above -70"),
            (["takes=0.1"], "the target of takes must be a loudness above -70"),
        ],
    )
    def test_a_target_that_cannot_be_used_is_refused(self, texts: list[str], message: str) -> None:
        with pytest.raises(GainError, match=re.escape(message)):
            Targets.parse(texts)

    @pytest.mark.parametrize("value", [math.inf, -math.inf, "-23", None, True])
    def test_a_target_that_is_no_finite_number_is_refused(self, value: object) -> None:
        with pytest.raises(GainError, match="the target of takes must be a loudness"):
            Targets({"takes": value})  # type: ignore[dict-item]

    @pytest.mark.parametrize("edge", [-69.9, 0.0])
    def test_the_edges_of_the_range_are_targets(self, edge: float) -> None:
        assert Targets({"takes": edge}).lufs["takes"] == edge

    def test_targets_must_be_a_mapping(self) -> None:
        with pytest.raises(GainError, match="targets must map a group to LUFS, got"):
            Targets([("takes", -23.0)])  # type: ignore[arg-type]

    def test_targets_cannot_be_changed_afterwards(self) -> None:
        given = {"takes": -23.0}
        targets = Targets(given)
        given["takes"] = -10.0

        assert targets.lufs["takes"] == -23.0
        with pytest.raises(TypeError):
            targets.lufs["takes"] = -1.0  # type: ignore[index]


class TestGroups:
    def test_the_sound_of_a_picture_and_an_insert_lane_are_the_takes(self) -> None:
        plan = lane_plan()

        assert {item.key.label: item_group(plan, item) for item in sounds(plan)} == {
            "A1@0:s01": "takes",
            "A2@0:bed": "music",
            "A3@24:i01": "takes",
        }

    @pytest.mark.parametrize("kind", ["voice", "music", "sfx", "ambience"])
    def test_a_stem_is_its_kind(self, kind: str) -> None:
        plan = make_plan(stems=(bed_stem(kind=kind),), audio_tracks=(music_track(kind=kind),))

        assert item_group(plan, sounds(plan)[1]) == kind

    def test_a_picture_has_no_group(self) -> None:
        plan = make_plan()
        picture = next(item for item in planned_items(plan) if item.role == "picture")

        with pytest.raises(ValueError, match="V1@0:s01 is a picture, which has no gain"):
            item_group(plan, picture)

    def test_a_stem_item_of_another_plan_is_refused(self) -> None:
        stem = sounds(make_plan())[1]

        with pytest.raises(ValueError, match="A2@0:bed names no stem of the plan"):
            item_group(make_plan(stems=()), stem)


class TestProposals:
    def test_a_target_sets_the_gain_from_the_body(self) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": heard(-20.0)}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", "target", -3.0, -20.0, -3.0)

    def test_a_bursty_item_gets_its_gain_from_its_median(self) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": heard(-14.0, body=-26.0)}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", "target", 3.0, -26.0, 3.0)

    def test_ten_lu_over_the_median_is_no_burst_yet(self) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": heard(-20.0, body=-30.0)}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", "target", -3.0, -20.0, -3.0)

    @pytest.mark.parametrize(
        ("body", "decision", "gain", "wanted"),
        [
            (-33.0, "target", 10.0, 10.0),
            (-35.0, "target", 12.0, 12.0),
            (-35.1, "capped", MAX_RAISE_DB, 12.1),
            (-36.0, "capped", 12.0, 13.0),
            (-50.0, "capped", MAX_RAISE_DB, 27.0),
            (-3.0, "target", -20.0, -20.0),
            (-23.0, "target", 0.0, 0.0),
        ],
    )
    def test_a_raise_is_capped_at_the_measured_top_and_a_cut_is_not(
        self, body: float, decision: str, gain: float, wanted: float
    ) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": heard(body)}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", decision, gain, body, wanted)

    def test_a_stem_without_a_target_for_its_kind_keeps_its_planned_gain(self) -> None:
        found = proposals(stem_plan(), {"A2@0:bed": heard(-12.0)}, takes=-23, voice=-20)

        assert summary(found["A2@0:bed"]) == ("music", "planned", -14.0, None, None)

    def test_a_stem_planned_without_a_gain_keeps_none(self) -> None:
        found = proposals(stem_plan(gain_db=None), {}, takes=-23)

        assert summary(found["A2@0:bed"]) == ("music", "planned", None, None, None)

    def test_a_target_for_its_kind_replaces_the_planned_gain(self) -> None:
        found = proposals(stem_plan(), {"A2@0:bed": heard(-12.0)}, music=-30)

        assert summary(found["A2@0:bed"]) == ("music", "target", -18.0, -12.0, -18.0)

    def test_the_takes_without_a_target_are_left_as_they_are(self) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": heard(-20.0)}, music=-30)

        assert summary(found["A1@0:s01"]) == ("takes", "kept", None, None, None)

    @pytest.mark.parametrize(
        ("levels", "decision"),
        [(None, "unmetered"), (ItemLevels(measured_s=4.0), "silent")],
        ids=["not-metered", "below-the-gate"],
    )
    def test_an_item_with_no_level_is_left_as_it_is(
        self, levels: ItemLevels | None, decision: str
    ) -> None:
        found = proposals(stem_plan(), {"A1@0:s01": levels}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", decision, None, None, None)

    def test_a_muted_take_is_left_switched_off_whatever_its_level(self) -> None:
        plan = make_plan(segments=(shot_segment(muted=True), gap_segment()))

        found = proposals(plan, {"A1@0:s01": heard(-40.0)}, takes=-23)

        assert summary(found["A1@0:s01"]) == ("takes", "muted", None, None, None)

    def test_the_lane_of_an_insert_follows_the_takes_target(self) -> None:
        levels = {"A1@0:s01": heard(-20.0), "A3@24:i01": heard(-26.0)}

        found = proposals(lane_plan(), levels, takes=-23)

        assert [summary(found[label]) for label in ("A1@0:s01", "A3@24:i01")] == [
            ("takes", "target", -3.0, -20.0, -3.0),
            ("takes", "target", 3.0, -26.0, 3.0),
        ]

    def test_the_proposals_keep_the_order_given(self) -> None:
        plan = stem_plan()
        given = list(reversed(sounds(plan)))

        found = propose_gains(plan, [Reading(item, None) for item in given], Targets({}))

        assert [each.label for each in found] == ["A2@0:bed", "A1@0:s01"]

    def test_a_capped_item_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        proposals(stem_plan(), {"A1@0:s01": heard(-40.0)}, takes=-23)

        assert [record.getMessage() for record in caplog.records] == [
            "A1@0:s01 needs +17.0 dB, more than the measured +12 dB: capped"
        ]

    def test_only_a_plan_is_read(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            propose_gains("plan", [], Targets({}))  # type: ignore[arg-type]

    def test_the_targets_must_be_parsed_first(self) -> None:
        with pytest.raises(ValueError, match="targets must be Targets, got"):
            propose_gains(make_plan(), [], {"takes": -23.0})  # type: ignore[arg-type]


class TestProposedGain:
    @pytest.mark.parametrize(
        ("decision", "gain", "body", "wanted", "text"),
        [
            ("target", -3.0, -20.0, -3.0, "-3.0 dB from a body of -20.0 LUFS"),
            ("capped", 12.0, -40.0, 17.0, "+12.0 dB, CAPPED: a body of -40.0 LUFS needs +17.0 dB"),
            ("planned", -14.0, None, None, "the planned gain, -14.0 dB"),
            ("planned", None, None, None, "the planned gain, none"),
            ("kept", None, None, None, "left as it is, no target for takes"),
            ("muted", None, None, None, "muted by the plan, left switched off"),
            ("silent", None, None, None, "no sound above the gate, left as it is"),
            ("unmetered", None, None, None, "not metered, left as it is"),
        ],
    )
    def test_each_decision_reads_as_the_page_shows_it(
        self,
        decision: str,
        gain: float | None,
        body: float | None,
        wanted: float | None,
        text: str,
    ) -> None:
        item = sounds(make_plan())[0]

        proposed = ProposedGain(item, "takes", decision, gain, body, wanted)  # type: ignore[arg-type]

        assert proposed.text == text

    @pytest.mark.parametrize(
        ("decision", "gain", "wanted"),
        [("target", None, -3.0), ("capped", 6.0, None)],
    )
    def test_a_gain_from_a_target_needs_its_numbers(
        self, decision: str, gain: float | None, wanted: float | None
    ) -> None:
        item = sounds(make_plan())[0]
        with pytest.raises(ValueError, match="a gain from a target needs its numbers: A1@0:s01"):
            ProposedGain(item, "takes", decision, gain, -20.0, wanted)  # type: ignore[arg-type]

    def test_an_unknown_decision_is_refused(self) -> None:
        with pytest.raises(ValueError, match="decision must be one of target, capped"):
            ProposedGain(sounds(make_plan())[0], "takes", "guess")  # type: ignore[arg-type]

    def test_a_proposal_cannot_be_changed_afterwards(self) -> None:
        gain = ProposedGain(sounds(make_plan())[0], "takes", "kept")
        with pytest.raises(FrozenInstanceError):
            gain.gain_db = 1.0  # type: ignore[misc]
