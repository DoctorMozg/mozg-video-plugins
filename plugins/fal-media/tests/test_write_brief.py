"""`falkit write brief`: everything a prompt writer is given for one request."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fal_judge_rig import JudgeRig, Laid
from fal_write_docs import ANCHOR, DRAFT, FRAMING, ROLE, chain, file_record, run_write, scene
from falkit.command import EXIT_REFUSED
from falkit.failure_registry import shipped_registry
from falkit.write_prompt import sha256_of

MakeJudge = Callable[..., JudgeRig]


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    """A root and a first redraw, both fetched and both judged at fault; the second is to come."""
    laid = make_judge(*chain())
    laid.lay(Laid("scene"), Laid("scene-redraw1"))
    file_record(laid, "scene#1", {"Q1": FRAMING})
    file_record(
        laid,
        "scene-redraw1#1",
        {"Q2": {"result": "fail", "evidence": "still wide", "fix": "Fill the frame."}},
    )
    return laid


def brief_of(rig: JudgeRig, *extra: str) -> dict[str, Any]:
    done = run_write(rig, "brief", str(rig.plan_path), "--step", "scene-redraw2", *extra)
    assert done.status == 0, done.err
    document = json.loads(done.out)
    assert isinstance(document, dict)
    return document


class TestTheBrief:
    def test_it_lists_both_earlier_prompts_and_what_the_judge_found_in_each(
        self, rig: JudgeRig
    ) -> None:
        history = brief_of(rig)["history"]

        assert [each["step"] for each in history] == ["scene", "scene-redraw1"]
        assert history[0]["prompt"] == DRAFT
        assert history[0]["findings"][0]["evidence"] == "the face is small"
        assert history[1]["findings"][0]["fix"] == "Fill the frame."

    def test_it_carries_the_registry_correction_of_each_fault_tag(self, rig: JudgeRig) -> None:
        correction = shipped_registry().records["framing"].correction
        assert correction is not None

        assert brief_of(rig)["history"][0]["registry_corrections"] == [correction]

    def test_the_draft_is_the_prompt_the_request_has_with_its_hash(self, rig: JudgeRig) -> None:
        draft = brief_of(rig)["draft"]

        assert draft["sha256"] == sha256_of(draft["prompt"])
        assert draft["prompt"].endswith("The camera is close.")

    def test_it_names_what_a_rewrite_keeps(self, rig: JudgeRig) -> None:
        keep = brief_of(rig)["keep"]

        assert keep["anchor_lines"] == [ANCHOR]
        assert keep["reference_sentences"] == [ROLE]
        assert keep["reference_order"] == ["Image 1"]
        assert keep["named_things"] == ["Mara", "lantern"]
        assert keep["sizes"] == ["Mara is 160 cm tall", "lantern is 30 cm along its height"]

    def test_it_gives_the_rules_of_the_model_and_the_writer_that_knows_them(
        self, rig: JudgeRig
    ) -> None:
        document = brief_of(rig)

        assert document["writer"] == "stills-writer"
        assert document["profile"]["rules"]
        assert document["profile"]["notes_file"].endswith("plates.md")

    def test_the_owners_words_come_through_as_written(self, rig: JudgeRig) -> None:
        notes = rig.folder / "notes.txt"
        notes.write_text("No lamp on top.", encoding="utf-8")

        assert brief_of(rig, "--notes", str(notes))["owner_notes"] == "No lamp on top."

    def test_a_request_with_no_earlier_try_has_an_empty_history(
        self, make_judge: MakeJudge
    ) -> None:
        laid = make_judge(*chain()[:1])

        done = run_write(laid, "brief", str(laid.plan_path), "--step", "scene")

        assert json.loads(done.out)["history"] == []

    def test_a_speech_request_has_no_written_prompt(self, make_judge: MakeJudge) -> None:
        from fal_plan_docs import voice

        laid = make_judge(voice())

        done = run_write(laid, "brief", str(laid.plan_path), "--step", str(voice()["id"]))

        assert done.status == EXIT_REFUSED
        assert "only a picture or a take" in done.err


class TestTheLengthTheWriterMeets:
    def _long_brief(self, make_judge: MakeJudge, chars: int) -> dict[str, Any]:
        filler = "P" * (chars - len(DRAFT) - 1)
        steps = chain()
        steps[2] = scene("scene-redraw2", f"{DRAFT} {filler}", redraws="scene")
        laid = make_judge(*steps)
        laid.lay(Laid("scene"), Laid("scene-redraw1"))
        file_record(laid, "scene#1", {"Q1": FRAMING})
        file_record(laid, "scene-redraw1#1", {"Q2": FRAMING})
        return brief_of(laid)

    def test_the_cap_is_a_number_beside_the_characters_of_the_draft(self, rig: JudgeRig) -> None:
        length = brief_of(rig)["length"]

        assert length["max_chars"] == brief_of(rig)["profile"]["max_chars"]
        assert length["draft_chars"] == len(brief_of(rig)["draft"]["prompt"])
        assert f"refused above {length['max_chars']} characters" in length["rule"]
        assert "(about 500 words)" in length["rule"]
        assert length["state"] == "within"

    def test_a_draft_near_the_cap_is_told_to_cut_before_adding(self, make_judge: MakeJudge) -> None:
        document = self._long_brief(make_judge, 2600)

        assert document["length"]["state"] == "near"
        assert "Cut before adding" in document["length"]["rule"]

    def test_a_draft_over_the_cap_says_so(self, make_judge: MakeJudge) -> None:
        document = self._long_brief(make_judge, 3400)

        assert document["length"]["state"] == "over"
        assert document["length"]["max_chars"] == 3400

    def test_the_cut_order_keeps_relations_identity_counts_and_parts(self, rig: JudgeRig) -> None:
        length = brief_of(rig)["length"]

        assert "light and style" in length["cut_first"][0].lower()
        kept = " ".join(length["never_cut"]).lower()
        for word in ("relative to", "attached", "counts", "named"):
            assert word in kept
        assert not any("relative to" in each for each in length["cut_first"])

    def test_sentences_naming_two_things_of_the_plan_are_marked_as_relations(
        self, rig: JudgeRig
    ) -> None:
        keep = brief_of(rig)["keep"]

        assert keep["relational_sentences"] == [
            "Mara stands at the end of the pier at dawn with a lantern."
        ]
