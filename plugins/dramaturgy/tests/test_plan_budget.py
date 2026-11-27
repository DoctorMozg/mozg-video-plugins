"""SHT-089: a take that sends references and a first frame stay within their soft budgets of
characters; the exporter trims only past its ceiling, so a prompt over the budget is warned about.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from dramakit.export_budget import FRAME_CHARS, REFERENCE_TAKE_CHARS
from dramakit.export_plan import build_plan
from dramakit.findings import FixKind
from dramakit.plan_budget import frame_issues, prompt_budget, take_issues
from dramakit.profile_values import VideoPart
from dramakit.subject import Subject
from export_docs import request
from frame_docs import FRAME_ASSET, ON_FRAME
from issue_docs import one
from stage_docs import cut, staged

MakeSubject = Callable[..., Subject]
MakeDocument = Callable[..., dict[str, object]]
Edits = dict[str, object]
Staged = Callable[[Edits], Subject]


def padding(word: str, count: int) -> str:
    return " ".join(f"{word}{number}" for number in range(count))


# About 3,400 characters: over the soft budget on its own, under the exporter's ceiling.
LONG_ACTION = padding("rope", 500)


def counted(message: str, part: str) -> int:
    found = re.search(rf"{part} (\d+)", message)
    assert found is not None, message
    return int(found.group(1))


def prop_sheet(number: int) -> dict[str, object]:
    return {
        "id": f"boat-sheet-{number}",
        "kind": "prop sheet",
        "subject_id": "boat",
        "brief": "The small blue boat, side view.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
    }


FIVE_PICTURES: Edits = {
    "assets": lambda old: [
        *old,
        *(prop_sheet(number) for number in range(4)),
        {
            **FRAME_ASSET,
            "depends_on": [
                "fisherman-ref",
                "harbour-plate",
                *(f"boat-sheet-{n}" for n in range(3)),
            ],
        },
    ],
    "shots[1].first_frame": "frame-1",
    # The boat is in the picture, so the exporter cannot give its sheets up.
    "shots[1].props": ["boat"],
}


class TestATakeOnReferences:
    def test_the_example_is_within_its_budget(self, make_subject: MakeSubject) -> None:
        assert prompt_budget(make_subject()) == []

    def test_a_prompt_the_trim_brings_in_is_fine(self, make_subject: MakeSubject) -> None:
        edits = {"locations[0].lighting": padding("grey", 1000)}

        assert prompt_budget(make_subject(edits)) == []

    def test_a_prompt_over_the_budget_is_flagged_at_its_shot_and_left_whole(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].action": LONG_ACTION})

        issue = one(prompt_budget(subject))

        assert issue.path == "shots[1]"
        assert "s02" in issue.message
        assert str(REFERENCE_TAKE_CHARS) in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert LONG_ACTION in str(request(build_plan(subject), "s02")["input"]["prompt"])

    def test_the_issue_splits_the_characters_into_the_shot_text_and_the_fixed_parts(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(prompt_budget(make_subject({"shots[1].action": LONG_ACTION})))

        assert counted(issue.message, "action") >= len(LONG_ACTION)
        assert counted(issue.message, "the shot's own text") >= len(LONG_ACTION)
        assert "fixed" in issue.message
        assert "Cut at least" in str(issue.suggested_fix)

    def test_long_anchors_are_kept_whole_and_flagged_not_trimmed_away(
        self, make_subject: MakeSubject
    ) -> None:
        build = padding("lanky", 500)
        subject = make_subject({"characters[0].identity_anchors.build": build})

        issue = one([each for each in prompt_budget(subject) if each.path == "shots[1]"])

        assert counted(issue.message, "fixed") > REFERENCE_TAKE_CHARS
        assert "bible" in str(issue.suggested_fix)
        assert build in str(request(build_plan(subject), "s02")["input"]["prompt"])

    def test_a_take_on_a_first_frame_is_not_measured(self, make_subject: MakeSubject) -> None:
        edits = {**ON_FRAME, "shots[1].action": LONG_ACTION}

        assert prompt_budget(make_subject(edits)) == []


class TestAtTheShotsStage:
    """The shots stage has no narration yet, and the budget is read there all the same, so the
    author cuts the shot text before the exporter has anything to trim.
    """

    @pytest.fixture
    def at_shots(self, make_subject: MakeSubject, make_document: MakeDocument) -> Staged:
        def make(edits: Edits) -> Subject:
            document = make_document(edits)
            return staged(make_subject(edits), cut(document, "shots"), "shots")

        return make

    def test_a_long_shot_is_flagged_with_its_breakdown(self, at_shots: Staged) -> None:
        issue = one(prompt_budget(at_shots({"shots[1].action": LONG_ACTION})))

        assert issue.path == "shots[1]"
        assert counted(issue.message, "action") >= len(LONG_ACTION)

    def test_a_package_within_the_budget_has_no_issue(self, at_shots: Staged) -> None:
        assert prompt_budget(at_shots({})) == []


class TestAFirstFrame:
    def test_a_frame_of_five_pictures_is_flagged_at_its_asset(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(prompt_budget(make_subject(FIVE_PICTURES)))

        assert issue.path.startswith("assets[")
        assert "5 pictures" in issue.message

    def test_a_frame_of_four_pictures_is_fine(self, make_subject: MakeSubject) -> None:
        edits: Edits = {
            **FIVE_PICTURES,
            "assets": lambda old: [
                *old,
                *(prop_sheet(number) for number in range(3)),
                {
                    **FRAME_ASSET,
                    "depends_on": [
                        "fisherman-ref",
                        "harbour-plate",
                        "boat-sheet-0",
                        "boat-sheet-1",
                    ],
                },
            ],
        }

        assert prompt_budget(make_subject(edits)) == []

    def test_a_frame_over_its_budget_is_flagged(self, make_subject: MakeSubject) -> None:
        edits: Edits = {**ON_FRAME, "assets[2].brief": padding("pier", 600)}

        issue = one(prompt_budget(make_subject(edits)))

        assert str(FRAME_CHARS) in issue.message


class TestTheLimitsThemselves:
    def test_a_take_of_exactly_the_budget_is_fine_and_one_more_is_flagged(self) -> None:
        def request(chars: int) -> dict[str, object]:
            return {
                "endpoint": "bytedance/seedance-2.5/reference-to-video",
                "context": {"prompt_chars": chars},
            }

        assert take_issues("s02", request(REFERENCE_TAKE_CHARS), "shots[1]") == []
        assert len(take_issues("s02", request(REFERENCE_TAKE_CHARS + 1), "shots[1]")) == 1

    def test_fixed_parts_over_the_budget_alone_send_the_author_to_the_bible(self) -> None:
        chars = {VideoPart.CHARACTERS: 3100, VideoPart.ACTION: 200}
        sent = {
            "endpoint": "bytedance/seedance-2.5/reference-to-video",
            "context": {"prompt_chars": 3300},
        }

        [issue] = take_issues("s02", sent, "shots[1]", chars)

        assert "no cut of the shot text can bring it in" in str(issue.suggested_fix)
        assert "bible" in str(issue.suggested_fix)

    def test_shot_text_that_can_bring_the_prompt_in_is_named_with_the_characters_to_cut(
        self,
    ) -> None:
        chars = {VideoPart.CHARACTERS: 1500, VideoPart.ACTION: 1700}
        sent = {
            "endpoint": "bytedance/seedance-2.5/reference-to-video",
            "context": {"prompt_chars": 3200},
        }

        [issue] = take_issues("s02", sent, "shots[1]", chars)

        assert "at least 200 characters" in str(issue.suggested_fix)

    def test_a_take_of_another_endpoint_is_not_measured(self) -> None:
        sent = {
            "endpoint": "bytedance/seedance-2.5/image-to-video",
            "context": {"prompt_chars": 9000},
        }

        assert take_issues("s02", sent, "shots[1]") == []

    def test_a_frame_of_exactly_the_budget_is_fine_and_one_more_is_flagged(self) -> None:
        def made(chars: int) -> dict[str, object]:
            return {"prompt": "p" * chars}

        assert frame_issues("frame-1", made(FRAME_CHARS), "assets[2]") == []
        assert len(frame_issues("frame-1", made(FRAME_CHARS + 1), "assets[2]")) == 1
