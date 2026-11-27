"""SHT-054: an insert is anchored to a shot of the main line, ends inside the piece, joins by a
cut, continues from nothing, is continued by nothing, and speaks only where it is heard.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind, Issue
from dramakit.package_insert_form import insert_form
from fixtures_package import MakeSubject
from insert_docs import insert_of, with_inserts
from issue_docs import one, paths, skipped

CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

# harbour-morning plays four shots of 4 s, so the piece lasts 16 s; at 24 fps a frame is 1/24 s.
FRAME = 1 / 24
# The one narration line of the example moved into the first insert.
LINE_ON_INSERT = {"narration[0].shot_id": "i1"}


Run = Callable[..., list[Issue]]


@pytest.fixture
def form(make_subject: MakeSubject) -> Run:
    def run(edits: dict[str, object] | None = None) -> list[Issue]:
        return insert_form(make_subject(edits))

    return run


class TestAPlainInsert:
    @pytest.mark.parametrize(
        "insert",
        [
            pytest.param(insert_of("s01", 0), id="at the very start of its anchor"),
            pytest.param(insert_of("s01", 3, planned_s=2), id="across a cut into the next shot"),
            pytest.param(insert_of("s02", 3, planned_s=2), id="across a cut into the next scene"),
            pytest.param(insert_of("s04", 2, planned_s=2), id="ending exactly with the piece"),
            pytest.param(insert_of("s04", 2, planned_s=2 + FRAME), id="one frame past the piece"),
            pytest.param(insert_of("s01", 0, planned_s=16), id="as long as the whole piece"),
            pytest.param(
                insert_of("s01", 1, scene_id="sc2"), id="of another scene than its anchor"
            ),
            pytest.param(insert_of("s02", 1, origin="footage"), id="of another origin"),
        ],
    )
    def test_it_is_sound(self, form: Run, insert: dict[str, object]) -> None:
        assert form(with_inserts(insert)) == []

    def test_inserts_may_overlap(self, form: Run) -> None:
        edits = with_inserts(insert_of("s02", 0), insert_of("s02", 1), insert_of("s03", 0))

        assert form(edits) == []

    def test_an_insert_may_show_a_window_of_another_take(self, form: Run) -> None:
        edits = with_inserts(insert_of("s02", 1, take_from="s01", in_s=0, out_s=2))

        assert form(edits) == []

    def test_a_package_with_none_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        reason = skipped(lambda: insert_form(make_subject()))

        assert reason == "no shot of the package is an insert"


class TestTheAnchor:
    def test_a_shot_that_is_not_in_the_package_cannot_be_covered(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("s77", 1))))

        assert (issue.path, issue.message) == (
            "shots[4].insert_over",
            "Shot i1 is anchored to s77, which is no shot of the package.",
        )
        assert issue.fix_kind is FixKind.CREATIVE

    def test_an_insert_cannot_be_anchored_to_itself(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("i1", 0))))

        assert (issue.path, issue.message) == (
            "shots[4].insert_over",
            "Shot i1 is anchored to itself.",
        )

    def test_an_insert_cannot_be_anchored_to_another_insert(self, form: Run) -> None:
        edits = with_inserts(insert_of("s04", 0), insert_of("i1", 0))

        issue = one(form(edits))

        assert (issue.path, issue.message) == (
            "shots[5].insert_over",
            "Shot i2 is anchored to i1, which is itself an insert.",
        )

    def test_an_insert_without_a_place_is_not_also_told_to_be_past_the_piece(
        self, form: Run
    ) -> None:
        assert paths(form(with_inserts(insert_of("s77", 90, planned_s=50)))) == [
            "shots[4].insert_over"
        ]


class TestTheEndOfThePiece:
    def test_an_insert_that_runs_past_the_piece_is_told_at_its_place(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("s04", 3, planned_s=2))))

        assert issue.path == "shots[4].at_s"
        assert issue.message == "Shot i1 would end at 17 s, after the piece ends at 16 s."
        assert (
            issue.suggested_fix
            == "Start the insert 2 s or less after the start of s04, or shorten it."
        )

    def test_more_than_a_frame_past_the_end_is_a_fault(self, form: Run) -> None:
        late = with_inserts(insert_of("s04", 2, planned_s=2 + FRAME + 0.01))

        assert paths(form(late)) == ["shots[4].at_s"]

    def test_an_insert_longer_than_the_piece_is_told_to_be_shortened(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("s01", 0, planned_s=20))))

        assert issue.suggested_fix == "Shorten the insert to 16 s or less."

    def test_the_end_counts_from_the_start_of_the_anchor(self, form: Run) -> None:
        # s03 starts at 8 s, so at_s 7 puts the insert at 15 s and 2 s of it end at 17 s.
        issue = one(form(with_inserts(insert_of("s03", 7, planned_s=2))))

        assert issue.message == "Shot i1 would end at 17 s, after the piece ends at 16 s."

    def test_the_slack_is_a_frame_of_the_generator_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        # h3-max renders 24 fps as well, so the frame is the same; a brief with no generator
        # profile that loads falls back to 24 fps.
        edits = {
            "brief.generator_profile": None,
            **with_inserts(insert_of("s04", 2, planned_s=2 + FRAME)),
        }

        assert insert_form(make_subject(edits)) == []


class TestTheJoin:
    def test_an_insert_that_continues_the_shot_before_it_is_told(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("s01", 1, transition="continuous"))))

        assert (issue.path, issue.fix_kind) == ("shots[1].transition", FixKind.MECHANICAL)
        assert issue.message == (
            "Shot i1 is an insert and is set to continue the shot before it; an insert joins by "
            "a cut."
        )

    def test_a_cut_or_no_transition_at_all_is_what_an_insert_joins_by(self, form: Run) -> None:
        edits = with_inserts(insert_of("s01", 1), insert_of("s01", 2, transition=None))

        assert form(edits) == []

    def test_an_insert_that_continues_from_a_shot_is_told(self, form: Run) -> None:
        issue = one(form(with_inserts(insert_of("s04", 1, continuity_from="s02"))))

        assert (issue.path, issue.message) == (
            "shots[4].continuity_from",
            "Shot i1 is an insert and continues from s02; an insert continues from no shot.",
        )

    def test_a_shot_that_continues_from_an_insert_is_told_at_its_own_field(self, form: Run) -> None:
        edits = {**with_inserts(insert_of("s04", 1)), "shots[2].continuity_from": "i1"}

        issue = one(form(edits))

        assert (issue.path, issue.message) == (
            "shots[2].continuity_from",
            "Shot s03 continues from i1, which is an insert; no shot continues from an insert.",
        )

    def test_a_shot_that_continues_the_shot_before_it_in_the_list_is_no_fault(
        self, form: Run
    ) -> None:
        # By order the insert sits between s02 and s03, but on the screen s03 follows s02.
        assert form(with_inserts(insert_of("s02", 1))) == []


class TestALineOfAnInsert:
    def test_a_line_in_an_insert_that_is_not_heard_is_told_at_the_line(self, form: Run) -> None:
        edits = {**with_inserts(insert_of("s04", 0)), **LINE_ON_INSERT}

        issue = one(form(edits))

        assert issue.path == "narration[0].shot_id"
        assert issue.message == (
            "Shot i1 is an insert that is silent while the sound under it plays, so nobody "
            "would hear its line."
        )

    def test_the_speech_ref_of_an_insert_that_is_not_heard_is_told_at_the_shot(
        self, form: Run
    ) -> None:
        edits = with_inserts(insert_of("s04", 0, speech_ref="narration_s01"))

        assert paths(form(edits)) == ["shots[4].speech_ref"]

    @pytest.mark.parametrize("sound", ["add", "own"])
    def test_an_insert_that_is_heard_may_speak(self, form: Run, sound: str) -> None:
        edits = {
            **with_inserts(insert_of("s04", 0, insert_sound=sound, speech_ref="narration_s01")),
            **LINE_ON_INSERT,
        }

        assert form(edits) == []

    def test_an_insert_synced_to_its_anchor_follows_the_line_of_the_anchor(self, form: Run) -> None:
        edits = {
            **with_inserts(insert_of("s04", 0, insert_sound="add", base_sync=True)),
            **LINE_ON_INSERT,
        }

        issue = one(form(edits))

        assert issue.message == (
            "Shot i1 is an insert that follows the line its anchor plays and has none of its own."
        )
        assert "base_sync is true" in issue.quote

    def test_a_line_of_a_shot_that_is_not_an_insert_is_not_judged(self, form: Run) -> None:
        assert form(with_inserts(insert_of("s04", 0))) == []


class TestTheRuleInAPackage:
    def test_it_blocks_with_an_error_at_the_field(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(with_inserts(insert_of("s77", 1)), argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert ("SHT-054", "shots[4].insert_over", "error") in found

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_it_runs_in_a_generated_and_a_footage_piece(
        self, check_package: CheckPackage, base: str
    ) -> None:
        edits = with_inserts(insert_of("s01" if base == "harbour" else "f01", 1))

        _, report, _ = check_package(edits, base=base, argv=["--group", "package"])

        assert "SHT-054" in {each["rule"] for each in report["ran"]}

    def test_it_runs_in_a_mixed_piece(self, check_package: CheckPackage) -> None:
        edits = {"brief.mode": "mixed", **with_inserts(insert_of("s01", 1))}

        _, report, _ = check_package(edits, argv=["--group", "package"])

        assert "SHT-054" in {each["rule"] for each in report["ran"]}
