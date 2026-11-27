"""`series cast` for the library files an episode uses: the audio cues and footage clips that name
an item are filled from it, and a logo or title template overlay must name one the library has."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.contract_schema import bundled_contract
from dramakit.errors import PackageError
from dramakit.export_refs import Folders
from dramakit.package import StorySpan, StoryTime
from dramakit.series_cast import cast_episode
from dramakit.series_open import Opening, open_episode
from dramakit.series_write import Approval
from export_docs import MakeSubject, entry, manifest_of, section
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

APPROVAL = Approval(
    command="dramakit series open", words="Open it.", at=datetime(2026, 11, 6, tzinfo=UTC)
)
THEME: Json = {"id": "theme", "kind": "music", "range_s": {"start_s": 0, "end_s": 6}}
CLIP: Json = {
    "id": "harbour",
    "file": "x.mov",
    "duration_s": 1,
    "library_id": "harbour-establishing",
}
LOGO_OVERLAY: Json = {
    "id": "mark",
    "kind": "logo",
    "shot_id": "f01",
    "logo": {"library_id": "ferry-logo", "position": "top_left", "size": 0.1},
}


TEMPLATE_AS_LOGO: Json = {"library_id": "ferry-title", "position": "top_left", "size": 0.1}


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


def episode(bible_path: Path, **sections: object) -> Path:
    """The package of episode 4, opened and given the sections."""
    span = StorySpan(start=StoryTime(day=3), end=StoryTime(day=3))
    opened = open_episode(bible_path, Opening(number=4, span=span), APPROVAL).package
    document = read(opened)
    opened.write_text(json.dumps({**document, **sections}), encoding="utf-8")
    return opened


class TestFilledFromTheLibrary:
    def test_a_cue_that_names_an_item_plays_the_library_file(self, bible_path: Path) -> None:
        package = episode(
            bible_path,
            audio_cues=[
                {**THEME, "library_id": "ferry-theme"},
                {"id": "gull", "kind": "ambience", "library_id": "bell-buoy", "shot_id": "f01"},
                {"id": "snap", "kind": "sfx", "library_id": "rope-snap", "shot_id": "f01"},
            ],
        )

        casting = cast_episode(package)

        cues = {cue["id"]: cue for cue in read(package)["audio_cues"]}
        assert cues["theme"]["source"] == "library"
        assert cues["theme"]["file"] == "../../../library/music/ferry-theme.wav"
        assert cues["gull"]["file"] == "../../../library/sounds/bell-buoy.wav"
        assert cues["snap"]["file"] == "../../../library/sounds/rope-snap.wav"
        assert casting.items == 3

    def test_a_clip_that_names_footage_takes_its_file_length_rate_and_sound(
        self, bible_path: Path
    ) -> None:
        package = episode(bible_path, footage=[CLIP])

        cast_episode(package)

        assert read(package)["footage"] == [
            {
                **CLIP,
                "file": "../../../library/footage/harbour-establishing.mp4",
                "duration_s": 6,
                "fps": 24,
                "has_audio": False,
            }
        ]

    def test_a_clip_of_graded_footage_is_marked_graded_and_other_footage_is_not(
        self, write_series: WriteSeries
    ) -> None:
        graded = edited(example_bible("fiction"), {"library.footage[0].graded": True})
        package = episode(write_series(graded), footage=[CLIP])

        cast_episode(package)

        assert read(package)["footage"][0]["graded"] is True

    def test_footage_that_is_not_graded_leaves_the_clip_without_the_mark(
        self, bible_path: Path
    ) -> None:
        package = episode(bible_path, footage=[CLIP])

        cast_episode(package)

        assert "graded" not in read(package)["footage"][0]

    def test_a_cue_that_names_no_item_and_the_other_keys_of_a_cue_stay(
        self, bible_path: Path
    ) -> None:
        own = {"id": "bed", "kind": "music", "shot_id": "f01", "source": "user", "file": "mine.wav"}
        named = {**THEME, "library_id": "ferry-theme", "intent": "the tune returns", "intensity": 2}
        package = episode(bible_path, audio_cues=[own, named])

        cast_episode(package)

        cues = read(package)["audio_cues"]
        assert cues[0] == own
        assert (cues[1]["intent"], cues[1]["intensity"], cues[1]["range_s"]) == (
            "the tune returns",
            2,
            THEME["range_s"],
        )

    def test_casting_twice_changes_nothing_more(self, bible_path: Path) -> None:
        package = episode(
            bible_path, audio_cues=[{**THEME, "library_id": "ferry-theme"}], footage=[CLIP]
        )
        cast_episode(package)
        once = package.read_bytes()

        cast_episode(package)

        assert package.read_bytes() == once


class TestRefused:
    @pytest.mark.parametrize(
        ("sections", "refusal"),
        [
            (
                {"audio_cues": [{**THEME, "library_id": "gone"}]},
                "the series library has no music 'gone'",
            ),
            (
                {"audio_cues": [{**THEME, "kind": "sfx", "library_id": "bell-buoy"}]},
                "'bell-buoy' is a library ambience, and a sfx cue plays a sfx",
            ),
            (
                {"audio_cues": [{**THEME, "kind": "silence", "library_id": "x"}]},
                "a silence cue plays no file",
            ),
            (
                {"footage": [{**CLIP, "library_id": "gone"}]},
                "the series library has no footage 'gone'",
            ),
            (
                {
                    "overlays": [
                        {
                            **LOGO_OVERLAY,
                            "logo": {**LOGO_OVERLAY["logo"], "library_id": "ferry-title"},
                        }
                    ]
                },
                "'ferry-title' is a library title template, not a logo",
            ),
            (
                {
                    "overlays": [
                        {
                            "id": "head",
                            "kind": "title",
                            "text": "Hi",
                            "shot_id": "f01",
                            "template": {"library_id": "ferry-title", "fields": {"nope": "x"}},
                        }
                    ]
                },
                "the title template 'ferry-title' has no slot nope after its first",
            ),
        ],
        ids=[
            "unknown-music",
            "sound-of-another-kind",
            "silence",
            "unknown-footage",
            "template-as-logo",
            "unknown-slot",
        ],
    )
    def test_what_the_library_does_not_hold_is_refused_and_the_package_stays(
        self, bible_path: Path, sections: Json, refusal: str
    ) -> None:
        package = episode(bible_path, **sections)
        before = package.read_bytes()

        with pytest.raises(PackageError, match=refusal):
            cast_episode(package)

        assert package.read_bytes() == before


class TestABrandLogo:
    def test_an_overlay_of_the_brands_logo_needs_no_library_logo(self, bible_path: Path) -> None:
        brand_logo = {"position": "top_left", "size": 0.12, "brand": True}
        package = episode(bible_path, overlays=[{**LOGO_OVERLAY, "logo": brand_logo}])

        cast_episode(package)

        assert read(package)["overlays"][0]["logo"] == brand_logo


def voiced_by(package: Path, profile: str) -> Path:
    """The package with the voice profile of its brief set."""
    document = read(package)
    document["brief"]["voice_profile"] = profile
    package.write_text(json.dumps(document), encoding="utf-8")
    return package


class TestAVoiceOfTheLibrary:
    def test_a_character_with_a_library_voice_gets_its_files_and_the_id_of_the_voice(
        self, bible_path: Path
    ) -> None:
        package = voiced_by(episode(bible_path), "qwen3_tts@1")

        casting = cast_episode(package)

        vera = next(each for each in read(package)["characters"] if each["id"] == "vera")
        assert vera["voice"] == {
            "description": "Soft, formal, never answers a question directly.",
            "profile": "qwen3_tts@1",
            "voice_id": "vera-voice",
            "embedding": {
                "file": "../../../library/voices/vera.safetensors",
                "sha256": "b1c259a827e7daf3b606e48f97dac2dbf5e4a60718293a4b5c6d7e8f90a1b2c3",
            },
            "reference_line": {
                "file": "../../../library/voices/vera-line.wav",
                "sha256": "c2d36ab938f8ebb4c717f59a08ebd3ec06f5b718293a4b5c6d7e8f90a1b2c3d4",
            },
        }
        assert casting.items == 1

    def test_a_voice_id_the_bible_sets_stays(self, write_series: WriteSeries) -> None:
        document = edited(example_bible("fiction"), {"cast[2].voice.voice_id": "Vivian"})
        package = voiced_by(episode(write_series(document)), "qwen3_tts@1")

        cast_episode(package)

        vera = next(each for each in read(package)["characters"] if each["id"] == "vera")
        assert (vera["voice"]["voice_id"], "embedding" in vera["voice"]) == ("Vivian", True)

    def test_a_library_voice_of_another_model_than_the_brief_names_is_left_out(
        self, bible_path: Path
    ) -> None:
        package = voiced_by(episode(bible_path), "eleven_v3@1")

        casting = cast_episode(package)

        vera = next(each for each in read(package)["characters"] if each["id"] == "vera")
        assert "embedding" not in vera["voice"]
        assert casting.items == 0

    def test_two_library_voices_of_one_character_and_model_are_refused(
        self, write_series: WriteSeries
    ) -> None:
        voices = lambda held: [*held, {**held[0], "id": "vera-voice-2"}]  # noqa: E731
        document = edited(example_bible("fiction"), {"library.voices": voices})
        package = voiced_by(episode(write_series(document)), "qwen3_tts@1")
        before = package.read_bytes()

        with pytest.raises(PackageError, match="vera-voice, vera-voice-2"):
            cast_episode(package)

        assert package.read_bytes() == before


class TestGradedFootageReachesTheManifest:
    def test_a_footage_shot_of_a_graded_clip_carries_the_mark(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {"footage[0].graded": True}

        export = manifest_of(make_subject, edits, base="kitchen")

        shots = {each["shot_id"]: each for each in section(export, "shots")}
        assert shots["f01"]["graded"] is True
        assert "graded" not in shots["f02"]

    def test_a_shot_of_a_clip_that_is_not_graded_carries_no_mark(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"footage[0].graded": False}, base="kitchen")

        assert all("graded" not in each for each in section(export, "shots"))


class TestAnEpisodeOfTheSeriesIsExported:
    """The cast package, a theme, a sting, a sound, a footage shot and a logo, makes a manifest."""

    def test_the_manifest_has_a_stem_for_each_cue_a_footage_shot_and_a_logo_cue(
        self, make_subject: MakeSubject, bible_path: Path, tmp_path: Path
    ) -> None:
        root = bible_path.parents[1]
        for name in (
            "music/ferry-theme.wav",
            "music/ferry-sting.wav",
            "sounds/rope-snap.wav",
            "footage/harbour-establishing.mp4",
        ):
            (root / "library" / name).parent.mkdir(parents=True, exist_ok=True)
            (root / "library" / name).write_bytes(f"file {name}".encode())
        package = episode(
            bible_path,
            audio_cues=[
                {**THEME, "library_id": "ferry-theme"},
                {"id": "hit", "kind": "music", "shot_id": "f02", "library_id": "ferry-sting"},
                {"id": "snap", "kind": "sfx", "shot_id": "f01", "library_id": "rope-snap"},
            ],
            footage=[{**CLIP, "id": "A001_C001"}],
            overlays=[LOGO_OVERLAY],
        )
        cast_episode(package)
        cast = read(package)
        edits: Json = {
            "audio_cues": cast["audio_cues"],
            "footage": cast["footage"],
            "overlays": cast["overlays"],
            "shots[0].origin": "footage",
            "shots[0].clip_id": "A001_C001",
            "shots[0].in_s": 0,
            "shots[0].out_s": 5,
            "shots[1].clip_id": "A001_C001",
            "shots[1].in_s": 0,
            "shots[1].out_s": 5,
            "brief.series": cast["brief"]["series"],
        }
        folders = Folders(package.parent, package.parent)

        export = manifest_of(make_subject, edits, base="kitchen", folders=folders)

        assert export.problems == ()
        stems = {each["stem_id"]: each for each in section(export, "stems")}
        # The files lie above the episode folder, so the manifest names them absolutely.
        for cue, name in (
            ("theme", "music/ferry-theme.wav"),
            ("hit", "music/ferry-sting.wav"),
            ("snap", "sounds/rope-snap.wav"),
        ):
            assert stems[cue]["status"] == "ok"
            assert stems[cue]["file"] == (root / "library" / name).as_posix()
        assert entry(export, "cues", "cue_id", "mark")["logo"]["position"] == "top_left"
        assert bundled_contract("assembly-manifest").validate(export.document) == []
