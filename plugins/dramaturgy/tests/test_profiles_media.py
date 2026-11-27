"""The picture, music and sound profiles: what they must hold and how a faulty file is reported."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import FrozenInstanceError

import pytest
from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.profile_values import ImageEndpoints, ImagePart, MusicPart
from dramakit.profiles import Profiles
from dramakit.profiles_media import (
    IMAGE_ROWS,
    MUSIC_ROWS,
    SOUND_ROWS,
    ImageProfile,
    MusicProfile,
    SoundProfile,
)
from dramakit.rates import RatePack
from profile_docs import Json, fact, image_of, music_of, refused, rows_without

pytest_plugins = ("fixtures_media_profiles",)

MakeImage = Callable[..., ImageProfile]
MakeMusic = Callable[..., MusicProfile]
MakeSound = Callable[..., SoundProfile]
Files = Callable[[], tuple[Json, Json]]
Edit = Callable[[Json], object]

IMAGE_FAULTS = [
    pytest.param(
        {"endpoints": "vendor/image-a"},
        "endpoints of image-a must be ImageEndpoints",
        id="endpoints as text",
    ),
    pytest.param(
        {"aspect_ratios": ()},
        "aspect_ratios of image-a must name at least one value",
        id="no ratio",
    ),
    pytest.param(
        {"aspect_ratios": ("9:16", "9:16")},
        "aspect_ratios of image-a names a value twice: ['9:16', '9:16']",
        id="ratio twice",
    ),
    pytest.param(
        {"aspect_ratios": ("portrait",)},
        "aspect_ratios of image-a holds 'portrait', which is not written like 9:16",
        id="ratio spelling",
    ),
    pytest.param(
        {"plate_resolution": "2k"},
        "plate_resolution of image-a is '2k', which is not written like 2K",
        id="tier in lower case",
    ),
    pytest.param(
        {"plate_resolution": "720p"},
        "plate_resolution of image-a is '720p', which is not written like 2K",
        id="video tier",
    ),
    pytest.param(
        {"plate_resolution": None},
        "plate_resolution of image-a is None, which is not written like 2K",
        id="no tier",
    ),
    pytest.param(
        {"prompt_parts": ()}, "prompt_parts of image-a must name at least one part", id="no part"
    ),
    pytest.param(
        {"prompt_parts": (ImagePart.BRIEF, ImagePart.BRIEF)},
        "prompt_parts of image-a names a part twice: ['brief', 'brief']",
        id="part twice",
    ),
    pytest.param(
        {"prompt_parts": (MusicPart.TONE,)},
        "prompt_parts of image-a holds <MusicPart.TONE: 'tone'>, which is no ImagePart word",
        id="part of another kind",
    ),
    pytest.param({"name": "Banana"}, "a profile name is lower case letters", id="upper case"),
    pytest.param(
        {"revision": 0},
        "the revision of image-a must be a whole number, 1 or more, got 0",
        id="revision zero",
    ),
]

MUSIC_FAULTS = [
    pytest.param(
        {"endpoint": "music"},
        "the endpoint of music-a must be an endpoint path such as owner/model/task, got 'music'",
        id="endpoint without an owner",
    ),
    pytest.param(
        {"length_s": Band(0, 600)},
        "length_s of music-a is a band of seconds that starts above 0, got 0 to 600",
        id="length from zero",
    ),
    pytest.param(
        {"length_s": 600},
        "length_s of music-a is a band of seconds that starts above 0, got 600",
        id="length as a number",
    ),
    pytest.param(
        {"prompt_parts": ()}, "prompt_parts of music-a must name at least one part", id="no part"
    ),
    pytest.param(
        {"prompt_parts": (MusicPart.TONE, MusicPart.TONE)},
        "prompt_parts of music-a names a part twice: ['tone', 'tone']",
        id="part twice",
    ),
    pytest.param(
        {"prompt_parts": ("intent",)},
        "prompt_parts of music-a holds 'intent', which is no MusicPart word",
        id="part as plain text",
    ),
    pytest.param({"name": "Bed"}, "a profile name is lower case letters", id="upper case"),
]

IMAGE_FILE_FAULTS = [
    pytest.param(lambda d: d.pop("kind"), "the file is missing ['kind']", id="no kind"),
    pytest.param(
        lambda d: d["facts"].pop("endpoints"), "facts is missing ['endpoints']", id="missing row"
    ),
    pytest.param(
        lambda d: d["facts"].update(length_s=fact(d, "endpoints")),
        "facts has unknown keys ['length_s']",
        id="row of a music model",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].pop("edit"),
        "facts.endpoints.value is missing ['edit']",
        id="no edit endpoint",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].update(generate="Generate"),
        "facts.endpoints.value: the generate endpoint must be an endpoint path",
        id="endpoint spelling",
    ),
    pytest.param(
        lambda d: fact(d, "aspect_ratios").update(value=["9:16", "tall"]),
        "aspect_ratios of image-a holds 'tall', which is not written like 9:16",
        id="ratio spelling",
    ),
    pytest.param(
        lambda d: fact(d, "plate_resolution").update(value="2k"),
        "plate_resolution of image-a is '2k', which is not written like 2K",
        id="tier spelling",
    ),
    pytest.param(
        lambda d: fact(d, "plate_resolution").update(value=2),
        "facts.plate_resolution.value must be text, got a number",
        id="tier number",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts").update(value=["inputs", "tone"]),
        "facts.prompt_parts.value[1] must be one of "
        "['inputs', 'brief', 'scale', 'framing', 'backdrop', 'identity', 'style', 'light'], "
        "got 'tone'",
        id="part of another kind",
    ),
    pytest.param(
        lambda d: d["notes"].update(endpoints=d["notes"]["reference_images"]),
        "notes.endpoints has the id of a value row; a row is one or the other",
        id="note id of a value row",
    ),
    pytest.param(
        lambda d: d.update(rates={"tempo": "tempo.eleven_v3"}),
        "rates has unknown keys ['tempo']",
        id="rates of a picture model",
    ),
    pytest.param(
        lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown key"
    ),
]

MUSIC_FILE_FAULTS = [
    pytest.param(
        lambda d: d["facts"].pop("length_s"), "facts is missing ['length_s']", id="missing row"
    ),
    pytest.param(
        lambda d: fact(d, "endpoint").update(value="elevenlabs"),
        "the endpoint of music-a must be an endpoint path such as owner/model/task",
        id="endpoint spelling",
    ),
    pytest.param(
        lambda d: fact(d, "length_s").update(value={"low": 600, "high": 3}),
        "facts.length_s.value: a band cannot have its low end 600 above its high end 3",
        id="length reversed",
    ),
    pytest.param(
        lambda d: fact(d, "length_s").update(value={"low": 0, "high": 600}),
        "length_s of music-a is a band of seconds that starts above 0, got 0 to 600",
        id="length from zero",
    ),
    pytest.param(
        lambda d: fact(d, "length_s").update(value=[3, 600]),
        "facts.length_s.value must be an object, got a list",
        id="length as a list",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts").update(value=["intent", "brief"]),
        "facts.prompt_parts.value[1] must be one of ['intent', 'tone', 'intensity'], got 'brief'",
        id="part of another kind",
    ),
    pytest.param(
        lambda d: d.update(notes={"endpoint": {"what": "A note.", "evidence": []}}),
        "notes.endpoint has the id of a value row; a row is one or the other",
        id="note id of a value row",
    ),
    pytest.param(
        lambda d: d.update(rates={"tempo": "tempo.eleven_v3"}),
        "rates has unknown keys ['tempo']",
        id="rates of a music model",
    ),
]


class TestImageProfile:
    def test_a_valid_profile_keeps_its_values(self, make_image: MakeImage) -> None:
        profile = make_image()
        assert (
            profile.ref,
            profile.endpoints,
            profile.aspect_ratios,
            profile.plate_resolution,
            profile.prompt_parts,
        ) == (
            "image-a@1",
            ImageEndpoints("vendor/image-a", "vendor/image-a/edit"),
            ("16:9", "9:16", "1:1"),
            "2K",
            (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE),
        )

    def test_a_profile_is_read_only(self, make_image: MakeImage) -> None:
        with pytest.raises(FrozenInstanceError):
            make_image().plate_resolution = "4K"  # type: ignore[misc]

    def test_lists_are_kept_as_tuples(self, make_image: MakeImage) -> None:
        profile = make_image(aspect_ratios=["9:16"], prompt_parts=[ImagePart.BRIEF])
        assert (profile.aspect_ratios, profile.prompt_parts) == (("9:16",), (ImagePart.BRIEF,))

    @pytest.mark.parametrize("tier", ["1K", "2K", "4K"])
    def test_the_tiers_the_vendor_sells_are_accepted(
        self, make_image: MakeImage, tier: str
    ) -> None:
        assert make_image(plate_resolution=tier).plate_resolution == tier

    def test_a_plate_may_ask_for_its_brief_alone(self, make_image: MakeImage) -> None:
        assert make_image(prompt_parts=(ImagePart.BRIEF,)).prompt_parts == (ImagePart.BRIEF,)

    @pytest.mark.parametrize(("changes", "message"), IMAGE_FAULTS)
    def test_a_faulty_value_is_refused_with_its_name(
        self, make_image: MakeImage, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            make_image(**changes)

    @pytest.mark.parametrize("missing", IMAGE_ROWS)
    def test_every_value_needs_a_row_behind_it(
        self, make_image: MakeImage, make_evidence: Callable[..., Evidence], missing: str
    ) -> None:
        facts = rows_without(IMAGE_ROWS, missing, make_evidence())
        with pytest.raises(ValueError, match=f"has no row '{missing}' to back its value"):
            make_image(facts=facts)


@pytest.fixture
def make_sound(make_evidence: Callable[..., Evidence]) -> MakeSound:
    """A valid sound profile called sound-a."""

    def make(**changes: object) -> SoundProfile:
        rows = {row: Fact(f"What {row} says.", (make_evidence(),)) for row in SOUND_ROWS}
        fields: dict[str, object] = {
            "name": "sound-a",
            "revision": 1,
            "what": "A sound model.",
            "facts": FactTable(rows),
            "endpoint": "vendor/sound-a",
            "length_s": Band(1, 190),
        }
        return SoundProfile(**{**fields, **changes})  # type: ignore[arg-type]

    return make


class TestSoundProfile:
    def test_a_valid_profile_keeps_its_values(self, make_sound: MakeSound) -> None:
        profile = make_sound()

        assert (profile.ref, profile.endpoint, profile.length_s) == (
            "sound-a@1",
            "vendor/sound-a",
            Band(1, 190),
        )

    def test_a_length_band_from_zero_is_refused(self, make_sound: MakeSound) -> None:
        with pytest.raises(ValueError, match="length_s of sound-a is a band of seconds"):
            make_sound(length_s=Band(0, 190))

    def test_the_plugin_ships_one_sound_profile_at_most(self, make_sound: MakeSound) -> None:
        with pytest.raises(ValueError, match="ships one sound profile at most"):
            Profiles((), (), sounds=(make_sound(), make_sound(name="sound-b")))

    def test_the_shipped_sound_profile_makes_up_to_190_seconds_a_call(
        self, shipped_profiles: Profiles
    ) -> None:
        sound = shipped_profiles.sound

        assert sound is not None
        assert (sound.ref, sound.endpoint, sound.length_s) == (
            "stable_audio_2.5@1",
            "fal-ai/stable-audio-25/text-to-audio",
            Band(1, 190),
        )


class TestMusicProfile:
    def test_a_valid_profile_keeps_its_values(self, make_music: MakeMusic) -> None:
        profile = make_music()
        assert (profile.ref, profile.endpoint, profile.length_s, profile.prompt_parts) == (
            "music-a@1",
            "vendor/music-a",
            Band(3, 600),
            (MusicPart.INTENT, MusicPart.TONE, MusicPart.INTENSITY),
        )

    def test_a_profile_is_read_only(self, make_music: MakeMusic) -> None:
        with pytest.raises(FrozenInstanceError):
            make_music().endpoint = "vendor/other"  # type: ignore[misc]

    def test_the_prompt_parts_are_kept_as_a_tuple_in_their_order(
        self, make_music: MakeMusic
    ) -> None:
        profile = make_music(prompt_parts=[MusicPart.INTENSITY, MusicPart.INTENT])
        assert profile.prompt_parts == (MusicPart.INTENSITY, MusicPart.INTENT)

    def test_a_length_band_may_start_at_a_fraction_of_a_second(self, make_music: MakeMusic) -> None:
        assert make_music(length_s=Band(0.5, 10)).length_s == Band(0.5, 10)

    @pytest.mark.parametrize(("changes", "message"), MUSIC_FAULTS)
    def test_a_faulty_value_is_refused_with_its_name(
        self, make_music: MakeMusic, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            make_music(**changes)

    @pytest.mark.parametrize("missing", MUSIC_ROWS)
    def test_every_value_needs_a_row_behind_it(
        self, make_music: MakeMusic, make_evidence: Callable[..., Evidence], missing: str
    ) -> None:
        facts = rows_without(MUSIC_ROWS, missing, make_evidence())
        with pytest.raises(ValueError, match=f"has no row '{missing}' to back its value"):
            make_music(facts=facts)


class TestMediaFileFaults:
    @pytest.mark.parametrize(("edit", "fragment"), IMAGE_FILE_FAULTS)
    def test_a_fault_of_a_picture_file_is_named_with_its_place(
        self, media_files: Files, profile_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = media_files()[0]
        edit(data)
        assert fragment in refused(data, profile_pack)

    @pytest.mark.parametrize(("edit", "fragment"), MUSIC_FILE_FAULTS)
    def test_a_fault_of_a_music_file_is_named_with_its_place(
        self, media_files: Files, profile_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = media_files()[1]
        edit(data)
        assert fragment in refused(data, profile_pack)

    def test_every_faulty_part_of_a_picture_file_is_reported_not_only_the_first(
        self, media_files: Files, profile_pack: RatePack
    ) -> None:
        data = media_files()[0]
        fact(data, "plate_resolution")["value"] = 2
        fact(data, "aspect_ratios").pop("evidence")
        data["notes"]["reference_images"].pop("what")

        message = refused(data, profile_pack)

        assert "(3 problem(s))" in message
        assert "facts.plate_resolution.value must be text, got a number" in message
        assert "facts.aspect_ratios is missing ['evidence']" in message
        assert "notes.reference_images is missing ['what']" in message

    def test_a_file_of_the_wrong_kind_for_its_rows_is_refused_once(
        self, media_files: Files, profile_pack: RatePack
    ) -> None:
        data = media_files()[1]
        data["kind"] = "image"

        assert "(1 problem(s)): facts has unknown keys ['endpoint', 'length_s']" in refused(
            data, profile_pack
        )

    def test_the_two_media_files_are_valid_as_they_stand(
        self, media_files: Files, profile_pack: RatePack
    ) -> None:
        image, music = media_files()
        assert (image_of(image, profile_pack).ref, music_of(music, profile_pack).ref) == (
            "image-a@1",
            "music-a@1",
        )
