"""TIM-017: the beats of a music video change on the start of each section of its song."""

from __future__ import annotations

import pytest
from budget_docs import MakeSubject, Run, beats_of, runner
from dramakit.findings import FixKind
from dramakit.tolerance import EPSILON
from issue_docs import one, paths, skipped
from package_docs import Json, music_video, song_of
from report_docs import due, findings_of
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

NAMES = ("intro", "verse", "chorus", "bridge")
NOT_A_MUSIC_VIDEO = "the brief is not for a music video, so no beat is cut to song sections"
NO_SONG = "the brief records no song"
NO_SECTIONS = "the song records no sections, so no beat edge has a start to land on"
NO_BEATS = "the script map lists no beat, so no edge can land on a section start"
NOTHING_INSIDE = "no section of the song begins inside the piece after its first second"
# The harbour example runs 16 s in two beats that meet at 8 s.
TWO_BEATS_MEET_AT = 8
THREE_BEATS = {"script.beats": beats_of(("hook", 0, 4), ("development", 4, 12), ("ending", 12, 16))}
A_GAP = {"script.beats": beats_of(("hook", 0, 4), ("ending", 6, 16))}
OVERLAPPING = {"script.beats": beats_of(("hook", 0, 10), ("ending", 6, 16))}
LATE_OPENING = {"script.beats": beats_of(("hook", 2, 16))}


def sections_at(*starts: float) -> list[Json]:
    return [{"name": name, "start_s": at} for name, at in zip(NAMES, starts, strict=False)]


def song_cut_at(*starts: float, length: float = 16) -> Json:
    """The edits that make the example a music video whose song has a section at each second."""
    return music_video(song_of(length, sections_at(*starts)))


@pytest.fixture
def edges(make_subject: MakeSubject) -> Run:
    return runner("budget.song_section_edges", make_subject)


class TestSectionsThatTheBeatsMeet:
    def test_a_section_on_the_meeting_of_two_beats_has_its_edge(self, edges: Run) -> None:
        assert edges(song_cut_at(0, TWO_BEATS_MEET_AT)) == []

    @pytest.mark.parametrize("start", [4, 12])
    def test_every_meeting_of_beats_is_an_edge(self, edges: Run, start: float) -> None:
        assert edges(song_cut_at(0, start) | THREE_BEATS) == []

    def test_all_the_sections_may_have_an_edge(self, edges: Run) -> None:
        assert edges(song_cut_at(0, 4, 12) | THREE_BEATS) == []

    @pytest.mark.parametrize("start", [4, 6])
    def test_the_end_of_a_beat_and_the_start_of_the_next_are_each_an_edge(
        self, edges: Run, start: float
    ) -> None:
        assert edges(song_cut_at(0, start) | A_GAP) == []

    def test_float_noise_in_a_section_start_does_not_miss_the_edge(self, edges: Run) -> None:
        assert edges(song_cut_at(0, TWO_BEATS_MEET_AT + EPSILON / 2)) == []

    def test_a_second_just_beyond_the_tolerance_misses_it(self, edges: Run) -> None:
        assert paths(edges(song_cut_at(0, TWO_BEATS_MEET_AT + 2 * EPSILON))) == [
            "brief.song.sections[1].start_s"
        ]


class TestASectionOffEveryEdge:
    def test_it_is_told_at_its_place_in_the_song_with_the_beat_that_holds_the_second(
        self, edges: Run
    ) -> None:
        issue = one(edges(song_cut_at(0, 5)))

        assert (issue.path, issue.message) == (
            "brief.song.sections[1].start_s",
            "The song section 'verse' starts at 5 s, and no beat starts or ends there; "
            "it falls inside beat 'b1', from 0 s to 8 s.",
        )

    def test_the_finding_says_what_is_read_and_what_to_do(self, edges: Run) -> None:
        issue = one(edges(song_cut_at(0, 5)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "brief.song.sections[1].start_s is 5; script.beats[0] runs from 0 to 8, and no "
            "script.beats[] start_s or end_s is the same second",
            FixKind.CREATIVE,
            "End a beat at 5 s, the start of the section 'verse', and start the next one there: "
            "cut the beat that holds that second in two, or move its edge. If the cut is meant "
            "to fall off the start of the section, waive this with that reason.",
        )

    def test_the_quote_counts_the_beat_from_the_start_of_the_script_map(self, edges: Run) -> None:
        issue = one(edges(song_cut_at(0, 10) | THREE_BEATS))

        assert issue.quote == (
            "brief.song.sections[1].start_s is 10; script.beats[1] runs from 4 to 12, and no "
            "script.beats[] start_s or end_s is the same second"
        )

    def test_a_fraction_of_a_second_is_written_as_it_is(self, edges: Run) -> None:
        issue = one(edges(song_cut_at(0, 8.4)))

        assert "starts at 8.4 s" in issue.message
        assert "it falls inside beat 'b2', from 8 s to 16 s." in issue.message

    def test_each_section_off_the_edges_is_told_in_the_order_of_the_song(self, edges: Run) -> None:
        issues = edges(song_cut_at(0, 5, TWO_BEATS_MEET_AT, 12))

        assert paths(issues) == [
            "brief.song.sections[1].start_s",
            "brief.song.sections[3].start_s",
        ]

    def test_two_sections_inside_one_beat_are_two_findings(self, edges: Run) -> None:
        issues = edges(song_cut_at(0, 3, 6))

        assert [issue.message.rpartition("; ")[2] for issue in issues] == [
            "it falls inside beat 'b1', from 0 s to 8 s."
        ] * 2

    def test_the_first_section_is_not_asked_for_an_edge_when_the_beats_open_late(
        self, edges: Run
    ) -> None:
        issues = edges(song_cut_at(0, TWO_BEATS_MEET_AT) | LATE_OPENING)

        assert paths(issues) == ["brief.song.sections[1].start_s"]

    def test_a_section_in_a_gap_of_the_beats_has_no_beat_to_name(self, edges: Run) -> None:
        issue = one(edges(song_cut_at(0, 5) | A_GAP))

        assert (issue.message, issue.quote) == (
            "The song section 'verse' starts at 5 s, and no beat starts or ends there.",
            "brief.song.sections[1].start_s is 5; no script.beats[] start_s or end_s is the "
            "same second",
        )

    def test_where_beats_overlap_the_first_to_run_across_the_second_is_named(
        self, edges: Run
    ) -> None:
        issue = one(edges(song_cut_at(0, 8) | OVERLAPPING))

        assert issue.message.endswith("it falls inside beat 'b1', from 0 s to 10 s.")

    def test_a_section_just_before_the_end_of_the_piece_still_needs_its_edge(
        self, edges: Run
    ) -> None:
        issue = one(edges(song_cut_at(0, 15.5)))

        assert "it falls inside beat 'b2', from 8 s to 16 s." in issue.message


class TestSectionsThatAskForNoEdge:
    @pytest.mark.parametrize("start", [16, 20, 16 - EPSILON / 2])
    def test_a_section_at_the_end_of_the_piece_or_after_it_plays_no_part(
        self, edges: Run, start: float
    ) -> None:
        assert edges(song_cut_at(0, TWO_BEATS_MEET_AT, start)) == []

    def test_a_section_a_hair_after_the_start_is_the_start(self, edges: Run) -> None:
        assert edges(song_cut_at(EPSILON / 2, TWO_BEATS_MEET_AT)) == []


class TestWhenThereIsNothingToJudge:
    def test_a_piece_that_is_not_a_music_video_is_skipped(self, edges: Run) -> None:
        assert skipped(lambda: edges()) == NOT_A_MUSIC_VIDEO

    def test_a_song_in_a_brief_of_another_family_is_left_to_the_rule_about_the_family(
        self, edges: Run
    ) -> None:
        edits = {"brief.song": song_of(16, sections_at(0, 5))}

        assert skipped(lambda: edges(edits)) == NOT_A_MUSIC_VIDEO

    def test_a_music_video_with_no_song_is_skipped(self, edges: Run) -> None:
        assert skipped(lambda: edges(music_video())) == NO_SONG

    @pytest.mark.parametrize("sections", [None, []], ids=["none recorded", "an empty list"])
    def test_a_song_with_no_sections_is_skipped(
        self, edges: Run, sections: list[Json] | None
    ) -> None:
        assert skipped(lambda: edges(music_video(song_of(16, sections)))) == NO_SECTIONS

    def test_a_script_map_with_no_beat_is_skipped(self, edges: Run) -> None:
        edits: Json = song_cut_at(0, TWO_BEATS_MEET_AT) | {"script.beats": []}

        assert skipped(lambda: edges(edits)) == NO_BEATS

    @pytest.mark.parametrize("starts", [(0,), (0, 16), (0, 20), (EPSILON / 2,)], ids=str)
    def test_a_song_whose_other_sections_are_not_inside_the_piece_is_skipped(
        self, edges: Run, starts: tuple[float, ...]
    ) -> None:
        assert skipped(lambda: edges(song_cut_at(*starts))) == NOTHING_INSIDE


class TestAtTheStagesOfTheCommand:
    def test_the_stage_that_writes_the_beats_warns_of_a_section_off_the_edges(
        self, write_cut: WriteCut
    ) -> None:
        package = write_cut("story", edits=song_cut_at(0, 5))

        _, report, _ = check_at(package, "--stage", "story")

        assert findings_of(report, "TIM-017") == [("brief.song.sections[1].start_s", "warning")]

    def test_the_whole_package_is_told_the_same_once(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut(None, edits=song_cut_at(0, 5)))

        assert findings_of(report, "TIM-017") == [("brief.song.sections[1].start_s", "warning")]

    def test_beats_that_meet_every_section_pass_the_stage_and_the_rule_ran(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(
            write_cut("story", edits=song_cut_at(0, TWO_BEATS_MEET_AT)), "--stage", "story"
        )

        ran = [entry["rule"] for entry in report["ran"]]
        assert (findings_of(report, "TIM-017"), "TIM-017" in ran) == ([], True)

    def test_the_rule_is_due_at_the_story_stage_and_still_to_come_at_the_brief(
        self, write_cut: WriteCut
    ) -> None:
        edits = song_cut_at(0, 5)
        _, at, _ = check_at(write_cut("story", edits=edits), "--stage", "story")
        _, earlier, _ = check_at(write_cut("brief", edits=edits), "--stage", "brief")

        assert ("TIM-017" in due(at), "TIM-017" in earlier["later"]) == (True, True)

    def test_a_piece_of_another_family_is_not_asked_for_an_edge(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut("story"), "--stage", "story")

        assert "TIM-017" not in due(report)
