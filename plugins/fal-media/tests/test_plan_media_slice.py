"""The `@slice:` strings of a plan: what is refused before anything is cut, and the notice."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_media_check_docs import (
    A_CLIP,
    A_PICTURE,
    A_SONG,
    H3_TEXT,
    SONG_SECONDS,
    ProbeByName,
    faults_of,
    holding,
    plan_in,
    song_take,
)
from fal_plan_docs import MakeFile, plate, request, shipped_models
from falkit.config import MAX_DOWNLOAD_BYTES, UPLOAD_MAX_BYTES
from falkit.media_links import NO_FOLDER
from falkit.plan_media import PUBLIC_NOTICE, VOICE_NOTICE, MediaChecker, public_notes

H3_REFERENCES = "minimax/h3-max/reference-to-video"


# A clip with a picture and no sound track at all.
A_SILENT_CLIP = probed(probe_document([video_stream()]))
A_SOUND_WITHOUT_RATE = probed(
    probe_document([audio_stream(sample_rate="0", channels=2)], format_name="wav")
)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """The folder of a plan, with a long song, a clip with sound, a silent clip and a picture."""
    make_file("film/song.wav", b"song")
    make_file("film/clip.mp4", b"video")
    make_file("film/silent.mp4", b"video")
    return make_file("film/plate.png", b"picture").parent


@pytest.fixture
def probe() -> ProbeByName:
    return ProbeByName(
        {
            "song.wav": A_SONG,
            "clip.mp4": A_CLIP,
            "silent.mp4": A_SILENT_CLIP,
            "plate.png": A_PICTURE,
        }
    )


@pytest.fixture
def checker(probe: ProbeByName) -> MediaChecker:
    return MediaChecker(shipped_models(), probe)


def refused(text: str, reason: str, field: str = "target_audio_url") -> tuple[str, ...]:
    return (f'input/{field} holds "{text}", but {reason}',)


class TestASliceThatCanBeCut:
    @pytest.mark.parametrize(
        ("endpoint", "field"),
        [
            (H3_TEXT, "target_audio_url"),
            ("minimax/h3-max/image-to-video", "target_audio_url"),
            (H3_REFERENCES, "reference_audio_urls"),
        ],
    )
    def test_a_slice_of_a_song_is_no_problem(
        self, checker: MediaChecker, film: Path, endpoint: str, field: str
    ) -> None:
        slice_text = "@slice:song.wav:12.5:20.5"
        value: object = [slice_text] if field.endswith("urls") else slice_text

        plan = plan_in(film, song_take(value, endpoint, field))

        assert faults_of(checker, plan, "take") == ()

    def test_a_slice_in_a_list_of_sounds_is_no_problem(
        self, checker: MediaChecker, film: Path
    ) -> None:
        step = holding("shot", audio_urls=["@slice:song.wav:0:30", "@slice:song.wav:30:60"])

        assert faults_of(checker, plan_in(film, step)) == ()

    def test_a_field_with_no_kind_takes_a_slice(self, checker: MediaChecker, film: Path) -> None:
        step = holding("shot", file_url="@slice:song.wav:1:5")

        assert faults_of(checker, plan_in(film, step)) == ()

    def test_the_sound_of_a_clip_can_be_sliced(self, checker: MediaChecker, film: Path) -> None:
        step = holding("shot", audio_urls=["@slice:clip.mp4:0:1"])

        assert faults_of(checker, plan_in(film, step)) == ()

    def test_the_end_of_the_song_is_a_slice_too(self, checker: MediaChecker, film: Path) -> None:
        last = f"@slice:song.wav:190:{SONG_SECONDS:g}"

        assert faults_of(checker, plan_in(film, song_take(last)), "take") == ()

    def test_a_container_that_runs_a_few_milliseconds_short_does_not_refuse_the_end(
        self, checker: MediaChecker, film: Path
    ) -> None:
        assert (
            faults_of(checker, plan_in(film, song_take("@slice:song.wav:190:200.04")), "take") == ()
        )

    def test_the_song_is_looked_at_once_however_many_slices_name_it(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        step = holding("shot", audio_urls=["@slice:song.wav:0:30", "@slice:./song.wav:30:60"])

        faults_of(checker, plan_in(film, step))
        faults_of(checker, plan_in(film, step))

        assert probe.asked == ["song.wav"]


class TestASliceThatCannotBeCut:
    def test_a_song_that_is_not_there(self, checker: MediaChecker, film: Path) -> None:
        text = "@slice:gone.wav:1:5"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(text, f"{film / 'gone.wav'} does not exist")

    def test_a_clip_without_a_sound_track_holds_no_sound(
        self, checker: MediaChecker, film: Path
    ) -> None:
        text = "@slice:silent.mp4:0:1"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text, f"{film / 'silent.mp4'} holds no sound, so no slice can be cut from it"
        )

    def test_a_picture_holds_no_sound_either(self, checker: MediaChecker, film: Path) -> None:
        text = "@slice:plate.png:0:1"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text, f"{film / 'plate.png'} holds no sound, so no slice can be cut from it"
        )

    def test_a_sound_that_cannot_be_decoded(self, film: Path) -> None:
        checker = MediaChecker(shipped_models(), ProbeByName({"song.wav": A_SOUND_WITHOUT_RATE}))
        text = "@slice:song.wav:0:1"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text,
            f"{film / 'song.wav'} is no picture, video or sound: "
            "its sound has no sample rate or no channels, so nothing can be decoded from it",
        )

    @pytest.mark.parametrize(("start", "end"), [("190", "201"), ("0", "250"), ("300", "310")])
    def test_a_slice_that_ends_past_the_end_of_the_song(
        self, checker: MediaChecker, film: Path, start: str, end: str
    ) -> None:
        text = f"@slice:song.wav:{start}:{end}"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text, f"the slice ends at {end} s and {film / 'song.wav'} lasts only 200.00 s"
        )

    def test_a_song_whose_length_ffprobe_cannot_tell(self, film: Path) -> None:
        stream = audio_stream(duration="N/A")
        unknown = probed(probe_document([stream], format_name="wav", duration="N/A"))
        checker = MediaChecker(shipped_models(), ProbeByName({"song.wav": unknown}))
        text = "@slice:song.wav:0:1"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text,
            f"{film / 'song.wav'} has no length that ffprobe can measure, "
            "so no slice can be placed in it",
        )

    @pytest.mark.parametrize(
        ("field", "taken"),
        [("image_urls", "picture"), ("video_urls", "video"), ("image_url", "picture")],
    )
    def test_a_slice_is_a_sound_and_a_field_for_another_kind_refuses_it(
        self, checker: MediaChecker, film: Path, field: str, taken: str
    ) -> None:
        text = "@slice:song.wav:1:5"
        value: object = text if field == "image_url" else [text]
        step = holding("shot", **{field: value})

        found = faults_of(checker, plan_in(film, step))

        place = field if field == "image_url" else f"{field}[0]"
        assert found == (
            f'input/{place} holds "{text}", but a slice is a sound, and {field} takes a {taken}',
        )

    def test_a_relative_path_of_a_plan_read_from_no_file_has_no_folder(
        self, checker: MediaChecker
    ) -> None:
        text = "@slice:song.wav:1:5"

        found = faults_of(checker, plan_in(None, song_take(text)), "take")

        assert found == refused(text, NO_FOLDER)

    def test_an_absolute_path_needs_no_folder(self, checker: MediaChecker, film: Path) -> None:
        text = f"@slice:{film / 'song.wav'}:1:5"

        assert faults_of(checker, plan_in(None, song_take(text)), "take") == ()

    def test_a_slice_that_breaks_the_grammar_says_how(self, checker: MediaChecker) -> None:
        found = faults_of(checker, plan_in(None, song_take("@slice:song.wav:5:3")), "take")

        assert found == (
            'input/target_audio_url holds "@slice:song.wav:5:3", which ends at or before its '
            "start: <to> must be after <from>",
        )

    def test_a_slice_in_a_field_that_takes_no_url_is_left_to_the_input_check(
        self, checker: MediaChecker
    ) -> None:
        step = request(id="take", endpoint=H3_TEXT, input={"duration": 5, "prompt": "@slice:a:1:2"})

        assert faults_of(checker, plan_in(None, step), "take") == ()


class TestTheLeastTheSoundtrackMayLast:
    def test_a_slice_of_two_seconds_is_enough(self, checker: MediaChecker, film: Path) -> None:
        assert faults_of(checker, plan_in(film, song_take("@slice:song.wav:12:14")), "take") == ()

    @pytest.mark.parametrize(
        ("window", "lasts", "padded", "offset"),
        [
            ("12:13.999", "1.999", "11.999:14", "0.001"),
            ("12:13", "1", "11.5:13.5", "0.5"),
            ("0:0.5", "0.5", "0:2", "0"),
            ("100.25:101", "0.75", "99.625:101.625", "0.625"),
        ],
    )
    def test_a_shorter_slice_is_refused_with_the_same_line_padded_to_two_seconds(
        self, checker: MediaChecker, film: Path, window: str, lasts: str, padded: str, offset: str
    ) -> None:
        text = f"@slice:song.wav:{window}"

        found = faults_of(checker, plan_in(film, song_take(text)), "take")

        assert found == refused(
            text,
            f"{H3_TEXT} takes a target_audio_url of at least 2 s, and this slice lasts {lasts} s; "
            f"pad it with the sound around the line, as @slice:song.wav:{padded}, and cut the "
            f"take's window from {offset} s in, where the line falls",
        )

    def test_the_least_is_the_same_for_image_to_video(
        self, checker: MediaChecker, film: Path
    ) -> None:
        endpoint = "minimax/h3-max/image-to-video"
        text = "@slice:song.wav:12:13"

        found = faults_of(checker, plan_in(film, song_take(text, endpoint)), "take")

        assert len(found) == 1
        assert f"{endpoint} takes a target_audio_url of at least 2 s" in found[0]

    def test_a_short_slice_is_fine_where_it_is_no_soundtrack(
        self, checker: MediaChecker, film: Path
    ) -> None:
        reference = song_take(["@slice:song.wav:12:13"], H3_REFERENCES, "reference_audio_urls")

        assert faults_of(checker, plan_in(film, reference), "take") == ()

    def test_a_short_slice_is_fine_for_a_model_that_states_no_least(
        self, checker: MediaChecker, film: Path
    ) -> None:
        step = holding("shot", audio_urls=["@slice:song.wav:12:13"])

        assert faults_of(checker, plan_in(film, step)) == ()

    def test_a_slice_past_the_end_is_told_before_its_length(
        self, checker: MediaChecker, film: Path
    ) -> None:
        found = faults_of(checker, plan_in(film, song_take("@slice:song.wav:199.5:201")), "take")

        assert len(found) == 1
        assert "lasts only 200.00 s" in found[0]


class TestTheFactBehindTheLeast:
    @pytest.mark.parametrize("endpoint", [H3_TEXT, "minimax/h3-max/image-to-video"])
    def test_it_is_a_dated_fact_of_the_model_with_the_words_of_the_page(
        self, endpoint: str
    ) -> None:
        fact = shipped_models().model_for(endpoint).fact("target_audio_min_seconds")

        assert (fact.number(), fact.unit, fact.basis) == (2.0, "seconds", "page")
        assert fact.source_url == "https://fal.ai/models/minimax/h3-max/text-to-video/llms.txt"
        assert "an audio clip at least 2 seconds long" in fact.quote

    def test_no_other_model_states_one(self) -> None:
        seedance = shipped_models().model_for("bytedance/seedance-2.5/reference-to-video")

        assert seedance.optional_fact("target_audio_min_seconds") is None


class TestTheSizeOfTheSong:
    def test_a_song_over_the_size_of_an_upload_still_gives_a_slice(
        self, probe: ProbeByName, make_file: MakeFile
    ) -> None:
        long_song = make_file("film/song.wav", b"x")
        os.truncate(long_song, UPLOAD_MAX_BYTES + 1)
        checker = MediaChecker(shipped_models(), probe)
        folder = long_song.parent

        sliced = faults_of(checker, plan_in(folder, song_take("@slice:song.wav:1:5")), "take")
        whole = faults_of(
            checker,
            plan_in(
                folder, request(id="take", input={"duration": 4, "file_url": "@file:song.wav"})
            ),
            "take",
        )

        assert sliced == ()
        assert len(whole) == 1
        assert "over the limit" in whole[0]

    def test_a_song_over_the_size_of_a_download_is_refused_before_ffprobe_is_asked(
        self, probe: ProbeByName, make_file: MakeFile
    ) -> None:
        huge = make_file("film/song.wav", b"x")
        os.truncate(huge, MAX_DOWNLOAD_BYTES + 1)
        checker = MediaChecker(shipped_models(), probe)

        found = faults_of(checker, plan_in(huge.parent, song_take("@slice:song.wav:1:5")), "take")

        assert len(found) == 1
        assert "over the limit" in found[0]
        assert probe.asked == []


class TestTheNoticeThatASliceGoesUp:
    def test_a_plan_with_a_slice_carries_both_notices(self) -> None:
        plan = plan_in(None, song_take("@slice:song.wav:1:5"))

        assert public_notes(plan) == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_a_plan_with_many_slices_carries_them_once(self) -> None:
        many = holding("shot", audio_urls=["@slice:song.wav:0:30", "@slice:song.wav:30:60"])

        assert public_notes(plan_in(None, many, song_take("@slice:other.wav:1:5"))) == (
            PUBLIC_NOTICE,
            VOICE_NOTICE,
        )

    def test_a_plan_with_a_file_and_a_tail_but_no_slice_carries_the_first_alone(self) -> None:
        step = holding("shot", image_urls=["@file:plate.png"], video_urls=["@tail:clip:3"])

        assert public_notes(plan_in(None, request(), step)) == (PUBLIC_NOTICE,)

    def test_a_plan_with_only_links_carries_none(self) -> None:
        step = holding("shot", image_urls=["@ref:plate", "https://v3.fal.media/files/a.png"])

        assert public_notes(plan_in(None, plate(), step)) == ()

    def test_a_slice_that_breaks_the_grammar_warns_too_for_it_may_be_mended_and_sent(self) -> None:
        plan = plan_in(None, song_take("@slice:song.wav:5:3"))

        assert public_notes(plan) == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_the_general_notice_names_the_slice_beside_the_file_and_the_tail(self) -> None:
        assert "(@file:, @tail:, @slice: and @part:)" in PUBLIC_NOTICE
        assert "anyone who has the address of an upload can download it" in PUBLIC_NOTICE

    def test_the_voice_notice_says_who_can_read_it_and_whose_consent_is_needed(self) -> None:
        assert "a slice of a local sound (@slice:)" in VOICE_NOTICE
        assert "public to anyone who has the address" in VOICE_NOTICE
        assert "carries the voice of whoever made it" in VOICE_NOTICE
        assert "consent to upload is given by default" in VOICE_NOTICE
