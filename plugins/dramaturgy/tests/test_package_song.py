"""PKG-012: a music video records its song, and the sections of the song fit inside it."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import FixKind, Issue
from dramakit.package_song import song_sections
from dramakit.rules import Override, RuleRegistry, Tier
from issue_docs import one, paths
from package_docs import Json, MakeSubject
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture

Judge = Callable[..., list[Issue]]

MUSIC_VIDEO = {"brief.family": "music-video", "brief.structure_template": "song-map@1"}
SONG = {
    "file": "song.wav",
    "length_s": 150,
    "sections": [
        {"name": "intro", "start_s": 0},
        {"name": "verse", "start_s": 12.5},
        {"name": "chorus", "start_s": 40},
    ],
}
FIRST = "brief.song.sections[0].start_s"
SECOND = "brief.song.sections[1].start_s"
THIRD = "brief.song.sections[2].start_s"


@pytest.fixture
def judge(make_subject: MakeSubject) -> Judge:
    """Runs the check on a song of 150 s whose sections start at the given seconds."""

    def run(*starts: float, length: float = 150) -> list[Issue]:
        sections = [{"name": f"s{number}", "start_s": at} for number, at in enumerate(starts, 1)]
        song = {"file": "song.wav", "length_s": length, "sections": sections}
        return song_sections(make_subject({"brief.song": song}))

    return run


class TestASongThatFits:
    def test_sections_that_rise_from_the_start_and_end_inside_the_song_pass(
        self, make_subject: MakeSubject
    ) -> None:
        assert song_sections(make_subject({"brief.song": SONG})) == []

    def test_a_song_that_waits_for_its_sections_has_none_to_fit(
        self, make_subject: MakeSubject
    ) -> None:
        waiting = {"file": "song.wav", "length_s": 150}

        assert song_sections(make_subject({"brief.song": waiting})) == []

    def test_a_single_section_from_the_start_passes(self, judge: Judge) -> None:
        assert judge(0) == []

    def test_a_section_may_begin_a_moment_before_the_end(self, judge: Judge) -> None:
        assert judge(0, 149.5) == []

    def test_float_noise_at_the_start_is_forgiven(self, judge: Judge) -> None:
        assert judge(1e-9, 10) == []


class TestTheFirstSection:
    @pytest.mark.parametrize("start", [0.5, 5, 20, -3])
    def test_a_first_section_that_does_not_begin_at_the_start_is_flagged_at_its_start(
        self, judge: Judge, start: float
    ) -> None:
        assert paths(judge(start, 60)) == [FIRST]

    def test_the_finding_names_the_section_and_the_start_it_should_have(self, judge: Judge) -> None:
        issue = one(judge(5, 60))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "The first section 's1' starts at 5 s, not at the start of the song.",
            f"{FIRST} is 5, and the first section of a song starts at 0",
            FixKind.CREATIVE,
            "Start the first section at 0, or add an opening section that starts there.",
        )


class TestTheOrder:
    @pytest.mark.parametrize("start", [30, 12.5, 0])
    def test_a_section_that_is_not_after_the_one_before_is_flagged_at_its_start(
        self, judge: Judge, start: float
    ) -> None:
        assert paths(judge(0, 30, start)) == [THIRD]

    def test_the_finding_names_both_sections_and_both_starts(self, judge: Judge) -> None:
        issue = one(judge(0, 40, 25))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Section 's3' starts at 25 s, which is not after 's2' at 40 s.",
            f"{THIRD} is 25, and brief.song.sections[1].start_s is 40",
            FixKind.CREATIVE,
            "List the sections in the order the song plays them, each starting later than the "
            "one before.",
        )

    def test_only_the_place_where_the_order_breaks_is_flagged(self, judge: Judge) -> None:
        assert paths(judge(0, 30, 60, 45, 70)) == ["brief.song.sections[3].start_s"]

    def test_a_start_a_hair_after_the_one_before_is_float_noise_and_flagged(
        self, judge: Judge
    ) -> None:
        assert paths(judge(0, 30, 30 + 1e-9)) == [THIRD]

    def test_a_start_a_hundredth_of_a_second_after_the_one_before_passes(
        self, judge: Judge
    ) -> None:
        assert judge(0, 30, 30.01) == []


class TestTheReach:
    @pytest.mark.parametrize("start", [150, 150.5, 400])
    def test_a_section_at_or_beyond_the_end_is_flagged_at_its_start(
        self, judge: Judge, start: float
    ) -> None:
        assert paths(judge(0, start)) == [SECOND]

    def test_the_finding_names_the_section_and_the_length_of_the_song(self, judge: Judge) -> None:
        issue = one(judge(0, 151.5, length=150))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Section 's2' starts at 151.5 s, which is not inside the 150 s of the song.",
            f"{SECOND} is 151.5, and brief.song.length_s is 150",
            FixKind.CREATIVE,
            "Start the section before the end of the song, or correct the length of the song.",
        )

    def test_a_start_a_hair_before_the_end_is_the_end_and_flagged(self, judge: Judge) -> None:
        assert paths(judge(0, 150 - 1e-9)) == [SECOND]

    def test_the_length_that_ffprobe_measured_is_the_one_judged_against(self, judge: Judge) -> None:
        assert (judge(0, 100, length=120), paths(judge(0, 100, length=90))) == ([], [SECOND])


class TestSeveralFaults:
    def test_every_fault_is_reported_in_the_order_of_the_sections(self, judge: Judge) -> None:
        assert paths(judge(5, 3, 300)) == [FIRST, SECOND, THIRD]

    def test_a_section_that_is_out_of_order_and_beyond_the_end_is_flagged_for_both(
        self, judge: Judge
    ) -> None:
        messages = [issue.message for issue in judge(0, 400, 300)]

        assert messages == [
            "Section 's2' starts at 400 s, which is not inside the 150 s of the song.",
            "Section 's3' starts at 300 s, which is not after 's2' at 400 s.",
            "Section 's3' starts at 300 s, which is not inside the 150 s of the song.",
        ]


class TestNoSong:
    def test_a_brief_without_a_song_is_flagged_at_the_song(self, make_subject: MakeSubject) -> None:
        issue = one(song_sections(make_subject()))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind) == (
            "brief.song",
            "The brief is for a music video and records no song.",
            "brief.song is not set, and a music video follows the song that the user supplies",
            FixKind.CREATIVE,
        )

    def test_the_fix_names_what_to_record(self, make_subject: MakeSubject) -> None:
        issue = one(song_sections(make_subject()))

        assert issue.suggested_fix == (
            "Record the song in brief.song: its file and its length, with its sections once the "
            "user gives them."
        )


class TestWhereTheRuleApplies:
    def test_it_is_a_structural_invariant_of_drama_brief_for_music_videos_alone(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [rule] = [each for each in shipped_registry.rules if each.id == "PKG-012"]

        assert (rule.tier, rule.override, rule.skill, rule.applies_to) == (
            Tier.STRUCTURAL,
            Override.NEVER,
            "drama-brief",
            ("music-video",),
        )

    def test_a_narrative_piece_is_not_asked_for_a_song(self, write_cut: WriteCut) -> None:
        status, report, _ = check_at(write_cut("brief"), "--stage", "brief")

        assert (status, "PKG-012" in {each["rule"] for each in report["ran"]}) == (0, False)

    def test_a_music_video_without_a_song_is_refused_at_the_brief_stage(
        self, write_cut: WriteCut
    ) -> None:
        _, report, _ = check_at(write_cut("brief", edits=MUSIC_VIDEO), "--stage", "brief")

        [finding] = [each for each in report["findings"] if each["rule"] == "PKG-012"]
        assert (finding["severity"], finding["tier"], finding["path"]) == (
            "error",
            "structural_invariant",
            "brief.song",
        )

    def test_a_music_video_with_a_song_that_fits_passes_the_rule(self, write_cut: WriteCut) -> None:
        edits: Json = {**MUSIC_VIDEO, "brief.song": SONG}

        _, report, _ = check_at(write_cut("brief", edits=edits), "--stage", "brief")

        assert "PKG-012" in {each["rule"] for each in report["ran"]}
        assert [each for each in report["findings"] if each["rule"] == "PKG-012"] == []

    def test_a_music_video_whose_sections_run_backwards_is_refused_at_the_section(
        self, write_cut: WriteCut
    ) -> None:
        backwards = {**SONG, "sections": [{"name": "a", "start_s": 0}, {"name": "b", "start_s": 0}]}
        edits: Json = {**MUSIC_VIDEO, "brief.song": backwards}

        _, report, _ = check_at(write_cut("brief", edits=edits), "--stage", "brief")

        assert [each["path"] for each in report["findings"] if each["rule"] == "PKG-012"] == [
            SECOND
        ]
