"""Reading ffprobe's JSON and the ebur128 summary into the facts and loudness of a file."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from deliver_docs import (
    GOOD_FACTS,
    MASTER_FACTS,
    NO_SUMMARY,
    PICTURE,
    SOUND,
    exactly,
    probe_document,
    summary,
    with_streams,
)
from dvrkit.deliver import UNSET_COLOUR, ColourTags, DeliveryError, Loudness, MediaFacts
from dvrkit.deliver_parse import parse_ebur128, parse_probe

UNREADABLE_SUMMARY = "could not read the loudness and true peak from the ebur128 summary"


class TestParseEbur128:
    def test_reads_the_closing_summary_and_not_the_running_log(self) -> None:
        assert parse_ebur128(summary("-14.2", "-1.3")) == Loudness(-14.2, -1.3)

    def test_digital_silence_reads_as_ffmpeg_prints_it(self) -> None:
        assert parse_ebur128(summary("-70.0", "-inf")) == Loudness(-70.0, -math.inf)

    def test_an_infinite_loudness_is_read_too(self) -> None:
        loudness = parse_ebur128(summary("-inf", "-inf"))

        assert (loudness.integrated, loudness.true_peak) == (-math.inf, -math.inf)

    def test_a_peak_above_full_scale_keeps_its_sign(self) -> None:
        assert parse_ebur128(summary("-16.8", "0.8")).true_peak == 0.8

    def test_values_printed_without_a_fraction_are_read(self) -> None:
        assert parse_ebur128(summary("-14", "-1")) == Loudness(-14.0, -1.0)

    def test_the_last_summary_wins_when_the_log_holds_two(self) -> None:
        text = summary("-30.0", "-9.0") + summary("-14.2", "-1.3")

        assert parse_ebur128(text) == Loudness(-14.2, -1.3)

    def test_lines_that_look_like_the_loudness_before_the_summary_are_ignored(self) -> None:
        text = "  I:        -30.0 LUFS\n  Peak:      -9.0 dBFS\n" + summary("-14.2", "-1.3")

        assert parse_ebur128(text) == Loudness(-14.2, -1.3)

    def test_the_first_loudness_line_of_the_closing_summary_counts(self) -> None:
        text = summary("-14.2", "-1.3").replace(
            "Threshold: -24.5", "I:  -3.0 LUFS\n    Threshold: -24.5"
        )

        assert parse_ebur128(text).integrated == -14.2

    def test_the_true_peak_is_not_taken_from_a_sample_peak_block(self) -> None:
        both = summary("-14.2", "-1.3").replace(
            "  True peak:", "  Sample peak:\n    Peak:       -9.9 dBFS\n\n  True peak:"
        )

        assert parse_ebur128(both) == Loudness(-14.2, -1.3)

    def test_a_summary_with_only_a_sample_peak_has_no_true_peak_to_read(self) -> None:
        text = summary("-14.2", "-1.3").replace("True peak", "Sample peak")

        with pytest.raises(DeliveryError, match=exactly(UNREADABLE_SUMMARY)):
            parse_ebur128(text)

    @pytest.mark.parametrize(
        "text", ["", "no summary here\n", "I: -14.0 LUFS\nTrue peak:\n Peak: -1.0 dBFS\n"]
    )
    def test_output_without_a_summary_is_an_error(self, text: str) -> None:
        with pytest.raises(DeliveryError, match=exactly(NO_SUMMARY)):
            parse_ebur128(text)

    @pytest.mark.parametrize(
        "text",
        [
            "Summary:\n  nothing useful\n",
            "Summary:\n  Integrated loudness:\n    I:  -14.0 LUFS\n",
            "Summary:\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n  stuff M: -20.0 I: -14.0 LUFS\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  -14.0\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  -14.0 LUFS\n  True peak:\n    Peak:  -1.0\n",
            "Summary:\n    I:  fast LUFS\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:-14.0 LUFS\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  -14.0LUFS\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  -14.0 LUFS\n  True peak:\n    Peak:-1.0 dBFS\n",
            "Summary:\n    I:  -14.0 LUFS\n  True peak:\n    Peak:  -1.0dBFS\n",
            "Summary:\n    I:  -14.0 LUFS\n  True peak:Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  inf LUFS\n  True peak:\n    Peak:  -1.0 dBFS\n",
            "Summary:\n    I:  -14.0 LUFS\n  True peak:\n    Peak:  inf dBFS\n",
        ],
        ids=[
            "nothing",
            "no peak",
            "no loudness",
            "loudness not at line start",
            "loudness without unit",
            "peak without unit",
            "loudness not a number",
            "loudness glued to its label",
            "loudness glued to its unit",
            "peak glued to its label",
            "peak glued to its unit",
            "peak glued to its heading",
            "loudness above all",
            "peak above all",
        ],
    )
    def test_a_summary_that_lacks_a_number_is_an_error(self, text: str) -> None:
        with pytest.raises(DeliveryError, match=exactly(UNREADABLE_SUMMARY)):
            parse_ebur128(text)


def facts_document(**video: object) -> dict[str, Any]:
    """The ffprobe document of the good master, with some picture fields replaced."""
    document = probe_document(MASTER_FACTS)
    document["streams"][0].update(video)
    return document


def parsed(document: object) -> MediaFacts:
    return parse_probe(json.dumps(document).encode(), Path("clip.mov"))


def unusable(what: str, value: object) -> str:
    return f"ffprobe gave no usable {what} for clip.mov ({value!r})"


MISSING = "missing"


def spoil_stream_field(document: dict[str, Any], kind: int, field: str, damage: object) -> object:
    """Spoils one field of a stream; the answer is the value the error must then show."""
    stream = document["streams"][kind]
    if damage == MISSING:
        del stream[field]
        return None
    stream[field] = damage
    return damage


class TestParseProbe:
    @pytest.mark.parametrize(
        "facts",
        [
            MASTER_FACTS,
            GOOD_FACTS,
            replace(MASTER_FACTS, colour=UNSET_COLOUR),
            replace(MASTER_FACTS, video_profile="", pix_fmt="", frames=0, audio_samples=0),
            replace(MASTER_FACTS, fps=29.97, sample_rate=44100, channels=6),
        ],
        ids=["master", "delivered", "untagged", "bare", "other format"],
    )
    def test_every_fact_survives_the_trip_through_ffprobe_json(self, facts: MediaFacts) -> None:
        assert parsed(probe_document(facts)) == facts

    def test_a_frame_rate_printed_as_a_ratio_is_read_as_a_number(self) -> None:
        facts = parsed(facts_document(r_frame_rate="30000/1001"))

        assert facts.fps == pytest.approx(29.97003, abs=1e-5)

    def test_the_first_stream_of_each_kind_is_the_one_read(self) -> None:
        other_picture = {**PICTURE, "width": 640, "codec_name": "mjpeg"}
        streams = [{"codec_type": "data"}, PICTURE, other_picture, SOUND, SOUND | {"channels": 6}]

        facts = parsed(with_streams(streams))

        assert (facts.width, facts.video_codec, facts.channels) == (1080, "prores", 2)

    def test_a_file_without_sound_is_rejected_by_name(self) -> None:
        with pytest.raises(DeliveryError, match=r"^clip\.mov has no audio stream$"):
            parsed(with_streams([PICTURE]))

    def test_a_file_without_a_picture_is_rejected_by_name(self) -> None:
        with pytest.raises(DeliveryError, match=r"^clip\.mov has no video stream$"):
            parsed(with_streams([SOUND]))

    @pytest.mark.parametrize("streams", [[], None])
    def test_a_file_with_no_streams_at_all_has_no_picture(self, streams: object) -> None:
        with pytest.raises(DeliveryError, match="has no video stream"):
            parsed(with_streams(streams))

    def test_a_document_with_no_stream_list_has_no_picture(self) -> None:
        with pytest.raises(DeliveryError, match="has no video stream"):
            parsed({"format": {"duration": "2.0"}})

    @pytest.mark.parametrize("output", [b"", b"not json", b"\xff\xfe", b"[" * 100_000])
    def test_output_that_is_not_json_is_rejected(self, output: bytes) -> None:
        with pytest.raises(DeliveryError, match=r"did not print JSON for clip\.mov"):
            parse_probe(output, Path("clip.mov"))

    @pytest.mark.parametrize("output", [b"[]", b"3", b"null", b'"text"'])
    def test_json_that_is_not_an_object_is_rejected(self, output: bytes) -> None:
        with pytest.raises(DeliveryError, match=r"did not print an object for clip\.mov"):
            parse_probe(output, Path("clip.mov"))

    @pytest.mark.parametrize(
        ("output", "reason"),
        [
            (b'{"streams": [], "streams": []}', "the key 'streams' appears twice in one object"),
            (b'{"format": {"duration": NaN}}', "NaN is not a finite JSON number"),
            (b'{"format": {"duration": 1e999}}', "1e999 is not a finite JSON number"),
            (
                b'{"format": {"duration": 1' + b"0" * 400 + b"}}",
                "100000000000... (401 characters) is not a finite JSON number",
            ),
        ],
        ids=["key-twice", "nan", "1e999", "huge-int"],
    )
    def test_loose_json_is_rejected_with_its_reason(self, output: bytes, reason: str) -> None:
        with pytest.raises(DeliveryError) as caught:
            parse_probe(output, Path("clip.mov"))
        assert str(caught.value) == f"ffprobe printed JSON that is refused for clip.mov: {reason}"

    def test_a_long_repeated_key_is_clipped_in_the_message(self) -> None:
        key = b"k" * 5000
        with pytest.raises(DeliveryError) as caught:
            parse_probe(b'{"' + key + b'": 1, "' + key + b'": 2}', Path("clip.mov"))
        assert str(caught.value).endswith("…")
        assert len(str(caught.value)) < 300

    def test_a_byte_that_is_not_utf8_is_replaced_not_refused(self) -> None:
        output = json.dumps(with_streams([PICTURE, SOUND])).encode()
        broken = output.replace(b'"pcm_s16le"', b'"pcm_\xffs16le"')
        assert parse_probe(broken, Path("clip.mov")).audio_codec == "pcm_\ufffds16le"

    @pytest.mark.parametrize(
        ("kind", "field", "what"),
        [
            (0, "width", "picture width"),
            (0, "height", "picture height"),
            (0, "r_frame_rate", "frame rate"),
            (1, "sample_rate", "sample rate"),
            (1, "channels", "channel count"),
        ],
    )
    @pytest.mark.parametrize("damage", [MISSING, "N/A", None, "", "abc"])
    def test_a_number_ffprobe_does_not_know_is_named_in_the_error(
        self, kind: int, field: str, what: str, damage: object
    ) -> None:
        document = probe_document(MASTER_FACTS)
        shown = spoil_stream_field(document, kind, field, damage)

        with pytest.raises(DeliveryError, match=exactly(unusable(what, shown))):
            parsed(document)

    @pytest.mark.parametrize(
        ("kind", "what"), [(0, "picture codec"), (1, "sound codec")], ids=["picture", "sound"]
    )
    @pytest.mark.parametrize("damage", [MISSING, None, "", 5])
    def test_a_codec_name_that_is_not_a_name_is_named_in_the_error(
        self, kind: int, what: str, damage: object
    ) -> None:
        document = probe_document(MASTER_FACTS)
        shown = spoil_stream_field(document, kind, "codec_name", damage)

        with pytest.raises(DeliveryError, match=exactly(unusable(what, shown))):
            parsed(document)

    def test_a_codec_ffprobe_cannot_name_is_kept_as_it_prints_it(self) -> None:
        assert parsed(facts_document(codec_name="unknown")).video_codec == "unknown"

    @pytest.mark.parametrize("rate", ["0/0", "30/0", "fast", "30/x"])
    def test_a_frame_rate_that_is_not_a_ratio_is_rejected(self, rate: str) -> None:
        with pytest.raises(DeliveryError, match=exactly(unusable("frame rate", rate))):
            parsed(facts_document(r_frame_rate=rate))

    @pytest.mark.parametrize("duration", ["N/A", None, "", "nan", "inf", "-1", "-0.5", "soon"])
    def test_a_duration_that_is_not_a_length_is_rejected(self, duration: object) -> None:
        document = probe_document(MASTER_FACTS)
        document["format"]["duration"] = duration

        with pytest.raises(DeliveryError, match=exactly(unusable("duration", duration))):
            parsed(document)

    @pytest.mark.parametrize("format_", [{}, None])
    def test_a_missing_format_section_leaves_no_duration(self, format_: object) -> None:
        document = probe_document(MASTER_FACTS)
        document["format"] = format_

        with pytest.raises(DeliveryError, match=exactly(unusable("duration", None))):
            parsed(document)

    def test_a_missing_format_key_leaves_no_duration(self) -> None:
        document = probe_document(MASTER_FACTS)
        del document["format"]

        with pytest.raises(DeliveryError, match=exactly(unusable("duration", None))):
            parsed(document)

    @pytest.mark.parametrize(
        ("printed", "length"),
        [("0", 0.0), ("0.000000", 0.0), (0, 0.0), (25.73, 25.73), ("25.73", 25.73)],
    )
    def test_a_length_of_zero_or_more_is_read(self, printed: object, length: float) -> None:
        document = probe_document(MASTER_FACTS)
        document["format"]["duration"] = printed

        assert parsed(document).duration == length

    def test_the_error_shows_the_value_that_could_not_be_read(self) -> None:
        message = "ffprobe gave no usable picture width for clip.mov ('N/A')"

        with pytest.raises(DeliveryError, match=exactly(message)):
            parsed(facts_document(width="N/A"))

    @pytest.mark.parametrize(("damage", "reason"), [("", "not a name: ''"), (5, "not a name: 5")])
    def test_a_name_that_is_not_one_keeps_the_reason_as_the_cause(
        self, damage: object, reason: str
    ) -> None:
        with pytest.raises(DeliveryError) as caught:
            parsed(facts_document(codec_name=damage))

        assert str(caught.value.__cause__) == reason

    @pytest.mark.parametrize("duration", ["-1", "nan", "inf"])
    def test_a_length_that_is_not_one_keeps_the_reason_as_the_cause(self, duration: str) -> None:
        document = probe_document(MASTER_FACTS)
        document["format"]["duration"] = duration

        with pytest.raises(DeliveryError) as caught:
            parsed(document)

        assert str(caught.value.__cause__) == f"not a length: {duration!r}"

    @pytest.mark.parametrize(
        ("printed", "count"),
        [
            ("772", 772),
            (772, 772),
            ("0", 0),
            ("N/A", 0),
            (None, 0),
            ("", 0),
            ("-5", 0),
            (" 12", 0),
            ("12\n", 0),
            ("1.5", 0),
            ("²", 0),
            ("٣", 0),
        ],
    )
    def test_a_frame_count_ffprobe_does_not_know_is_zero(self, printed: object, count: int) -> None:
        assert parsed(facts_document(nb_frames=printed)).frames == count

    def test_a_missing_frame_count_is_zero(self) -> None:
        document = probe_document(MASTER_FACTS)
        del document["streams"][0]["nb_frames"]

        assert parsed(document).frames == 0

    @pytest.mark.parametrize(
        ("sound", "samples"),
        [
            ({"time_base": "1/48000", "duration_ts": 96000}, 96000),
            ({"time_base": "1/48000", "duration_ts": "96000"}, 96000),
            ({"time_base": "1/90000", "duration_ts": 96000}, 0),
            ({"time_base": "1/48000", "duration_ts": "N/A"}, 0),
            ({"time_base": "1/48000"}, 0),
            ({"duration_ts": 96000}, 0),
            ({"time_base": "0/1", "duration_ts": 96000}, 0),
            ({"time_base": "N/A", "duration_ts": 96000}, 0),
            ({"time_base": "1/0", "duration_ts": 96000}, 0),
            ({"time_base": "0/0", "duration_ts": 96000}, 0),
            ({"time_base": None, "duration_ts": 96000}, 0),
            ({"time_base": [1, 48000], "duration_ts": 96000}, 0),
        ],
        ids=[
            "samples",
            "samples as text",
            "other time base",
            "unknown count",
            "no count",
            "no time base",
            "zero time base",
            "unknown time base",
            "division by zero",
            "zero over zero",
            "null time base",
            "time base as a list",
        ],
    )
    def test_the_sample_count_is_known_only_when_the_stream_counts_in_samples(
        self, sound: dict[str, object], samples: int
    ) -> None:
        document = probe_document(replace(MASTER_FACTS, audio_samples=0))
        document["streams"][1].update(sound)

        assert parsed(document).audio_samples == samples

    def test_a_sound_with_no_sample_rate_to_count_by_has_no_sample_count(self) -> None:
        document = probe_document(MASTER_FACTS)
        document["streams"][1]["sample_rate"] = "0"

        facts = parsed(document)

        assert (facts.sample_rate, facts.audio_samples) == (0, 0)

    def test_tags_ffprobe_leaves_out_read_as_empty(self) -> None:
        facts = parsed(probe_document(replace(MASTER_FACTS, colour=UNSET_COLOUR)))

        assert facts.colour == UNSET_COLOUR

    def test_each_tag_lands_in_its_own_place(self) -> None:
        tags = ColourTags("smpte170m", "log", "bt2020", "pc")

        assert parsed(probe_document(replace(MASTER_FACTS, colour=tags))).colour == tags

    def test_the_profile_and_pixel_format_are_kept_for_the_report(self) -> None:
        facts = parsed(probe_document(MASTER_FACTS))

        assert (facts.video_profile, facts.pix_fmt) == ("Standard", "yuv422p10le")
