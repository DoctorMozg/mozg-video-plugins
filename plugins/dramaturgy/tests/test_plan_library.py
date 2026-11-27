"""SND-017, SND-018 and SHT-080: the cues, overlays and clips that name a library item, held to the
library of the episode's series."""

from __future__ import annotations

import pytest
from canon_docs import MakeEpisode
from canon_docs import make_episode as make_episode  # the fixture
from document_edits import Json
from dramakit.findings import Issue
from dramakit.plan_library import library_cues, library_footage, library_theme
from dramakit.subject import Unavailable

# The harbour episode sits one folder below the bible, so the library lies at ../library/... of it.
THEME_FILE = "../library/music/ferry-theme.wav"
THEME: Json = {
    "id": "theme",
    "kind": "music",
    "range_s": {"start_s": 0, "end_s": 16},
    "source": "library",
    "file": THEME_FILE,
    "library_id": "ferry-theme",
}
BED: Json = {"id": "bed", "kind": "music", "shot_id": "s01", "source": "generate"}
CLIP: Json = {
    "id": "quay",
    "file": "../library/footage/harbour-establishing.mp4",
    "duration_s": 6,
    "fps": 24,
    "has_audio": False,
    "library_id": "harbour-establishing",
}


def cues(*cue: Json) -> Json:
    return {"audio_cues": list(cue)}


def at(issues: list[Issue]) -> list[str]:
    return [each.path for each in issues]


class TestLibraryCues:
    def test_a_cue_that_plays_the_library_file_within_its_length_passes(
        self, make_episode: MakeEpisode
    ) -> None:
        shorter = {**THEME, "range_s": {"start_s": 0, "end_s": 24}}

        assert library_cues(make_episode(cues(shorter))) == []

    def test_a_cue_longer_than_its_file_is_named_with_both_lengths(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = library_cues(make_episode(cues({**THEME, "range_s": {"start_s": 0, "end_s": 30}})))

        assert at(issues) == ["audio_cues[0].range_s"]
        assert issues[0].message == (
            "The cue theme plays 30 s, and its library file ferry-theme lasts 24 s, so the last "
            "6 s are silent."
        )

    def test_a_cue_on_a_shot_counts_the_length_of_the_shot(self, make_episode: MakeEpisode) -> None:
        sting = {
            "id": "hit",
            "kind": "music",
            "shot_id": "s01",
            "source": "library",
            "file": "../library/music/ferry-sting.wav",
            "library_id": "ferry-sting",
        }

        assert at(library_cues(make_episode(cues(sting)))) == ["audio_cues[0].range_s"]

    def test_a_cue_that_does_not_play_the_file_of_its_item_is_told_to_cast(
        self, make_episode: MakeEpisode
    ) -> None:
        stray = {**THEME, "source": "user", "file": "mine.wav"}

        issues = library_cues(make_episode(cues(stray)))

        assert at(issues) == ["audio_cues[0].file"]
        assert (
            issues[0].suggested_fix
            == "Run dramakit series cast on the package to fill it from the library."
        )

    @pytest.mark.parametrize(
        ("cue", "complaint"),
        [
            (
                {**THEME, "library_id": "gone"},
                "The cue theme the series library has no music 'gone'.",
            ),
            (
                {**THEME, "kind": "sfx", "library_id": "bell-buoy"},
                "'bell-buoy' is a library ambience, and a sfx cue plays a sfx",
            ),
        ],
    )
    def test_an_item_the_library_lacks_or_of_another_kind_is_named(
        self, make_episode: MakeEpisode, cue: Json, complaint: str
    ) -> None:
        issues = library_cues(make_episode(cues(cue)))

        assert at(issues) == ["audio_cues[0].library_id"]
        assert complaint in issues[0].message

    def test_an_overlay_that_names_no_logo_of_the_library_is_named(
        self, make_episode: MakeEpisode
    ) -> None:
        overlay = {
            "id": "mark",
            "kind": "logo",
            "shot_id": "s01",
            "logo": {"library_id": "ferry-title", "position": "center", "size": 0.2},
        }

        issues = library_cues(make_episode({"overlays": [overlay]}))

        assert at(issues) == ["overlays[0]"]
        assert "'ferry-title' is a library title template, not a logo" in issues[0].message

    def test_a_logo_overlay_of_the_library_passes(self, make_episode: MakeEpisode) -> None:
        overlay = {
            "id": "mark",
            "kind": "logo",
            "shot_id": "s01",
            "logo": {"library_id": "ferry-logo", "position": "center", "size": 0.2},
        }

        assert library_cues(make_episode({"overlays": [overlay]})) == []

    def test_an_episode_that_names_no_item_has_nothing_to_check(
        self, make_episode: MakeEpisode
    ) -> None:
        with pytest.raises(Unavailable, match="no cue or overlay names a library item"):
            library_cues(make_episode())


class TestLibraryTheme:
    def test_a_generated_tune_while_the_library_holds_a_theme_is_named_once(
        self, make_episode: MakeEpisode
    ) -> None:
        issues = library_theme(make_episode(cues(BED, {**BED, "id": "bed2"})))

        assert at(issues) == ["audio_cues[0]"]
        assert "the library already holds the theme ferry-theme" in issues[0].message

    def test_a_cue_with_no_source_is_made_too(self, make_episode: MakeEpisode) -> None:
        bare = {key: value for key, value in BED.items() if key != "source"}

        assert at(library_theme(make_episode(cues(bare)))) == ["audio_cues[0]"]

    def test_the_theme_played_by_a_cue_lets_a_new_tune_stand(
        self, make_episode: MakeEpisode
    ) -> None:
        assert library_theme(make_episode(cues(THEME, BED))) == []

    def test_a_sting_is_not_the_theme(self, make_episode: MakeEpisode) -> None:
        sting = {**THEME, "library_id": "ferry-sting"}

        assert at(library_theme(make_episode(cues(sting, BED)))) == ["audio_cues[1]"]

    def test_a_bed_under_scenes_and_a_user_file_are_not_new_tunes(
        self, make_episode: MakeEpisode
    ) -> None:
        user = {**BED, "source": "user", "file": "mine.wav"}

        assert library_theme(make_episode(cues(user))) == []

    def test_a_series_without_a_theme_has_nothing_to_play(self, make_episode: MakeEpisode) -> None:
        episode = make_episode(cues(BED), bible={"library.music": [{**_sting(), "id": "s"}]})

        with pytest.raises(Unavailable, match="the library holds no theme"):
            library_theme(episode)


def _sting() -> Json:
    return {
        "id": "s",
        "file": "../library/music/s.wav",
        "sha256": "1" * 64,
        "role": "sting",
        "length_s": 2,
        "loudness_lufs": -14,
    }


class TestLibraryFootage:
    def test_a_clip_that_is_the_library_footage_passes(self, make_episode: MakeEpisode) -> None:
        assert library_footage(make_episode({"footage": [CLIP]})) == []

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"duration_s": 7}, "duration_s"),
            ({"fps": 30}, "fps"),
            ({"has_audio": True}, "has_audio"),
            ({"file": "other.mp4"}, "file"),
        ],
    )
    def test_a_clip_that_differs_from_its_item_is_named_where_it_differs(
        self, make_episode: MakeEpisode, change: Json, field: str
    ) -> None:
        issues = library_footage(make_episode({"footage": [{**CLIP, **change}]}))

        assert at(issues) == [f"footage[0].{field}"]
        assert issues[0].message.endswith(f"{field} differ from the item's.")

    def test_a_clip_that_forgets_the_item_is_graded_is_named(
        self, make_episode: MakeEpisode
    ) -> None:
        episode = make_episode({"footage": [CLIP]}, bible={"library.footage[0].graded": True})

        assert at(library_footage(episode)) == ["footage[0].graded"]

    def test_a_clip_of_footage_the_library_lacks_is_named(self, make_episode: MakeEpisode) -> None:
        issues = library_footage(make_episode({"footage": [{**CLIP, "library_id": "gone"}]}))

        assert at(issues) == ["footage[0].library_id"]

    def test_a_clip_of_the_episodes_own_needs_no_library(self, make_episode: MakeEpisode) -> None:
        own = {"id": "own", "file": "own.mov", "duration_s": 5}

        with pytest.raises(Unavailable, match="no clip names library footage"):
            library_footage(make_episode({"footage": [own]}))
