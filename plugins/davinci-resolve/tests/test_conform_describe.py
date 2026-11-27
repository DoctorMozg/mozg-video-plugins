"""The plan as text for the approval gate: what the timeline will hold, and what stops it."""

from __future__ import annotations

from typing import Any

import pytest
from conform_model_docs import (
    bed_stem,
    caption,
    dissolving,
    empty_plan,
    finding,
    gap_segment,
    insert_file,
    insert_lane,
    insert_placement,
    make_plan,
    marker,
    music_track,
    picture_file,
    project,
    shot_segment,
    skipped_insert,
    skipped_shot,
    sound_file,
)
from dvrkit.conform_describe import by_code
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import StemPlacement
from dvrkit.manifest_checks import Finding

GOLDEN = """\
Conform plan: Harbour, 720x1280 at 24 fps, audio 48000 Hz
Manifest: mf-1 (/work/manifest.json)
Prepare report: /work/prepare_report.json
Made 2026-10-19T09:30:00Z; times count from the start of the timeline.

READY: nothing blocks this plan.

Pictures: 00:00:08:00 (192 frames), 1 shot placed, 1 gap, 1 skipped
  00:00:00:00  s01  96 frames  s01.mov frames 0-96
  00:00:04:00  s02  96 frames  GAP status_missing, wanted hold, planned as black
  skipped s03: status_planned

Audio tracks
  A1  the sound of the pictures
  A2  music 1
      bed  00:00:00:00-00:00:08:00

Captions: 1
  00:00:00:10-00:00:03:08  Hello.

Markers: 1
  00:00:04:00  Red  GAP s02

Warnings: 1
  warn status_missing /shots/1: shot s02 has no file
"""


def blocked_plan(count: int = 1) -> ConformPlan:
    stops = tuple(
        finding(
            "fail", code="must_unavailable", path=f"/shots/{n}", message=f"shot g0{n} is a must"
        )
        for n in range(count)
    )
    return make_plan(findings=(finding(), *stops))


class TestWholePlan:
    def test_a_plan_reads_as_the_text_the_approver_sees(self) -> None:
        assert make_plan().describe() == GOLDEN

    def test_the_text_ends_with_a_single_newline(self) -> None:
        text = make_plan().describe()
        assert text.endswith("\n")
        assert not text.endswith("\n\n")

    def test_an_empty_plan_says_so_in_every_section(self) -> None:
        text = empty_plan().describe()
        assert "Pictures: 00:00:00:00 (0 frames), 0 shots placed, 0 gaps, 0 skipped" in text
        assert "Captions: 0" in text
        assert "Markers: 0" in text
        assert "Warnings: 0" in text

    def test_the_fit_of_pictures_of_another_size_is_named_in_the_head(self) -> None:
        text = make_plan(project=project(fit="crop")).describe()

        assert text.splitlines()[0] == (
            "Conform plan: Harbour, 720x1280 at 24 fps, audio 48000 Hz, "
            "pictures of another size: crop"
        )

    def test_the_take_sound_is_named_in_the_head(self) -> None:
        text = make_plan(project=project(take_sound="by_content")).describe()

        assert text.splitlines()[0].endswith("audio 48000 Hz, take sound: by_content")

    def test_a_project_without_a_name_is_called_unnamed(self) -> None:
        text = make_plan(project=project(name=None)).describe()
        assert text.startswith("Conform plan: (unnamed), 720x1280")

    def test_a_plan_made_without_a_report_says_none(self) -> None:
        assert "Prepare report: none" in make_plan(prepared=None).describe().splitlines()


class TestVerdict:
    def test_a_plan_without_failures_is_ready(self) -> None:
        assert "READY: nothing blocks this plan." in make_plan().describe()
        assert "BLOCKED" not in make_plan().describe()

    def test_a_blocked_plan_names_each_blocker_with_its_code_place_and_message(self) -> None:
        text = blocked_plan().describe()
        assert "BLOCKED by 1 problem; apply refuses it until fixed:" in text
        assert "  fail must_unavailable /shots/0: shot g00 is a must" in text
        assert "READY" not in text

    def test_several_blockers_of_one_code_are_counted_on_one_line(self) -> None:
        text = blocked_plan(2).describe()
        assert "BLOCKED by 2 problems" in text
        assert (
            "  fail must_unavailable (2) /shots/0: shot g00 is a must; also at /shots/1\n" in text
        )

    def test_the_blockers_come_before_the_pictures(self) -> None:
        text = blocked_plan().describe()
        assert text.index("BLOCKED") < text.index("Pictures:")

    def test_a_blocker_about_the_whole_plan_has_no_path(self) -> None:
        plan = make_plan(findings=(finding("fail", code="report_stale", path=""),))
        assert "  fail report_stale (plan): " in plan.describe()


class TestPictures:
    def test_a_gap_that_wanted_black_has_no_note_about_the_wish(self) -> None:
        plan = make_plan(segments=(shot_segment(), gap_segment(wanted_fallback="black")))
        assert "  00:00:04:00  s02  96 frames  GAP status_missing\n" in plan.describe()

    def test_a_gap_that_wanted_a_title_says_it_was_planned_as_black(self) -> None:
        plan = make_plan(segments=(shot_segment(), gap_segment(wanted_fallback="title")))
        assert "GAP status_missing, wanted title, planned as black" in plan.describe()

    def test_starts_are_timecodes_at_the_rate_of_the_project(self) -> None:
        plan = make_plan(
            project=project(timeline_fps=30),
            segments=(shot_segment(frames=45, source_out=45), gap_segment(start_frame=45)),
            stems=(),
            markers=(),
            captions=(),
        )
        assert "  00:00:01:15  s02  96 frames" in plan.describe()

    def test_the_file_is_shown_by_its_name_and_not_its_folder(self) -> None:
        media = (picture_file(path="/deep/in/some folder/Prise №1.mov"), sound_file())
        assert "Prise №1.mov frames 0-96" in make_plan(media=media).describe()

    def test_the_counts_use_the_singular_for_one(self) -> None:
        assert "1 shot placed, 1 gap, 1 skipped" in make_plan().describe()

    @pytest.mark.parametrize(
        ("own", "tail"),
        [
            ({"muted": True}, "  own sound muted"),
            ({"muted": False}, ""),
            ({"muted": None}, ""),
            (
                {"muted": False, "audio_unstated": True},
                "  audio content not stated: own sound kept",
            ),
        ],
    )
    def test_a_shot_whose_own_sound_is_muted_or_kept_unstated_says_so(
        self, own: dict[str, Any], tail: str
    ) -> None:
        plan = make_plan(segments=(shot_segment(**own), gap_segment()))

        assert f"  00:00:00:00  s01  96 frames  s01.mov frames 0-96{tail}\n" in plan.describe()

    def test_a_shot_that_dissolves_in_says_over_how_many_frames(self) -> None:
        line = "  00:00:04:00  s02  96 frames  s02.mov frames 12-108  dissolves in over 2 frames\n"

        assert line in dissolving(2).describe()

    def test_a_dissolve_comes_before_the_note_on_own_sound(self) -> None:
        assert "12-108  dissolves in over 2 frames  own sound muted\n" in (
            dissolving(2, muted=True).describe()
        )

    def test_the_counts_use_the_plural_for_other_numbers(self) -> None:
        plan = make_plan(
            segments=(shot_segment(), gap_segment(), gap_segment(shot_id="s04", start_frame=192)),
            stems=(),
            captions=(),
            markers=(),
            skipped=(),
        )
        assert "1 shot placed, 2 gaps, 0 skipped" in plan.describe()


class TestTracksAndText:
    def test_stems_are_listed_under_their_track_with_their_span(self) -> None:
        plan = make_plan(
            media=(picture_file(), sound_file(), sound_file(key="stem:narr")),
            audio_tracks=(
                music_track(index=2, kind="voice", lane=0),
                music_track(index=3, kind="music", lane=0),
            ),
            stems=(
                bed_stem(
                    stem_id="narr",
                    kind="voice",
                    media_key="stem:narr",
                    track=2,
                    source_out=77,
                    start_frame=10,
                ),
                bed_stem(track=3),
            ),
        )
        text = plan.describe()
        assert "  A2  voice 1\n      narr  00:00:00:10-00:00:03:15\n" in text
        assert "  A3  music 1\n      bed  00:00:00:00-00:00:08:00\n" in text

    def test_a_second_lane_of_a_kind_counts_from_one(self) -> None:
        plan = make_plan(
            audio_tracks=(music_track(), music_track(index=3, lane=1)),
            stems=(bed_stem(), bed_stem(stem_id="b", track=3)),
        )
        assert "  A3  music 2\n      b  " in plan.describe()

    def test_a_plan_without_stems_still_names_the_track_of_the_pictures(self) -> None:
        text = make_plan(audio_tracks=(), stems=()).describe()
        assert "Audio tracks\n  A1  the sound of the pictures\n\nCaptions" in text

    def test_a_long_caption_is_cut_to_one_line(self) -> None:
        plan = make_plan(captions=(caption(text="word " * 40),))
        line = next(line for line in plan.describe().splitlines() if "00:00:00:10-" in line)
        assert line.endswith("…")
        assert len(line.split("  ")[-1]) == 60

    def test_a_caption_with_a_line_break_is_shown_on_one_line(self) -> None:
        plan = make_plan(captions=(caption(text="first\nsecond"),))
        assert "first second" in plan.describe()

    def test_markers_are_listed_with_their_colour_and_name(self) -> None:
        plan = make_plan(
            markers=(marker(frame=0, color="Yellow", name="TEXT title", duration=10), marker())
        )
        text = plan.describe()
        assert "  00:00:00:00  Yellow  TEXT title\n" in text
        assert "  00:00:04:00  Red  GAP s02\n" in text

    @pytest.mark.parametrize("count", [0, 1, 3])
    def test_warnings_are_counted_and_listed(self, count: int) -> None:
        plan = make_plan(findings=tuple(finding(code=f"w{n}") for n in range(count)))
        text = plan.describe()
        assert f"Warnings: {count}" in text
        assert text.count("  warn w") == count

    def test_a_warning_about_the_whole_plan_has_no_path(self) -> None:
        plan = make_plan(findings=(finding(code="stale_used", path=""),))
        assert "  warn stale_used (plan): " in plan.describe()

    def test_blockers_are_not_repeated_among_the_warnings(self) -> None:
        text = blocked_plan().describe()
        assert text.count("must_unavailable") == 1


def voice_over(
    stem_id: str = "narr",
    start: int = 10,
    frames: int = 77,
    **changes: Any,  # noqa: ANN401
) -> StemPlacement:
    """A voice stem on A3, one above the bed's priority."""
    fields: dict[str, Any] = {
        "stem_id": stem_id,
        "kind": "voice",
        "media_key": f"stem:{stem_id}",
        "track": 3,
        "start_frame": start,
        "source_out": frames,
        "duck_priority": 3,
    }
    return bed_stem(**{**fields, **changes})


def dipping_plan(*stems: StemPlacement, bed: StemPlacement | None = None) -> ConformPlan:
    """The bed on A2 under the given stems on A3, each with a file of its own."""
    files = tuple(
        sound_file(key=each.media_key, path=f"/work/{each.stem_id}.wav") for each in stems
    )
    return make_plan(
        media=(picture_file(), sound_file(), *files),
        audio_tracks=(music_track(), music_track(index=3, kind="voice")),
        stems=(bed or bed_stem(), *stems),
    )


class TestStemDips:
    """A stem that should dip under a higher stem and has no bed is named, carried, not applied."""

    def test_a_bed_without_a_baked_bed_names_where_it_should_dip(self) -> None:
        text = dipping_plan(voice_over()).describe()

        assert (
            "      bed  00:00:00:00-00:00:08:00  dips under a higher stem at "
            "00:00:00:10-00:00:03:15 (carried, not applied)\n" in text
        )

    def test_the_stem_on_top_carries_no_note(self) -> None:
        assert "      narr  00:00:00:10-00:00:03:15\n" in dipping_plan(voice_over()).describe()

    def test_a_placed_bed_says_so_and_names_no_dip(self) -> None:
        text = dipping_plan(voice_over(), bed=bed_stem(ducked=True)).describe()

        assert "      bed  00:00:00:00-00:00:08:00  ducked bed\n" in text
        assert "carried, not applied" not in text

    @pytest.mark.parametrize(
        ("bed", "voice"),
        [
            pytest.param({}, {"duck_priority": None}, id="voice-without-priority"),
            pytest.param({}, {"duck_priority": 2}, id="equal"),
            pytest.param({}, {"duck_priority": 1}, id="voice-below"),
            pytest.param({"duck_priority": None}, {}, id="bed-without-priority"),
            pytest.param({}, {"start": 100, "frames": 50}, id="touching"),
        ],
    )
    def test_a_bed_with_no_higher_stem_over_it_has_no_note(
        self, bed: dict[str, Any], voice: dict[str, Any]
    ) -> None:
        plan = dipping_plan(voice_over(**voice), bed=bed_stem(source_out=100, **bed))

        assert "      bed  00:00:00:00-00:00:04:04\n" in plan.describe()

    def test_past_five_windows_the_rest_are_counted(self) -> None:
        lines = (voice_over(f"v{n}", start=30 * n, frames=10) for n in range(6))

        text = dipping_plan(*lines).describe()

        assert "00:00:05:00-00:00:05:10 and 1 more (carried, not applied)\n" in text


def warned(*places: str, code: str = "colour_untagged") -> tuple[Finding, ...]:
    """One warning of `code` at each place, its message naming the place."""
    return tuple(finding(code=code, path=path, message=f"untagged at {path}") for path in places)


def warning_lines(*findings: Finding) -> list[str]:
    text = make_plan(findings=findings).describe()
    return text.split("Warnings: ")[1].splitlines()


class TestFolding:
    def test_warnings_of_one_code_read_as_one_counted_line_naming_the_other_places(self) -> None:
        lines = warning_lines(*warned("/shots/0", "/shots/1", "/shots/2"))

        assert lines == [
            "3",
            "  warn colour_untagged (3) /shots/0: untagged at /shots/0; also at /shots/1, /shots/2",
        ]

    def test_past_five_other_places_the_rest_are_counted(self) -> None:
        (_, line) = warning_lines(*warned(*(f"/shots/{n}" for n in range(8))))

        assert line.endswith("also at /shots/1, /shots/2, /shots/3, /shots/4, /shots/5 and 2 more")

    def test_a_place_named_twice_is_listed_once(self) -> None:
        (_, line) = warning_lines(*warned("/shots/0", "/shots/1", "/shots/0", "/shots/1"))

        assert line.endswith("(4) /shots/0: untagged at /shots/0; also at /shots/1")

    def test_one_place_for_every_finding_names_no_other(self) -> None:
        whole = finding(path="", message="the report is old")
        (_, line) = warning_lines(whole, whole)

        assert line == "  warn status_missing (2) (plan): the report is old"

    def test_codes_keep_the_order_of_their_first_finding(self) -> None:
        findings = (*warned("/shots/0"), *warned("/stems/0", code="stem_trimmed"), *warned("/a"))

        assert [line.split(" (")[0] for line in warning_lines(*findings)[1:]] == [
            "  warn colour_untagged",
            "  warn stem_trimmed /stems/0: untagged at /stems/0",
        ]

    def test_a_code_at_two_levels_is_two_lines(self) -> None:
        stop = finding("fail", code="colour_untagged", path="/shots/1", message="stops")
        text = make_plan(findings=(*warned("/shots/0"), stop)).describe()

        assert "  fail colour_untagged /shots/1: stops\n" in text
        assert "  warn colour_untagged /shots/0: untagged at /shots/0\n" in text


class TestByCode:
    def test_groups_share_a_level_and_a_code(self) -> None:
        first, second, third = warned("/a", "/b", "/c")
        other = finding(code="stem_trimmed")

        assert by_code((first, other, second, third)) == [(first, second, third), (other,)]

    def test_no_findings_make_no_groups(self) -> None:
        assert by_code(()) == []

    @pytest.mark.parametrize(
        ("findings", "said"),
        [("ab", "a sequence"), ({"a": 1}, "a sequence"), ((finding(), "x"), "only findings")],
        ids=["text", "mapping", "stranger"],
    )
    def test_anything_but_a_sequence_of_findings_is_refused(
        self, findings: object, said: str
    ) -> None:
        with pytest.raises(ValueError, match=f"findings must (be|hold) {said}"):
            by_code(findings)  # type: ignore[arg-type]


def stacked_plan() -> ConformPlan:
    """Three inserts: one under, one adding its sound on A3, one playing instead; one left out."""
    named = (insert_file(key=f"shot:i0{n}", path=f"/work/media/i0{n}.mov") for n in (1, 2, 3))
    files = (picture_file(), sound_file(), *named)
    inserts = (
        insert_placement(),
        insert_placement(
            shot_id="i02",
            media_key="shot:i02",
            track=3,
            start_frame=48,
            sound="add",
            sound_track=3,
        ),
        insert_placement(
            shot_id="i03",
            media_key="shot:i03",
            start_frame=100,
            frames=12,
            source_out=12,
            sound="own",
            sound_track=1,
        ),
    )
    return make_plan(
        media=files,
        inserts=inserts,
        audio_tracks=(music_track(), insert_lane()),
        skipped=(skipped_shot(), skipped_insert()),
    )


class TestInserts:
    def test_a_plan_without_inserts_has_no_section_for_them(self) -> None:
        text = make_plan().describe()

        assert "Inserts" not in text
        assert "V2" not in text

    def test_each_insert_is_listed_with_its_track_start_and_what_it_does_to_the_sound(self) -> None:
        text = stacked_plan().describe()

        assert "Inserts: 3 placed over the pictures, 1 left out\n" in text
        assert "  00:00:01:00  i01  V2  48 frames  i01.mov frames 0-48  the sound under" in text
        assert (
            "  00:00:02:00  i02  V3  48 frames  i02.mov frames 0-48  its sound is added on A3"
            in text
        )
        assert (
            "  00:00:04:04  i03  V2  12 frames  i03.mov frames 0-12  its sound plays instead"
            in text
        )

    def test_an_insert_left_out_is_listed_with_its_reason_apart_from_the_shots_skipped(
        self,
    ) -> None:
        text = stacked_plan().describe()

        assert "  left out i09: insert_past_end\n" in text
        assert "  skipped s03: status_planned\n" in text
        assert "skipped i09" not in text

    def test_the_picture_counts_do_not_count_inserts(self) -> None:
        assert "1 shot placed, 1 gap, 1 skipped" in stacked_plan().describe()

    def test_the_lane_of_the_added_sound_is_listed_with_its_span(self) -> None:
        text = stacked_plan().describe()

        assert "  A3  insert 1\n      i02  00:00:02:00-00:00:04:00\n" in text

    def test_a1_says_where_it_is_cut_for_an_own_insert(self) -> None:
        assert "  A1  the sound of the pictures, cut under i03\n" in stacked_plan().describe()

    def test_a1_is_plain_when_no_insert_plays_instead(self) -> None:
        assert "  A1  the sound of the pictures\n" in make_plan().describe()

    @pytest.mark.parametrize(
        ("mode", "says"),
        [
            ("add", "its file has no sound, so nothing is added"),
            ("own", "the sound under it is cut and stays silent: its file has no sound"),
        ],
    )
    def test_an_insert_whose_file_has_no_sound_says_so(self, mode: str, says: str) -> None:
        silent = insert_file(has_audio=False, audio_codec=None, audio_rate=None)
        plan = make_plan(
            media=(picture_file(), sound_file(), silent),
            inserts=(insert_placement(sound=mode),),
        )

        assert says in plan.describe()
