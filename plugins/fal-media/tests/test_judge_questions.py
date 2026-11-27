"""The general questions of the physical judge: what ships, what the reader refuses."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from falkit.config import JUDGE_QUESTIONS_PATH
from falkit.journal_tags import shipped_tags
from falkit.judge_questions import (
    ACTING,
    FRAMING_KEY,
    JudgeQuestions,
    JudgeQuestionsError,
    PairQuestion,
    Question,
    shipped_questions,
)

# What was decided on 2026-11-01, then the three the plugin added with its reasons, and
# the motion questions of the take sheet.
BY_SEVERITY = {
    "critical": (
        *("anatomy", "support", "interpenetration", "duplicate", "morphing", "scene_flash"),
        *("person_pops", "people_count", "limbs_merge"),
    ),
    "major": ("prop_pops", "props_count", "overlay", "text", "debris", "scale_everyday"),
    "minor": ("shadows", "framing", "gaze_position"),
}
# Each question of the pair sheet with its weight on a continuous joint and on a cut (R11.4).
PAIR_WEIGHTS = {
    "wardrobe_hair": ("critical", "major"),
    "prop_hand_state": ("critical", "major"),
    "counts": ("critical", "critical"),
    "screen_direction": ("critical", "major"),
    "light_hour": ("major", "major"),
    "place": ("major", "major"),
    "matching_action": ("major", "minor"),
}
VIDEO_ONLY = (
    *("morphing", "scene_flash", "person_pops", "prop_pops"),
    *("people_count", "props_count", "limbs_merge", "overlay"),
)


@pytest.fixture
def document() -> dict[str, object]:
    loaded = json.loads(JUDGE_QUESTIONS_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def parse_with(document: dict[str, object], **changes: object) -> JudgeQuestions:
    return JudgeQuestions.parse({**copy.deepcopy(document), **changes})


def with_question(document: dict[str, object], index: int, **changes: object) -> JudgeQuestions:
    rows = copy.deepcopy(document["questions"])
    assert isinstance(rows, list)
    rows[index] = {**rows[index], **changes}
    return parse_with(document, questions=rows)


def index_of(document: dict[str, object], question_id: str) -> int:
    rows = document["questions"]
    assert isinstance(rows, list)
    return next(place for place, row in enumerate(rows) if row["id"] == question_id)


def with_pair(document: dict[str, object], index: int, **changes: object) -> JudgeQuestions:
    rows = copy.deepcopy(document["pair"])
    assert isinstance(rows, list)
    rows[index] = {**rows[index], **changes}
    return parse_with(document, pair=rows)


def pair_question(question_id: str) -> PairQuestion:
    [found] = [q for q in shipped_questions().pair if q.id == question_id]
    return found


def look_for(question_id: str) -> str:
    [found] = [q for q in shipped_questions().questions if q.id == question_id]
    return found.look_for


class TestWhatTheCalibrationAdded:
    def test_a_thin_thing_asked_to_stand_still_needs_something_to_hold_it_up(self) -> None:
        text = look_for("support")

        assert "asks to stand, or a reference shows standing, still needs something" in text
        assert "pane, shard, sheet, board or blade is thin" in text
        assert "a straight bottom edge is still an edge" in text

    def test_the_fix_of_a_standing_thing_names_what_holds_it(self) -> None:
        assert "names what the thing leans on or is wedged in" in look_for("support")

    def test_broken_glass_is_thin_and_a_cut_slab_is_no_fragment(self) -> None:
        text = look_for("debris")

        assert "a few millimetres thick" in text
        assert "a thick visible edge" in text
        assert "only straight edges and clean corners, is a cut slab and not a fragment" in text


class TestWhatTheSecondRoundAdded:
    def test_a_lamp_of_the_place_is_no_duplicate(self) -> None:
        text = look_for("duplicate")

        assert "Only the people and the props that the prompt names are counted" in text
        assert "a second lamp, window, building" in text
        assert "belongs to the location and light questions" in text


class TestWhatTheThirdRoundAdded:
    def test_a_figure_in_shadow_still_fails_on_its_outline(self) -> None:
        text = look_for("anatomy")

        assert "Deep shadow excuses only the parts it hides" in text
        assert "seen as a silhouette still fails on its outline" in text
        assert "no neck between the head and the shoulders" in text
        assert "hidden behind something or in deep shadow is not a fault" not in text

    def test_sizes_are_read_first_against_the_fixed_parts_the_prior_names(self) -> None:
        [scale] = [q for q in shipped_questions().questions if q.id == "scale_everyday"]

        assert "against the fixed parts of the place" in scale.ask
        assert "the fixed parts of the place the prior names" in scale.look_for
        assert "at the same depth from the camera" in scale.look_for
        assert "a boot as tall as the railing beside it" in scale.look_for

    def test_a_near_object_looks_larger_and_that_alone_is_no_fault(self) -> None:
        [scale] = [q for q in shipped_questions().questions if q.id == "scale_everyday"]

        assert "nearer the camera than what it is compared with looks larger" in scale.look_for
        assert "which is no fault" in scale.look_for

    def test_a_thing_standing_against_the_fixed_part_gets_no_perspective_allowance(self) -> None:
        """A man's boots at the foot of a railing read about 2.5 times its height and a reviewer
        named it (legs like 5 m tall); the first judge failed this question, and it passed once
        the perspective sentence was added, though the boots stand at the railing's depth.
        """
        [scale] = [q for q in shipped_questions().questions if q.id == "scale_everyday"]

        assert "stands on or against what it is compared with" in scale.look_for
        assert "perspective excuses no difference there" in scale.look_for

    def test_a_pass_against_a_listed_fixed_part_names_the_comparison(self) -> None:
        """The pass that let 5 m legs through carried no evidence at all."""
        [scale] = [q for q in shipped_questions().questions if q.id == "scale_everyday"]

        assert "write for a pass too the comparison made, naming both sizes" in scale.look_for


class TestTheShippedQuestions:
    def test_every_severity_holds_the_questions_that_were_decided(self) -> None:
        found = {
            severity: tuple(q.id for q in shipped_questions().questions if q.severity == severity)
            for severity in BY_SEVERITY
        }

        assert found == BY_SEVERITY

    def test_the_questions_that_follow_motion_are_asked_of_a_take_only(self) -> None:
        image = {q.id for q in shipped_questions().for_kind("image")}
        video = {q.id for q in shipped_questions().for_kind("video")}

        assert image.isdisjoint(VIDEO_ONLY)
        assert set(VIDEO_ONLY) <= video
        assert image <= video

    def test_the_questions_about_movement_are_timed_and_no_other_is(self) -> None:
        timed = {q.id for q in shipped_questions().questions if q.timed}

        assert timed == set(VIDEO_ONLY)

    def test_a_question_about_movement_asks_for_the_cells_in_its_evidence(self) -> None:
        for question in shipped_questions().questions:
            if question.timed:
                assert "cell" in question.look_for, question.id

    def test_the_motion_questions_weigh_as_decided(self) -> None:
        severity = {q.id: q.severity for q in shipped_questions().questions}

        assert severity["person_pops"] == severity["people_count"] == "critical"
        assert severity["limbs_merge"] == severity["morphing"] == "critical"
        assert severity["prop_pops"] == severity["props_count"] == "major"

    def test_the_overlay_question_names_a_flat_layer_and_a_figure_lost_at_the_hit(self) -> None:
        """A reviewer's note on a take (from 1.58 s): the character disappears on the hit and the
        hit reads as laid over the scene, not zoomed in. Neither the people questions nor the
        medium question asks for a flat layer, and the medium one needs three signs to fail.
        """
        [overlay] = [q for q in shipped_questions().questions if q.id == "overlay"]

        assert (overlay.severity, overlay.applies, overlay.timed) == ("major", "video", True)
        assert "sits flat over the scene instead of in it" in overlay.ask
        assert "ignoring depth, light and occlusion" in overlay.look_for
        assert "is replaced, or jumps in size or place at an impact or contact" in overlay.look_for
        assert "pass it with the evidence" in overlay.look_for

    def test_the_overlay_question_follows_a_prop_that_jumps_at_the_hit(self) -> None:
        """A reviewed take (from 1.58 s) lost its subject at the hit: the bat, a prop, leapt from
        the far end of the tunnel to the lens in one step, and the wording named a person only.
        """
        [overlay] = [q for q in shipped_questions().questions if q.id == "overlay"]

        assert "a person or a prop that vanishes, is replaced, or jumps in size or place" in (
            overlay.look_for
        )
        assert overlay.evidence_required

    def test_a_person_cut_by_the_frame_is_sized_by_the_part_that_shows(self) -> None:
        """The 5 m legs of one take: the judge compared the boots only, and called the railing
        deeper than a man whose trainers stood at its foot.
        """
        [scale] = [q for q in shipped_questions().questions if q.id == "scale_everyday"]

        assert "Judge each person on their own, one cut by the frame by the part that shows" in (
            scale.look_for
        )
        assert "comes to the hip or upper thigh" in scale.look_for
        assert "calling the fixed part deeper than them when their feet stand at its foot" in (
            scale.look_for
        )

    def test_a_figure_in_glass_counts_as_a_person_unless_it_copies_someone_in_view(self) -> None:
        look = {q.id: q.look_for for q in shipped_questions().questions}["people_count"]

        assert "a reflection only when it copies someone who stands in view" in look
        assert "copies nobody in view is a person and is counted" in look

    def test_every_tag_is_on_the_closed_list_of_the_journal(self) -> None:
        listed = set(shipped_tags().names)

        assert {q.tag for q in shipped_questions().questions} <= listed

    def test_a_question_is_one_line_that_ends_in_a_mark_and_says_what_to_look_for(self) -> None:
        for question in shipped_questions().questions:
            assert question.ask.endswith("?"), question.id
            assert len(question.look_for) > 80, question.id

    def test_a_question_that_acts_says_when_a_picture_fails_it(self) -> None:
        for question in shipped_questions().questions:
            if question.severity in ACTING:
                assert "Fail" in question.look_for, question.id

    def test_only_critical_and_major_act(self) -> None:
        assert ACTING == ("critical", "major")

    def test_text_debris_shadows_and_framing_are_not_critical(self) -> None:
        # The lesson of earlier productions: a flag on every frame came from weighing all alike.
        critical = {q.id for q in shipped_questions().questions if q.severity == "critical"}

        assert not critical & {"text", "debris", "shadows", "framing"}

    def test_a_kind_that_is_no_picture_is_refused(self) -> None:
        with pytest.raises(ValueError, match="kind must be image or video"):
            shipped_questions().for_kind("speech")


class TestFramingOfAFrame:
    def framing(self) -> Question:
        [found] = [q for q in shipped_questions().questions if q.id == FRAMING_KEY]
        return found

    def test_framing_is_minor_on_a_plate_and_major_on_a_first_or_last_frame(self) -> None:
        found = self.framing()

        assert found.severity == "minor"
        assert found.severity_for(frame=False) == "minor"
        assert found.severity_for(frame=True) == "major"

    def test_no_other_question_weighs_more_on_a_frame(self) -> None:
        others = [q for q in shipped_questions().questions if q.id != FRAMING_KEY]

        assert [q.id for q in others if q.frame_severity is not None] == []
        assert all(q.severity_for(frame=True) == q.severity for q in others)

    def test_the_fix_of_a_framing_fault_states_the_size_in_the_prompts_own_words(self) -> None:
        text = self.framing().look_for

        assert "in the prompt's own words and in positive terms" in text
        assert "never as what the picture must not be" in text

    def test_a_question_that_acts_on_a_frame_says_when_a_picture_fails_it(self) -> None:
        assert "Fail" in self.framing().look_for

    @pytest.mark.parametrize("severity", ["critical", "major", "minor"])
    def test_a_question_may_weigh_what_it_names_on_a_frame(
        self, document: dict[str, object], severity: str
    ) -> None:
        place = index_of(document, "shadows")

        found = with_question(document, place, frame_severity=severity).questions[place]

        assert found.severity_for(frame=True) == severity
        assert found.severity_for(frame=False) == "minor"

    @pytest.mark.parametrize("weight", ["heavy", 1, None])
    def test_a_weight_that_is_no_severity_is_refused_with_its_place(
        self, document: dict[str, object], weight: object
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match=r"questions\[\d+\]/frame_severity"):
            with_question(document, index_of(document, "framing"), frame_severity=weight)

    def test_a_question_only_for_takes_has_no_frame_to_weigh(
        self, document: dict[str, object]
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match="only a question for a picture"):
            with_question(document, index_of(document, "morphing"), frame_severity="major")


class TestReadingTheFile:
    def test_a_file_that_is_not_there_is_refused_by_name(self, tmp_path: Path) -> None:
        with pytest.raises(JudgeQuestionsError, match="not found"):
            JudgeQuestions.load(tmp_path / "missing.json")

    def test_a_file_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        broken = tmp_path / "questions.json"
        broken.write_text("{ not json", encoding="utf-8")

        with pytest.raises(JudgeQuestionsError, match="not valid JSON"):
            JudgeQuestions.load(broken)

    def test_a_file_of_another_version_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JudgeQuestionsError, match="schema_version: must be 1"):
            parse_with(document, schema_version=2)

    def test_an_empty_list_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JudgeQuestionsError, match="questions: must be a list of questions"):
            parse_with(document, questions=[])

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"severity": "fatal"}, r"questions\[0\]/severity: must be one of critical"),
            ({"applies": "audio"}, r"questions\[0\]/applies: must be one of image, video, both"),
            ({"tag": "gloom"}, r"questions\[0\]/tag: 'gloom' is not a journal tag"),
            ({"id": "Two Words"}, r"questions\[0\]/id: is not a usable question id"),
            ({"ask": "first\nsecond"}, r"questions\[0\]/ask: must be one line"),
            ({"look_for": " padded "}, r"questions\[0\]/look_for: must be one line"),
            ({"look_for": ""}, r"questions\[0\]/look_for: must be a non-empty text"),
        ],
    )
    def test_a_question_with_a_wrong_value_is_refused_with_its_place(
        self, document: dict[str, object], changes: dict[str, object], why: str
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match=why):
            with_question(document, 0, **changes)

    def test_a_question_that_lacks_a_field_is_refused(self, document: dict[str, object]) -> None:
        rows = copy.deepcopy(document["questions"])
        assert isinstance(rows, list)
        del rows[0]["look_for"]

        with pytest.raises(JudgeQuestionsError, match=r"questions\[0\]: lacks look_for"):
            parse_with(document, questions=rows)

    def test_a_field_nobody_reads_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JudgeQuestionsError, match="has unexpected weight"):
            with_question(document, 0, weight=3)

    @pytest.mark.parametrize("flag", ["yes", 1, None])
    def test_timed_must_be_true_or_false(self, document: dict[str, object], flag: object) -> None:
        with pytest.raises(
            JudgeQuestionsError, match=r"questions\[\d+\]/timed: must be true or false"
        ):
            with_question(document, index_of(document, "morphing"), timed=flag)

    def test_a_question_that_leaves_timed_out_is_not_timed(
        self, document: dict[str, object]
    ) -> None:
        rows = copy.deepcopy(document["questions"])
        assert isinstance(rows, list)
        place = index_of(document, "morphing")
        del rows[place]["timed"]

        assert not parse_with(document, questions=rows).questions[place].timed

    @pytest.mark.parametrize("flag", ["yes", 1, None])
    def test_evidence_required_must_be_true_or_false(
        self, document: dict[str, object], flag: object
    ) -> None:
        with pytest.raises(
            JudgeQuestionsError, match=r"questions\[\d+\]/evidence_required: must be true or false"
        ):
            with_question(document, index_of(document, "overlay"), evidence_required=flag)

    def test_a_question_that_leaves_evidence_required_out_does_not_ask_it(
        self, document: dict[str, object]
    ) -> None:
        place = index_of(document, "morphing")

        assert not parse_with(document).questions[place].evidence_required

    def test_a_question_for_pictures_has_no_movement_to_time(
        self, document: dict[str, object]
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match="only a question for a video has movement"):
            with_question(document, 0, timed=True)

    def test_an_id_used_twice_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JudgeQuestionsError, match="'anatomy' is used twice"):
            with_question(document, 1, id="anatomy")


class TestThePairBlock:
    def test_it_holds_the_decided_questions_at_their_weights(self) -> None:
        weights = {q.id: (q.continuous, q.cut) for q in shipped_questions().pair}

        assert weights == PAIR_WEIGHTS

    def test_each_weight_is_read_by_the_kind_of_its_joint(self) -> None:
        action = pair_question("matching_action")

        assert (action.severity_for("continuous"), action.severity_for("cut")) == (
            "major",
            "minor",
        )
        with pytest.raises(ValueError, match="kind must be one of cut, continuous, got 'fade'"):
            action.severity_for("fade")

    def test_each_names_what_both_sides_show_before_it_judges(self) -> None:
        for question in shipped_questions().pair:
            assert question.look_for.startswith("First name"), question.id
            assert "then compare the two" in question.look_for, question.id

    def test_the_count_points_at_the_reflection_rule_instead_of_restating_it(
        self, document: dict[str, object]
    ) -> None:
        counts = pair_question("counts")
        [written] = [row for row in document["pair"] if row["id"] == "counts"]  # type: ignore[attr-defined]

        assert counts.look_for_from == "people_count"
        assert counts.look_for == f"{written['look_for']} {look_for('people_count')}"
        assert "copies nobody in view" not in written["look_for"]

    def test_its_tags_are_on_the_journal_list(self) -> None:
        tags = shipped_tags().definitions

        assert {q.tag for q in shipped_questions().pair} <= set(tags)

    def test_a_file_without_it_has_no_pair_questions(self, document: dict[str, object]) -> None:
        without = {key: value for key, value in document.items() if key != "pair"}

        assert JudgeQuestions.parse(without).pair == ()

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"look_for_from": "nothing"}, r"pair\[0\]/look_for_from: 'nothing' is no question"),
            ({"severity": "critical"}, r"pair\[0\]/severity: must be an object"),
            ({"severity": {"cut": "major"}}, r"pair\[0\]/severity: lacks continuous"),
            (
                {"severity": {"cut": "major", "continuous": "major", "fade": "minor"}},
                r"pair\[0\]/severity: has unexpected fade",
            ),
            (
                {"severity": {"cut": "grave", "continuous": "major"}},
                r"pair\[0\]/severity/cut: must be one of critical",
            ),
            ({"tag": "gloom"}, r"pair\[0\]/tag: 'gloom' is not a journal tag"),
            ({"id": "Two Words"}, r"pair\[0\]/id: is not a usable question id"),
            ({"ask": "first\nsecond"}, r"pair\[0\]/ask: must be one line"),
            ({"applies": "video"}, r"pair\[0\]: has unexpected applies"),
        ],
        ids=[
            "a pointer that dangles",
            "one weight for both",
            "a kind left out",
            "a kind that is no joint",
            "a weight that is no severity",
            "a tag off the list",
            "a bad id",
            "two lines",
            "a field of a general question",
        ],
    )
    def test_a_question_with_a_wrong_value_is_refused_with_its_place(
        self, document: dict[str, object], changes: dict[str, object], why: str
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match=why):
            with_pair(document, 0, **changes)

    @pytest.mark.parametrize("rows", [[], "wardrobe_hair"])
    def test_a_block_that_is_no_list_of_questions_is_refused(
        self, document: dict[str, object], rows: object
    ) -> None:
        with pytest.raises(JudgeQuestionsError, match="pair: must be a list of questions"):
            parse_with(document, pair=rows)

    def test_an_id_used_twice_in_it_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JudgeQuestionsError, match=r"pair: the id 'counts' is used twice"):
            with_pair(document, 0, id="counts")
