"""SHT-100: a close-up of a body part that leaves a character unstaged is told at the check."""

from __future__ import annotations

from dramakit.plan_part_faces import part_faces
from fixtures_package import MakeSubject
from issue_docs import one

HANDS: dict[str, object] = {
    "shots[1].premise": ["body_part_closeup"],
    "shots[1].camera.size": "close-up",
    "shots[1].action": "A weathered hand grips the wet rope.",
}
UNSTAGED: dict[str, object] = HANDS | {"shots[1].staging.subjects": []}


def staged(**fields: str) -> dict[str, object]:
    subject = {"id": "fisherman", "screen": "left", "facing": "right", **fields}
    return HANDS | {"shots[1].staging.subjects": [subject]}


class TestACloseUpOfABodyPart:
    def test_a_character_the_staging_leaves_out_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(part_faces(make_subject(UNSTAGED)))

        assert issue.path == "shots[1].staging.subjects"
        assert issue.message.startswith(
            "Shot 's02' is a close-up of a body part and does not stage 'The fisherman',"
        )
        assert issue.suggested_fix is not None
        assert "`out_of_frame`" in issue.suggested_fix

    def test_a_face_kept_out_of_frame_is_left_alone(self, make_subject: MakeSubject) -> None:
        assert part_faces(make_subject(staged(face="out_of_frame"))) == []

    def test_a_staged_face_meant_to_be_seen_is_left_alone(self, make_subject: MakeSubject) -> None:
        assert part_faces(make_subject(staged())) == []

    def test_a_shot_with_no_such_premise_is_left_alone(self, make_subject: MakeSubject) -> None:
        assert part_faces(make_subject({"shots[1].staging.subjects": []})) == []
