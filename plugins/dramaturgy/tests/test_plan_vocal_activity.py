"""SHT-071: a face that sings or lip-syncs over the song does so where its voice sings."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from budget_docs import shots_made
from dramakit.findings import FixKind, Issue
from dramakit.plan_vocal_activity import OVERHANG_S, vocal_windows
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from package_docs import Json, music_video, song_of
from take_docs import windowed

# A song of 16 s whose voice sings to 6 s, pauses for 2 s and sings again to the end.
PAUSED: list[Json] = [{"from_s": 0, "to_s": 6}, {"from_s": 8, "to_s": 16}]
PLAIN: dict[str, object] = {}
SINGS = windowed(0, 4, take_s=4, song_sync=True)
SPEAKS = {"audio_content": "speech_lipsync"}


def judged(
    make_subject: MakeSubject,
    *shots: Mapping[str, object],
    sung: list[Json] | None = PAUSED,
) -> list[Issue]:
    """SHT-071 over a music video of 4 s shots made from these changes, under the song above."""
    song = song_of(16)
    if sung is not None:
        song["vocal_activity"] = sung
    return vocal_windows(make_subject({**music_video(song), "shots": shots_made(*shots)}))


class TestAFaceOverTheVoice:
    def test_a_sung_shot_inside_a_sung_stretch_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, SINGS, PLAIN, PLAIN, SINGS) == []

    def test_a_window_may_reach_a_breath_past_the_stretch(self, make_subject: MakeSubject) -> None:
        sung = [{"from_s": OVERHANG_S, "to_s": 16}]

        assert judged(make_subject, SINGS, sung=sung) == []

    def test_a_shot_without_a_face_that_performs_may_play_over_the_pause(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, SINGS, PLAIN) == []


class TestAFaceOverAPause:
    def test_a_window_across_a_two_second_pause_is_flagged_at_its_sync(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, PLAIN, SINGS))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind) == (
            "shots[1].song_sync",
            "Shot s02 sings with the song over 4 s to 8 s of the song, which no one stretch of "
            "the voice holds, so the lips move where the song has no voice.",
            "shots[1].song_sync makes the face perform from 4 s to 8 s of the song; the voice "
            "sings there 0 to 6 s (brief.song.vocal_activity), and a window may reach 0.25 s "
            "past a sung stretch",
            FixKind.CREATIVE,
        )

    def test_a_lip_synced_line_over_the_pause_is_flagged_at_its_audio(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, PLAIN, SPEAKS))

        assert (issue.path, issue.message.split(" over ")[0]) == (
            "shots[1].audio_content",
            "Shot s02 lip-syncs a line",
        )

    def test_a_window_that_spans_two_stretches_is_flagged_though_both_are_sung(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, PLAIN, windowed(0, 8, take_s=8, song_sync=True)))

        assert "the voice sings there 0 to 6 s and 8 to 16 s" in issue.quote

    def test_a_window_a_hair_past_the_breath_is_flagged(self, make_subject: MakeSubject) -> None:
        sung = [{"from_s": OVERHANG_S + 0.01, "to_s": 16}]

        assert paths(judged(make_subject, SINGS, sung=sung)) == ["shots[0].song_sync"]

    def test_a_song_with_no_voice_flags_every_face_that_performs(
        self, make_subject: MakeSubject
    ) -> None:
        found = judged(make_subject, SINGS, PLAIN, SPEAKS, sung=[])

        assert paths(found) == ["shots[0].song_sync", "shots[2].audio_content"]
        assert "the voice sings there nowhere" in found[0].quote

    def test_a_window_of_a_longer_take_is_read_in_song_seconds(
        self, make_subject: MakeSubject
    ) -> None:
        # Shown from 2 s of a take whose slice starts at 6 s, s03 plays 8 to 12 s of the song.
        late = windowed(2, 6, take_s=6, song_sync=True)

        assert judged(make_subject, PLAIN, PLAIN, late) == []


class TestWhenThereIsNothingToJudge:
    @pytest.mark.parametrize(
        ("edits", "reason"),
        [
            ({}, "the brief records no song"),
            (music_video(song_of(16)), "nobody measured where the voice of the song sings"),
        ],
        ids=["no song", "no measure of the voice"],
    )
    def test_a_song_unmeasured_is_skipped(
        self, make_subject: MakeSubject, edits: Json, reason: str
    ) -> None:
        assert skipped(lambda: vocal_windows(make_subject(edits))) == reason

    def test_a_film_with_no_face_that_performs_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject, PLAIN, PLAIN)) == (
            "no shot sings with the song or lip-syncs a line"
        )
