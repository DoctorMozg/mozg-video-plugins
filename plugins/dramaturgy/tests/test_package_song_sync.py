"""SHT-053: a take made against the song sits inside the song and keeps it in time."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from budget_docs import shots_made
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.check_package import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.package_song_sync import song_sync
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from package_docs import music_video, song_of
from take_docs import reuse_of, windowed

FRAME = 1 / 24


def keep(old: object) -> object:
    """An edit that leaves what the example holds as it is, where the base edit would drop it."""
    return old


# H3 Max takes a song on its text-to-video endpoint; no plate keeps the shots on that endpoint.
H3_MUSIC_VIDEO = {
    **music_video(song_of(16)),
    "brief.generator_profile": "h3-max@1",
    "assets": [],
}


def synced(first: float = 0, last: float = 4, take_s: int = 8) -> dict[str, object]:
    """A take of `take_s` seconds made against the song, of which `first` to `last` plays."""
    return windowed(first, last, take_s=take_s, song_sync=True)


def judged(
    make_subject: MakeSubject,
    *shots: Mapping[str, object],
    edits: Mapping[str, object] | None = None,
    catalog: Catalog | None = None,
) -> list[Issue]:
    done = {**H3_MUSIC_VIDEO, "shots": shots_made(*shots), **(edits or {})}
    return song_sync(make_subject(done, catalog=catalog))


class TestATakeThatHolds:
    def test_a_take_that_starts_the_song_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, synced()) == []

    def test_a_take_that_starts_later_in_the_song_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, {}, synced()) == []

    def test_a_take_that_ends_with_the_song_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, {}, synced(take_s=12)) == []

    def test_windows_of_the_take_that_play_where_the_song_reaches_them_hold(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced(take_s=12), {}, reuse_of("s01", 8, 12)) == []

    def test_a_window_less_than_a_frame_off_the_anchor_holds(
        self, make_subject: MakeSubject
    ) -> None:
        late = {"planned_s": 4 + 0.5 * FRAME}

        assert judged(make_subject, synced(take_s=12), late, reuse_of("s01", 8, 12)) == []

    def test_a_window_exactly_a_frame_off_the_anchor_holds(self, make_subject: MakeSubject) -> None:
        late = {"planned_s": 4 + FRAME}

        assert judged(make_subject, synced(take_s=12), late, reuse_of("s01", 8, 12)) == []

    def test_a_take_that_is_the_whole_song_holds(self, make_subject: MakeSubject) -> None:
        whole = windowed(0, 4, take_s=16, song_sync=True)

        assert judged(make_subject, whole) == []


class TestATakeOutOfTime:
    def test_a_window_two_frames_late_is_told_at_its_in_point(
        self, make_subject: MakeSubject
    ) -> None:
        late = {"planned_s": 4 + 2 * FRAME}

        issue = one(judged(make_subject, synced(take_s=12), late, reuse_of("s01", 8, 12)))

        assert (issue.path, issue.message) == (
            "shots[2].in_s",
            "Shot s03 shows the take of s01 from 8 s, so it must play at 8 s to keep the song in "
            "time, but it plays at 8.08333 s.",
        )

    def test_a_window_that_plays_early_is_told_the_same_way(
        self, make_subject: MakeSubject
    ) -> None:
        short = {"planned_s": 3.5}

        issue = one(judged(make_subject, synced(take_s=12), short, reuse_of("s01", 8, 12)))

        assert issue.message.endswith(
            "it must play at 8 s to keep the song in time, but it plays at 7.5 s."
        )

    def test_the_finding_says_where_the_window_sits_and_how_to_mend_it(
        self, make_subject: MakeSubject
    ) -> None:
        late = {"planned_s": 5}

        issue = one(judged(make_subject, synced(take_s=12), late, reuse_of("s01", 8, 12)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].in_s is 8 and the shot starts at 9 s; the take of s01 is anchored at 0 s of "
            "the song, and a window keeps the anchor within one frame, 0.0417 s",
            FixKind.CREATIVE,
            "Play the shot at 8 s, or start its window at 9 s of the take.",
        )

    def test_every_window_out_of_time_is_told_in_the_order_they_play(
        self, make_subject: MakeSubject
    ) -> None:
        shots = (synced(take_s=12), {"planned_s": 5}, reuse_of("s01", 4, 6), reuse_of("s01", 9, 11))

        assert paths(judged(make_subject, *shots)) == ["shots[2].in_s", "shots[3].in_s"]


class TestATakeOutsideTheSong:
    def test_a_take_that_would_start_before_the_song_is_told_at_the_flag(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {}, synced(6, 8, take_s=8)))

        assert (issue.path, issue.message) == (
            "shots[1].song_sync",
            "The take of shot s02 would start at -2 s of the song, before the song begins.",
        )

    def test_a_take_that_runs_past_the_song_is_told_where_it_ends(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, {}, {}, {}, synced(take_s=8)))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[3].song_sync",
            "The take of shot s04 runs from 12 s to 20 s of the song, which lasts 16 s.",
            "shots[3].song_sync is true; the take starts at 12 s of the song and shots[3].take_s "
            "makes it 8 s long, and brief.song.length_s is 16",
        )

    def test_a_take_with_no_take_s_is_as_long_as_the_shot_plays(
        self, make_subject: MakeSubject
    ) -> None:
        plain = {"song_sync": True}

        issue = one(judged(make_subject, {}, {}, {}, {}, plain, edits={"brief.song": song_of(18)}))

        assert issue.quote.endswith(
            "shots[4].planned_s makes it 4 s long, and brief.song.length_s is 18"
        )

    def test_a_take_one_second_short_of_the_end_holds_and_one_over_is_told(
        self, make_subject: MakeSubject
    ) -> None:
        song = {"brief.song": song_of(20)}

        assert (
            judged(make_subject, {}, {}, {}, synced(take_s=8), edits=song),
            paths(judged(make_subject, {}, {}, {}, synced(take_s=9), edits=song)),
        ) == ([], ["shots[3].song_sync"])


class TestAShotThatIsNoMusicVideo:
    def test_a_shot_made_against_the_song_in_another_family_is_told(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced(), edits={"brief.family": "social"}))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].song_sync",
            "Shot s01 is made against the song, but the brief is for a 'social' piece, and only "
            "a music video has a song.",
            "shots[0].song_sync is true while brief.family is 'social'",
        )

    def test_a_music_video_that_records_no_song_is_told(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, synced(), edits={"brief.song": None}))

        assert (issue.path, issue.message) == (
            "shots[0].song_sync",
            "Shot s01 is made against the song, and the brief records none.",
        )

    def test_nothing_more_is_said_of_a_take_that_has_no_song_to_lie_in(
        self, make_subject: MakeSubject
    ) -> None:
        assert len(judged(make_subject, {}, {}, synced(take_s=30), edits={"brief.song": None})) == 1


class TestARequestThatCannotCarryTheSong:
    def test_a_generator_with_no_song_field_is_told_that_it_takes_none(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            judged(make_subject, synced(), edits={"brief.generator_profile": "seedance-2.5@1"})
        )

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[0].song_sync",
            "Shot s01 is made against the song, and seedance-2.5 takes no song in its "
            "text-to-video request.",
            "Choose a generator profile whose endpoint takes a song, or take song_sync out of "
            "the shot.",
        )

    def test_a_shot_that_sends_a_plate_goes_to_the_endpoint_that_takes_no_song(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced(), edits={"assets": keep}))

        assert (issue.message, issue.quote) == (
            "Shot s01 is made against the song but sends the plate of harbour, and a request with "
            "references goes to an endpoint of h3-max that takes no song.",
            "shots[0].song_sync is true and the request of the shot sends the plate of harbour to "
            "minimax/h3-max/reference-to-video, which has no target audio field",
        )

    def test_every_source_of_a_reference_is_named(self, make_subject: MakeSubject) -> None:
        shot = synced() | {"transition": "continuous"}

        issue = one(judged(make_subject, shot, edits={"assets": keep}))

        assert issue.message.startswith(
            "Shot s01 is made against the song but sends the plate of harbour and the end of the "
            "clip before it, and "
        )

    def test_a_voice_line_is_no_reference_where_the_generator_takes_it_as_target_audio(
        self, make_subject: MakeSubject
    ) -> None:
        shot = synced() | {"audio_content": "speech_lipsync"}

        issue = one(judged(make_subject, shot, edits={"assets": keep}))

        assert issue.message.startswith(
            "Shot s01 is made against the song but sends the plate of harbour, and "
        )

    def test_a_shot_on_a_first_frame_keeps_its_plates_and_goes_to_image_to_video(
        self, make_subject: MakeSubject
    ) -> None:
        shot = synced() | {"first_frame": "frame-1"}

        assert judged(make_subject, shot, edits={"assets": keep}) == []

    def test_a_shot_on_a_first_frame_is_told_when_image_to_video_takes_no_song(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        h3 = next(each for each in shipped_catalog.profiles.generators if each.name == "h3-max")
        fields = replace(h3.request.target_audio, image_to_video=None)
        catalog = with_generator(
            shipped_catalog, "h3-max", request=replace(h3.request, target_audio=fields)
        )
        shot = synced() | {"first_frame": "frame-1"}

        issue = one(judged(make_subject, shot, catalog=catalog))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].song_sync",
            "Shot s01 is made against the song, and h3-max takes no song in its image-to-video "
            "request.",
            "shots[0].song_sync is true; the request row of h3-max names no target audio field "
            "for minimax/h3-max/image-to-video",
        )

    def test_a_first_frame_does_not_help_a_generator_that_takes_no_song_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        shot = synced() | {"first_frame": "frame-1"}
        edits = {"brief.generator_profile": "seedance-2.5@1", "assets": keep}

        issue = one(judged(make_subject, shot, edits=edits))

        assert issue.message.endswith("seedance-2.5 takes no song in its image-to-video request.")

    def test_a_shot_with_no_plate_goes_to_the_endpoint_that_takes_the_song(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced()) == []

    def test_a_brief_that_names_no_generator_is_told_nothing_of_the_endpoint(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced(), edits={"brief.generator_profile": None}) == []


class TestWhenThereIsNothingToJudge:
    def test_a_package_with_no_take_made_against_the_song_has_nothing_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: song_sync(make_subject())) == (
            "no shot of the package is made against the song"
        )

    def test_the_check_is_the_one_the_rule_names(self) -> None:
        assert EVALUATORS["package.song_sync"] is song_sync
