"""The ffprobe reader of dvr-testmedia and the claims a finished clip is checked against."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from dvrkit.testmedia_facts import (
    PROBE_TIMEOUT_S,
    AudioFacts,
    ClipFacts,
    claim_problems,
    parse_facts,
    read_facts,
)
from dvrkit.testmedia_kinds import AIGC_KEY, KINDS, ClipError
from testmedia_docs import ClipShelf, probe_clip, requires_render
from testmedia_fakes import (
    CLIP,
    FakePrograms,
    facts_of,
    failed,
    plan_for,
    probe_document,
    with_audio,
    with_tags,
    with_video,
    without_audio,
    without_audio_key,
    without_video_key,
)

NAMES = [kind.name for kind in KINDS]
PLAIN = plan_for("plain-24n1")
DOC = probe_document(PLAIN)
TAGGED_COLOUR = {
    "color_range": "tv",
    "color_space": "bt709",
    "color_transfer": "smpte170m",
    "color_primaries": "bt470bg",
}


class TestReadingADocument:
    def test_every_field_is_read_from_the_first_picture_and_the_first_sound(self) -> None:
        facts = facts_of(DOC)

        assert facts == ClipFacts(
            video_codec="h264",
            profile=PLAIN.expected().profile,
            pix_fmt="yuv420p",
            width=144,
            height=256,
            frames=25,
            decoded_frames=25,
            r_frame_rate="24/1",
            avg_frame_rate="24/1",
            colour=None,
            sample_aspect_ratio="1:1",
            seconds=float(DOC["streams"][0]["duration"]),
            audio=AudioFacts("aac", 48000, 2, float(DOC["streams"][1]["duration"])),
            tags=tuple(DOC["format"]["tags"].items()),
        )

    def test_numbers_may_come_as_text_or_as_numbers(self) -> None:
        as_text = with_video(DOC, width="144", nb_frames="25")
        as_numbers = with_video(DOC, width=144, nb_frames=25)

        assert facts_of(as_text) == facts_of(as_numbers)

    def test_a_clip_without_sound_has_no_audio_facts(self) -> None:
        assert facts_of(without_audio(DOC)).audio is None

    def test_the_sound_may_be_listed_before_the_picture(self) -> None:
        swapped = dict(DOC, streams=list(reversed(DOC["streams"])))

        assert facts_of(swapped) == facts_of(DOC)

    def test_only_the_first_picture_counts(self) -> None:
        second = dict(DOC["streams"][0], width=999)
        crowded = dict(DOC, streams=[*DOC["streams"], second])

        assert facts_of(crowded).width == 144

    def test_only_the_first_sound_counts(self) -> None:
        second = dict(DOC["streams"][1], channels=6)
        crowded = dict(DOC, streams=[*DOC["streams"], second])

        assert facts_of(crowded).audio == facts_of(DOC).audio

    def test_a_stream_that_is_not_an_object_is_skipped(self) -> None:
        odd = dict(DOC, streams=[7, "x", None, *DOC["streams"]])

        assert facts_of(odd) == facts_of(DOC)

    def test_a_missing_profile_reads_as_empty(self) -> None:
        assert facts_of(without_video_key(DOC, "profile")).profile == ""

    @pytest.mark.parametrize("key", ["codec_name", "sample_rate", "channels", "duration"])
    def test_a_sound_with_a_missing_field_is_refused(self, key: str) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe gave {key} None for {CLIP}"):
            facts_of(without_audio_key(DOC, key))

    @pytest.mark.parametrize("length", [0, 0.0, "0", "0.000000", 2, 1.5, "1.5"])
    def test_a_picture_length_may_be_zero_and_may_be_text_or_a_number(
        self, length: float | str
    ) -> None:
        assert facts_of(with_video(DOC, duration=length)).seconds == float(length)

    @pytest.mark.parametrize("length", [0, "0.000000", 2, 1.5, "1.5"])
    def test_a_sound_length_may_be_zero_and_may_be_text_or_a_number(
        self, length: float | str
    ) -> None:
        sound = facts_of(with_audio(DOC, duration=length)).audio

        assert sound is not None
        assert sound.seconds == float(length)

    def test_a_huge_frame_count_is_still_a_count(self) -> None:
        assert facts_of(with_video(DOC, nb_frames="9" * 30)).frames == int("9" * 30)


class TestRefusingADocument:
    @pytest.mark.parametrize("output", ["", "nope", "{", "[1, 2", "\x00", "{'a': 1}"])
    def test_text_that_is_not_json_is_refused(self, output: str) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe printed no usable JSON for {CLIP}"):
            parse_facts(output, CLIP)

    def test_a_repeated_key_is_refused_and_named(self) -> None:
        with pytest.raises(ClipError, match="'streams' appears twice"):
            parse_facts('{"streams": [], "streams": []}', CLIP)

    def test_a_repeated_key_that_is_very_long_is_cut_in_the_message(self) -> None:
        key = "k" * 5000

        with pytest.raises(ClipError) as raised:
            parse_facts(f'{{"{key}": 1, "{key}": 2}}', CLIP)

        assert str(raised.value).startswith(
            "ffprobe printed no usable JSON for clip.mp4: the key 'kkk"
        )
        assert len(str(raised.value)) < 400

    def test_a_non_finite_number_is_refused(self) -> None:
        with pytest.raises(ClipError, match="NaN is not a finite JSON number"):
            parse_facts('{"streams": [{"duration": NaN}]}', CLIP)

    @pytest.mark.parametrize("output", ["[]", '"x"', "5", "null", "{}", '{"streams": "x"}'])
    def test_a_document_without_a_list_of_streams_is_refused(self, output: str) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe printed no list of streams for {CLIP}"):
            parse_facts(output, CLIP)

    def test_a_document_with_streams_that_are_no_objects_has_no_picture(self) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe found no picture in {CLIP}"):
            parse_facts('{"streams": [1, "x"]}', CLIP)

    def test_a_file_with_only_sound_has_no_picture(self) -> None:
        sound_only = dict(DOC, streams=DOC["streams"][1:])

        with pytest.raises(ClipError, match=rf"ffprobe found no picture in {CLIP}"):
            facts_of(sound_only)

    @pytest.mark.parametrize("key", ["codec_name", "pix_fmt", "r_frame_rate", "avg_frame_rate"])
    @pytest.mark.parametrize("value", [None, "", "   ", 5, ["a"], True])
    def test_a_picture_field_that_is_not_a_name_is_refused(self, key: str, value: object) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe gave {key} .* for {CLIP}: expected a name"):
            facts_of(with_video(DOC, **{key: value}))

    @pytest.mark.parametrize("key", ["width", "height", "nb_frames", "nb_read_frames"])
    @pytest.mark.parametrize(
        "value", [None, "", "N/A", "x", -1, "-5", True, 1.5, "1.5", ["1"], {"a": 1}]
    )
    def test_a_count_that_is_not_a_whole_number_is_refused(self, key: str, value: object) -> None:
        pattern = rf"ffprobe gave {key} .* for {CLIP}: expected a non-negative whole number"

        with pytest.raises(ClipError, match=pattern):
            facts_of(with_video(DOC, **{key: value}))

    @pytest.mark.parametrize(
        "value", [None, "", "N/A", "abc", -1.0, "-0.5", "inf", "nan", True, []]
    )
    def test_a_picture_length_that_is_not_a_length_is_refused(self, value: object) -> None:
        with pytest.raises(
            ClipError, match=rf"ffprobe gave duration .* for {CLIP}: expected a len"
        ):
            facts_of(with_video(DOC, duration=value))

    @pytest.mark.parametrize("key", ["sample_rate", "channels"])
    @pytest.mark.parametrize("value", ["N/A", -3, 2.5, True])
    def test_a_sound_count_that_is_not_a_whole_number_is_refused(
        self, key: str, value: object
    ) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe gave {key} .* for {CLIP}"):
            facts_of(with_audio(DOC, **{key: value}))

    @pytest.mark.parametrize("value", ["N/A", "", -1, "inf"])
    def test_a_sound_length_that_is_not_a_length_is_refused(self, value: object) -> None:
        with pytest.raises(ClipError, match=rf"ffprobe gave duration .* for {CLIP}"):
            facts_of(with_audio(DOC, duration=value))

    def test_the_message_shows_the_odd_value_quoted_and_cut_short(self) -> None:
        with pytest.raises(ClipError) as raised:
            facts_of(with_video(DOC, width="x" * 5000))

        assert str(raised.value).startswith("ffprobe gave width 'xxxx")
        assert len(str(raised.value)) < 400

    @pytest.mark.parametrize("output", [5, None, b"{}", ["{}"]])
    def test_output_that_is_not_text_is_a_caller_error(self, output: object) -> None:
        with pytest.raises(ValueError, match="output must be a str"):
            parse_facts(output, CLIP)  # type: ignore[arg-type]

    @pytest.mark.parametrize("clip", ["", "  ", None, 5])
    def test_a_clip_name_that_is_no_text_is_a_caller_error(self, clip: object) -> None:
        with pytest.raises(ValueError, match="clip must be a non-empty text"):
            parse_facts("{}", clip)  # type: ignore[arg-type]


class TestColourAndTags:
    def test_no_colour_field_means_no_tags(self) -> None:
        assert facts_of(DOC).colour is None

    @pytest.mark.parametrize("word", ["unknown", "unspecified", "N/A", ""])
    def test_fields_that_say_nothing_mean_no_tags(self, word: str) -> None:
        silent = {key: word for key in TAGGED_COLOUR}

        assert facts_of(with_video(DOC, **silent)).colour is None

    def test_the_four_fields_come_in_range_space_transfer_primaries_order(self) -> None:
        assert facts_of(with_video(DOC, **TAGGED_COLOUR)).colour == (
            "tv",
            "bt709",
            "smpte170m",
            "bt470bg",
        )

    def test_one_tagged_field_is_enough_to_have_tags(self) -> None:
        assert facts_of(with_video(DOC, color_range="pc")).colour == ("pc", "", "", "")

    def test_a_field_that_says_unknown_next_to_a_tagged_one_is_kept_as_spelled(self) -> None:
        mixed = {**TAGGED_COLOUR, "color_space": "unknown"}

        assert facts_of(with_video(DOC, **mixed)).colour == (
            "tv",
            "unknown",
            "smpte170m",
            "bt470bg",
        )

    def test_a_colour_field_that_is_no_text_counts_as_missing(self) -> None:
        assert facts_of(with_video(DOC, color_range=5, color_space="bt709")).colour == (
            "",
            "bt709",
            "",
            "",
        )

    def test_container_tags_keep_their_order_and_their_text(self) -> None:
        tags = {"zeta": "1", "alpha": "ünï — 'q' \"d\"", AIGC_KEY: "{}"}

        assert facts_of(with_tags(DOC, tags)).tags == tuple(tags.items())

    @pytest.mark.parametrize("tags", [None, [], "x", 5, {}])
    def test_tags_that_are_no_object_or_empty_mean_none(self, tags: object) -> None:
        assert facts_of(with_tags(DOC, tags)).tags == ()

    def test_a_tag_whose_value_is_no_text_is_dropped(self) -> None:
        assert facts_of(with_tags(DOC, {"a": 1, "b": "x", "c": None})).tags == (("b", "x"),)

    @pytest.mark.parametrize("format_part", [None, [], "x", {}])
    def test_a_container_without_a_usable_format_block_has_no_tags(
        self, format_part: object
    ) -> None:
        assert facts_of(dict(DOC, format=format_part)).tags == ()

    def test_a_missing_format_block_has_no_tags(self) -> None:
        document = dict(DOC)
        del document["format"]

        assert facts_of(document).tags == ()

    @pytest.mark.parametrize("ratio", [None, ""])
    def test_a_missing_sample_aspect_ratio_reads_as_not_available(self, ratio: object) -> None:
        assert facts_of(with_video(DOC, sample_aspect_ratio=ratio)).sample_aspect_ratio == "N/A"

    def test_a_given_sample_aspect_ratio_is_kept(self) -> None:
        assert facts_of(with_video(DOC, sample_aspect_ratio="1665:1664")).sample_aspect_ratio == (
            "1665:1664"
        )


class TestFrameRates:
    @pytest.mark.parametrize(
        ("rate", "fps"),
        [
            ("24/1", 24.0),
            ("24", 24.0),
            ("30000/1001", 29.97002997),
            ("9600/401", 23.9401496),
            ("0/0", 0.0),
            ("1/0", 0.0),
            ("abc", 0.0),
        ],
    )
    def test_both_rates_are_numbers_and_unreadable_ones_are_zero(
        self, rate: str, fps: float
    ) -> None:
        facts = facts_of(with_video(DOC, r_frame_rate=rate, avg_frame_rate=rate))

        assert facts.fps == pytest.approx(fps)
        assert facts.avg_fps == pytest.approx(fps)

    def test_the_two_rates_are_kept_apart(self) -> None:
        facts = facts_of(with_video(DOC, r_frame_rate="24/1", avg_frame_rate="9600/401"))

        assert facts.fps == 24.0
        assert facts.avg_fps == pytest.approx(23.94015)


class TestReadingWithFfprobe:
    @pytest.fixture
    def programs(self, tmp_path: Path) -> FakePrograms:
        return FakePrograms(tmp_path, PLAIN)

    def test_ffprobe_is_asked_to_decode_and_count_every_frame_and_print_json(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        read_facts(tmp_path / CLIP, programs)

        assert programs.calls == [
            (
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(tmp_path / CLIP),
            )
        ]

    def test_the_answer_is_what_the_document_parses_to(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        assert read_facts(tmp_path / CLIP, programs) == facts_of(DOC)

    def test_the_time_limit_defaults_and_can_be_given(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        read_facts(tmp_path / CLIP, programs)
        read_facts(tmp_path / CLIP, programs, 2.5)

        assert [kwargs["timeout"] for kwargs in programs.kwargs] == [PROBE_TIMEOUT_S, 2.5]

    def test_a_relative_path_that_looks_like_an_option_reaches_ffprobe_as_an_absolute_one(
        self, programs: FakePrograms, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        read_facts(Path("-odd.mp4"), programs)

        assert programs.calls[0][-1] == str(tmp_path / "-odd.mp4")

    def test_messages_name_the_file_and_not_its_folder(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        programs.probe_stdout = b"{}"

        with pytest.raises(ClipError) as raised:
            read_facts(tmp_path / "name here.mp4", programs)

        assert str(raised.value) == "ffprobe printed no list of streams for name here.mp4"

    def test_a_timeout_says_how_long_ffprobe_had(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        programs.ffprobe_error = subprocess.TimeoutExpired("ffprobe", 2.5)

        with pytest.raises(ClipError) as raised:
            read_facts(tmp_path / CLIP, programs, 2.5)

        assert str(raised.value) == "ffprobe took longer than 2.5 s to read clip.mp4"

    def test_a_failure_carries_the_end_of_what_ffprobe_wrote(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        programs.ffprobe_error = failed(["ffprobe"], "progress\nInvalid data found when processing")

        with pytest.raises(ClipError) as raised:
            read_facts(tmp_path / CLIP, programs)

        assert str(raised.value) == (
            "ffprobe could not read clip.mp4: "
            "ffprobe failed (progress | Invalid data found when processing)"
        )

    def test_a_missing_program_is_reported_as_not_run(
        self, programs: FakePrograms, tmp_path: Path
    ) -> None:
        programs.ffprobe_error = FileNotFoundError(2, "No such file or directory: 'ffprobe'")

        with pytest.raises(
            ClipError, match=re.escape("ffprobe could not read clip.mp4: ffprobe could not run")
        ):
            read_facts(tmp_path / CLIP, programs)

    @pytest.mark.parametrize("stdout", [b"", b"\xff\xfe{", b"\x80\x81", b"not json"])
    def test_output_that_is_no_json_is_a_clip_error_and_not_a_decoding_error(
        self, programs: FakePrograms, tmp_path: Path, stdout: bytes
    ) -> None:
        programs.probe_stdout = stdout

        with pytest.raises(
            ClipError, match=re.escape("ffprobe printed no usable JSON for clip.mp4")
        ):
            read_facts(tmp_path / CLIP, programs)

    @pytest.mark.parametrize("path", ["clip.mp4", b"clip.mp4", None, 5])
    def test_a_path_that_is_no_path_is_a_caller_error(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            read_facts(path)  # type: ignore[arg-type]

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "5", None])
    def test_a_time_limit_that_is_no_positive_number_is_a_caller_error(
        self, tmp_path: Path, timeout: object
    ) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            read_facts(tmp_path / CLIP, timeout=timeout)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def shelf(tmp_path_factory: pytest.TempPathFactory) -> ClipShelf:
    return ClipShelf(tmp_path_factory.mktemp("facts"))


@requires_render
class TestAgainstRealFiles:
    @pytest.mark.parametrize("name", NAMES)
    def test_the_reader_agrees_with_an_independent_ffprobe_reading(
        self, shelf: ClipShelf, name: str
    ) -> None:
        path = shelf.clip(name)
        facts = read_facts(path)
        other = probe_clip(path)

        assert facts.video_codec == other.video["codec_name"]
        assert (facts.width, facts.height) == (other.video["width"], other.video["height"])
        assert facts.frames == int(other.video["nb_frames"])
        assert facts.decoded_frames == int(other.video["nb_read_frames"])
        assert (facts.r_frame_rate, facts.avg_frame_rate) == (
            other.video["r_frame_rate"],
            other.video["avg_frame_rate"],
        )
        assert facts.seconds == pytest.approx(float(other.video["duration"]))
        assert facts.tags == tuple(other.tags.items())

    @pytest.mark.parametrize("name", [name for name in NAMES if name != "silent"])
    def test_the_sound_agrees_with_an_independent_reading(
        self, shelf: ClipShelf, name: str
    ) -> None:
        audio = read_facts(shelf.clip(name)).audio
        other = probe_clip(shelf.clip(name)).audio
        assert audio is not None
        assert other is not None

        assert (audio.codec, audio.rate, audio.channels) == (
            other["codec_name"],
            int(other["sample_rate"]),
            other["channels"],
        )
        assert audio.seconds == pytest.approx(float(other["duration"]))

    def test_the_silent_clip_has_no_sound(self, shelf: ClipShelf) -> None:
        assert read_facts(shelf.clip("silent")).audio is None

    @pytest.mark.parametrize("name", NAMES)
    def test_every_real_clip_keeps_the_claims_of_its_kind(
        self, shelf: ClipShelf, name: str
    ) -> None:
        facts = read_facts(shelf.clip(name))

        assert claim_problems(facts, plan_for(name).expected()) == []

    def test_a_clip_of_another_kind_is_told_apart(self, shelf: ClipShelf) -> None:
        facts = read_facts(shelf.clip("silent"))

        assert claim_problems(facts, plan_for("plain-24n1").expected()) == [
            "there is no sound stream, expected one"
        ]

    def test_a_missing_file_is_a_clip_error(self, tmp_path: Path) -> None:
        with pytest.raises(ClipError, match=re.escape("ffprobe could not read nope.mp4")):
            read_facts(tmp_path / "nope.mp4")

    @pytest.mark.parametrize("content", [b"", b"just some text\n", b"\x00\x00\x00\x08free"])
    def test_a_file_that_is_no_clip_is_a_clip_error(self, tmp_path: Path, content: bytes) -> None:
        path = tmp_path / "odd 'name'.mp4"
        path.write_bytes(content)

        with pytest.raises(ClipError, match=re.escape("ffprobe could not read odd 'name'.mp4")):
            read_facts(path)

    def test_a_file_cut_before_its_index_has_no_picture_to_read(
        self, shelf: ClipShelf, tmp_path: Path
    ) -> None:
        path = tmp_path / "cut.mp4"
        path.write_bytes(shelf.clip("plain-24n1").read_bytes()[:40])

        with pytest.raises(ClipError, match=re.escape("ffprobe found no picture in cut.mp4")):
            read_facts(path)
