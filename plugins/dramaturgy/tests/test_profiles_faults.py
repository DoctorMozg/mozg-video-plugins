"""Loading the profiles: how each fault of a file is reported."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.rates import RatePack
from profile_docs import SOURCE, Json, fact, refused

Files = Callable[[], tuple[Json, Json]]
Edit = Callable[[Json], object]


TOP_LEVEL_FAULTS = [
    pytest.param(lambda d: d.pop("name"), "the file is missing ['name']", id="no name"),
    pytest.param(lambda d: d.pop("kind"), "the file is missing ['kind']", id="no kind"),
    pytest.param(lambda d: d.pop("rates"), "the file is missing ['rates']", id="no rates"),
    pytest.param(lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown"),
    pytest.param(
        lambda d: d.update(kind="tv"),
        "kind must be one of ['generator', 'voice', 'image', 'music', 'sound'], got 'tv'",
        id="kind unknown",
    ),
    pytest.param(lambda d: d.update(kind=3), "kind must be text, got a number", id="kind number"),
    pytest.param(lambda d: d.update(name=3), "name must be text, got a number", id="name number"),
    pytest.param(
        lambda d: d.update(name="Gen"), "a profile name is lower case letters", id="name spelling"
    ),
    pytest.param(
        lambda d: d.update(revision=1.5),
        "revision must be a whole number, got 1.5",
        id="revision fractional",
    ),
    pytest.param(
        lambda d: d.update(revision=0),
        "the revision of gen-a must be a whole number, 1 or more, got 0",
        id="revision zero",
    ),
    pytest.param(lambda d: d.update(what=3), "what must be text, got a number", id="what number"),
    pytest.param(
        lambda d: d.update(what="two\nlines"), "must be a single clean line", id="what two lines"
    ),
]

ROW_FAULTS = [
    pytest.param(
        lambda d: d.update(facts=[]), "facts must be an object, got a list", id="facts list"
    ),
    pytest.param(
        lambda d: d["facts"].pop("clip_window"),
        "facts is missing ['clip_window']",
        id="missing row",
    ),
    pytest.param(
        lambda d: d["facts"].update(mood=1), "facts has unknown keys ['mood']", id="unknown row"
    ),
    pytest.param(
        lambda d: d["facts"].update(clip_window=None),
        "facts.clip_window must be an object, got null",
        id="null row",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window").pop("evidence"),
        "facts.clip_window is missing ['evidence']",
        id="no evidence key",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window").pop("value"),
        "facts.clip_window is missing ['value']",
        id="no value key",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window").update(extra=1),
        "facts.clip_window has unknown keys ['extra']",
        id="unknown row key",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window")["evidence"].clear(),
        "needs at least one evidence entry",
        id="empty evidence",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window")["evidence"][0].update(kind="rumour"),
        "facts.clip_window.evidence[0].kind must be one of",
        id="evidence kind",
    ),
]

VALUE_FAULTS = [
    pytest.param(
        lambda d: fact(d, "clip_window").update(value=[4, 30]),
        "facts.clip_window.value must be an object, got a list",
        id="window list",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window").update(value={"low": 30, "high": 4}),
        "facts.clip_window.value: a band cannot have its low end 30 above its high end 4",
        id="window reversed",
    ),
    pytest.param(
        lambda d: fact(d, "clip_window").update(value={"low": 4.5, "high": 30}),
        "the clip window of gen-a must run between whole numbers, got 4.5 to 30",
        id="window fractional",
    ),
    pytest.param(
        lambda d: fact(d, "speech_audio").update(value="yes"),
        "facts.speech_audio.value must be true or false, got text",
        id="speech text",
    ),
    pytest.param(
        lambda d: fact(d, "lipsync_cap_s").update(value="long"),
        "facts.lipsync_cap_s.value must be a finite number, got text",
        id="cap text",
    ),
    pytest.param(
        lambda d: fact(d, "internal_cut_min_s").update(value="13"),
        "facts.internal_cut_min_s.value must be a finite number, got text",
        id="cut text",
    ),
    pytest.param(
        lambda d: fact(d, "characters_in_frame_max").update(value=2.5),
        "facts.characters_in_frame_max.value must be a whole number, got 2.5",
        id="characters fractional",
    ),
    pytest.param(
        lambda d: fact(d, "in_frame_text_max_words").update(value=None),
        "facts.in_frame_text_max_words.value must be a whole number, got null",
        id="words null",
    ),
    pytest.param(
        lambda d: fact(d, "camera_slot").update(value="dial"),
        "facts.camera_slot.value must be one of ['text', 'parameter'], got 'dial'",
        id="camera slot",
    ),
    pytest.param(
        lambda d: fact(d, "beat_price_s").update(value=0),
        "beat_price_s of gen-a must be a positive number, got 0",
        id="beat price zero",
    ),
    pytest.param(
        lambda d: fact(d, "internal_cut_min_s").update(value=2),
        "internal_cut_min_s of gen-a is 2 s, outside its clip window 4 to 30",
        id="cut outside the window",
    ),
    pytest.param(
        lambda d: fact(d, "arc_link_max_s").update(value=13),
        "a short link of 13 s of gen-a reaches the arc floor of 13 s alone",
        id="link as long as the floor",
    ),
    pytest.param(
        lambda d: fact(d, "output_lengths").update(value={"asked_s": 5, "frames": 124}),
        "facts.output_lengths.value must be a list, got an object",
        id="measured lengths not a list",
    ),
    pytest.param(
        lambda d: fact(d, "output_lengths").update(value=[{"asked_s": 5}]),
        "facts.output_lengths.value[0] is missing ['frames']",
        id="measured length without frames",
    ),
    pytest.param(
        lambda d: fact(d, "output_lengths").update(value=[{"asked_s": 5, "frames": 124.5}]),
        "facts.output_lengths.value[0].frames must be a whole number, got 124.5",
        id="frames fractional",
    ),
    pytest.param(
        lambda d: fact(d, "output_lengths").update(value=[{"asked_s": 5, "frames": 100}]),
        "output_lengths of gen-a at 5 s is 100 frames, shorter than the length asked at 24 fps",
        id="take shorter than asked",
    ),
    pytest.param(
        lambda d: fact(d, "output_lengths").update(value=[]),
        "output_lengths of gen-a is empty; leave it null instead",
        id="no measured length",
    ),
    pytest.param(
        lambda d: fact(d, "output_sizes").update(
            value=[{"tier": "720p", "aspect_ratio": "9:16", "width": 768, "height": 1344}]
        ),
        "the output size 768x1344 is not of the tier 720p: a tier names the short side",
        id="size of another tier",
    ),
    pytest.param(
        lambda d: fact(d, "output_sizes").update(
            value=[{"tier": "720p", "aspect_ratio": "1:1", "width": 720, "height": 720}]
        ),
        "output_sizes of gen-a at 720p 1:1 is a ratio the generator does not make",
        id="size of a ratio not made",
    ),
    pytest.param(
        lambda d: fact(d, "output_sizes").update(
            value=[{"tier": "720p", "aspect_ratio": "9:16", "width": 720, "height": 1280}] * 2
        ),
        "output_sizes of gen-a at 720p 9:16 is given twice",
        id="size given twice",
    ),
    pytest.param(
        lambda d: fact(d, "output_audio").update(value={"codec": "aac", "sample_rate_hz": 32000}),
        "facts.output_audio.value is missing ['channels']",
        id="sound track without channels",
    ),
    pytest.param(
        lambda d: fact(d, "output_audio").update(
            value={"codec": "aac", "sample_rate_hz": "32k", "channels": 2}
        ),
        "facts.output_audio.value.sample_rate_hz must be a whole number, got text",
        id="sample rate as text",
    ),
]

REQUEST_ROW_FAULTS = [
    pytest.param(
        lambda d: fact(d, "endpoints").update(value=["a/b/c"]),
        "facts.endpoints.value must be an object, got a list",
        id="endpoints list",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].pop("image_to_video"),
        "facts.endpoints.value is missing ['image_to_video']",
        id="a task without its endpoint",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].update(video_to_video="a/b/c"),
        "facts.endpoints.value has unknown keys ['video_to_video']",
        id="a task nobody uses",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].update(text_to_video="text"),
        "facts.endpoints.value: the text_to_video endpoint must be an endpoint path such as "
        "owner/model/task, got 'text'",
        id="endpoint without an owner",
    ),
    pytest.param(
        lambda d: fact(d, "endpoints")["value"].update(reference_to_video="A/B"),
        "the reference_to_video endpoint must be an endpoint path",
        id="endpoint in capitals",
    ),
    pytest.param(
        lambda d: fact(d, "output_fps").update(value=0),
        "output_fps of gen-a must be a positive number, got 0",
        id="fps zero",
    ),
    pytest.param(
        lambda d: fact(d, "output_fps").update(value="24"),
        "facts.output_fps.value must be a finite number, got text",
        id="fps text",
    ),
    pytest.param(
        lambda d: fact(d, "resolutions").update(value="720p"),
        "facts.resolutions.value must be a list, got text",
        id="resolutions text",
    ),
    pytest.param(
        lambda d: fact(d, "resolutions").update(value=[720]),
        "facts.resolutions.value[0] must be text, got a number",
        id="resolution number",
    ),
    pytest.param(
        lambda d: fact(d, "resolutions").update(value=[]),
        "resolutions of gen-a must name at least one value",
        id="no resolution",
    ),
    pytest.param(
        lambda d: fact(d, "resolutions").update(value=["720p", "HD"]),
        "resolutions of gen-a holds 'HD', which is not written like 720p",
        id="resolution spelling",
    ),
    pytest.param(
        lambda d: fact(d, "resolutions").update(value=["720p", "720p"]),
        "resolutions of gen-a names a value twice: ['720p', '720p']",
        id="resolution twice",
    ),
    pytest.param(
        lambda d: fact(d, "aspect_ratios").update(value=["9x16"]),
        "aspect_ratios of gen-a holds '9x16', which is not written like 9:16",
        id="ratio spelling",
    ),
    pytest.param(
        lambda d: fact(d, "aspect_ratios").update(value=["0:16"]),
        "aspect_ratios of gen-a holds '0:16', which is not written like 9:16",
        id="ratio with a zero side",
    ),
    pytest.param(
        lambda d: fact(d, "reference_counts")["value"].update(images=0),
        "facts.reference_counts.value: the most images one request takes must be a whole "
        "number, 1 or more, got 0",
        id="no image reference allowed",
    ),
    pytest.param(
        lambda d: fact(d, "reference_counts")["value"].pop("files"),
        "facts.reference_counts.value is missing ['files']",
        id="no total",
    ),
    pytest.param(
        lambda d: fact(d, "reference_counts")["value"].update(audios=2.5),
        "facts.reference_counts.value.audios must be a whole number, got 2.5",
        id="audio count fractional",
    ),
    pytest.param(
        lambda d: fact(d, "audio_min_s").update(value=0),
        "audio_min_s of gen-a must be a positive number, got 0",
        id="shortest voice zero",
    ),
    pytest.param(
        lambda d: fact(d, "audio_min_s").update(value=31),
        "audio_min_s of gen-a is 31 s, above the longest voice of 30.2 s",
        id="shortest voice above the longest",
    ),
    pytest.param(
        lambda d: fact(d, "audio_needs_reference").update(value="yes"),
        "facts.audio_needs_reference.value must be true or false, got text",
        id="audio rule text",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts").update(value=["style", "mood"]),
        "facts.prompt_parts.value[1] must be one of",
        id="unknown prompt part",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts").update(value=["style", "style"]),
        "prompt_parts of gen-a names a part twice: ['style', 'style']",
        id="prompt part twice",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts").update(value=[]),
        "prompt_parts of gen-a must name at least one part",
        id="no prompt part",
    ),
    pytest.param(
        lambda d: d["facts"].pop("prompt_parts_on_frame"),
        "facts is missing ['prompt_parts_on_frame']",
        id="no prompt parts on a frame",
    ),
    pytest.param(
        lambda d: fact(d, "prompt_parts_on_frame").update(value=["action", "mood"]),
        "facts.prompt_parts_on_frame.value[1] must be one of",
        id="unknown prompt part on a frame",
    ),
    pytest.param(
        lambda d: (
            fact(d, "prompt_parts").update(value=["action"]),
            fact(d, "prompt_parts_on_frame").update(value=["camera"]),
        ),
        "prompt_parts_on_frame of gen-a holds 'camera', which its prompt_parts does not name",
        id="prompt part on a frame outside the prompt",
    ),
    pytest.param(
        lambda d: (
            fact(d, "prompt_parts").update(value=["action", "camera"]),
            fact(d, "prompt_parts_on_frame").update(value=["camera", "action"]),
        ),
        "prompt_parts_on_frame of gen-a holds 'action' out of the order of its prompt_parts",
        id="prompt parts on a frame out of order",
    ),
]

REQUEST_SHAPE_FAULTS = [
    pytest.param(
        lambda d: d["facts"].pop("request"),
        "facts is missing ['request']",
        id="no request row",
    ),
    pytest.param(
        lambda d: fact(d, "request").pop("evidence"),
        "facts.request is missing ['evidence']",
        id="request row without evidence",
    ),
    pytest.param(
        lambda d: fact(d, "request").update(value="image_urls"),
        "facts.request.value must be an object, got text",
        id="request row text",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].pop("tier"),
        "facts.request.value is missing ['tier']",
        id="no tier spelling",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(seed=1),
        "facts.request.value has unknown keys ['seed']",
        id="unknown request member",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["references"].update(document="doc_urls"),
        "facts.request.value.references has unknown keys ['document']",
        id="unknown reference kind",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["references"].pop("audio"),
        "facts.request.value.references is missing ['audio']",
        id="reference kind left out",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["references"].update(video="image_urls"),
        "the reference fields must differ from each other",
        id="two kinds in one list",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["aspects"].update(video_to_video="aspect_ratio"),
        "facts.request.value.aspects has unknown keys ['video_to_video']",
        id="aspect field of a task that is not exported",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["target_audio"].update(video_to_video="x_url"),
        "facts.request.value.target_audio has unknown keys ['video_to_video']",
        id="target audio field of a task that is not exported",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].pop("target_audio"),
        "facts.request.value is missing ['target_audio']",
        id="request row without the song field",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(
            target_audio={
                "text_to_video": "Target",
                "image_to_video": None,
                "reference_to_video": None,
            }
        ),
        "the target audio field of text_to_video must be an input field name",
        id="target audio spelling",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].pop("first_frame"),
        "facts.request.value is missing ['first_frame']",
        id="request row without the first frame field",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(first_frame="First Frame"),
        "the first frame field must be an input field name",
        id="first frame spelling",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].pop("last_frame"),
        "facts.request.value is missing ['last_frame']",
        id="request row without the last frame field",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(last_frame="end_image_url"),
        "facts.request.value: a last frame field needs a first frame field",
        id="last frame without a first frame field",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"]["target_audio"].update(text_to_video="target_url"),
        "target_audio_min_s of gen-a is unset, but its request names a target audio field",
        id="target audio field without its shortest clip",
    ),
    pytest.param(
        lambda d: fact(d, "target_audio_min_s").update(value=2),
        "target_audio_min_s of gen-a is 2 s, but no endpoint of its request takes a target audio",
        id="shortest target audio without a field",
    ),
    pytest.param(
        lambda d: (
            fact(d, "request")["value"]["target_audio"].update(text_to_video="target_url"),
            fact(d, "target_audio_min_s").update(value=-2),
        ),
        "target_audio_min_s of gen-a must be a positive number, got -2",
        id="shortest target audio below zero",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(token="@Image{n}"),
        "the reference token must hold the slot {kind} once",
        id="token without the kind",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(tier="{short}x"),
        "the tier spelling must make a tier such as 720p",
        id="tier spelling without a p",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(duration="float"),
        "facts.request.value.duration must be one of ['text', 'number'], got 'float'",
        id="length form unknown",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(audio_flag="Generate Audio"),
        "the audio flag must be an input field name",
        id="audio switch spelling",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(fixed={"resolution": "720P"}),
        "the fixed inputs ['resolution'] are also written by the exporter",
        id="fixed input the exporter writes",
    ),
    pytest.param(
        lambda d: fact(d, "request")["value"].update(fixed={"mode": 1}),
        "facts.request.value.fixed.mode must be text, got a number",
        id="fixed input number",
    ),
]

NOTE_AND_RATE_FAULTS = [
    pytest.param(
        lambda d: d.update(notes=[]), "notes must be an object, got a list", id="notes list"
    ),
    pytest.param(
        lambda d: d["notes"].update(extra=3),
        "notes.extra must be an object, got a number",
        id="note number",
    ),
    pytest.param(
        lambda d: d["notes"]["reference_limits"].update(value=1),
        "notes.reference_limits has unknown keys ['value']",
        id="note with a value",
    ),
    pytest.param(
        lambda d: d["notes"]["reference_limits"].pop("evidence"),
        "notes.reference_limits is missing ['evidence']",
        id="note without evidence",
    ),
    pytest.param(
        lambda d: d["notes"].update(clip_window=d["notes"]["reference_limits"]),
        "notes.clip_window has the id of a value row; a row is one or the other",
        id="note id of a value row",
    ),
    pytest.param(
        lambda d: d["notes"].update(Bad_Id=d["notes"]["reference_limits"]),
        "a row id of gen-a is a lower case word with underscores; got 'Bad_Id'",
        id="note id spelling",
    ),
    pytest.param(
        lambda d: d.update(rates=[]), "rates must be an object, got a list", id="rates list"
    ),
    pytest.param(lambda d: d["rates"].clear(), "rates is missing ['lipsync_words']", id="no links"),
    pytest.param(
        lambda d: d["rates"].update(extra="x"), "rates has unknown keys ['extra']", id="stray link"
    ),
    pytest.param(
        lambda d: d["rates"].update(lipsync_words="nope"),
        "rates.lipsync_words: there is no rate 'nope'",
        id="unknown rate",
    ),
    pytest.param(
        lambda d: d["rates"].update(lipsync_words=5),
        "(1 problem(s)): rates.lipsync_words must be text, got a number",
        id="rate number",
    ),
    pytest.param(
        lambda d: d["rates"].update(lipsync_words="tempo.eleven_v3"),
        "lipsync_words of gen-a is tempo.eleven_v3, in words per second; "
        "it must be in words per 15 s",
        id="rate in the wrong unit",
    ),
]

VOICE_FAULTS = [
    pytest.param(
        lambda d: d["facts"].pop("ssml_breaks"),
        "facts is missing ['ssml_breaks']",
        id="missing row",
    ),
    pytest.param(
        lambda d: d["facts"].update(clip_window=fact(d, "ssml_breaks")),
        "facts has unknown keys ['clip_window']",
        id="row of a generator",
    ),
    pytest.param(
        lambda d: fact(d, "ssml_breaks").update(value="no"),
        "facts.ssml_breaks.value must be true or false, got text",
        id="ssml text",
    ),
    pytest.param(
        lambda d: fact(d, "takes_speed").update(value="no"),
        "facts.takes_speed.value must be true or false, got text",
        id="speed text",
    ),
    pytest.param(
        lambda d: fact(d, "tags_per_segment").update(value={"low": 3, "high": 1}),
        "facts.tags_per_segment.value: a band cannot have its low end 3 above its high end 1",
        id="tags reversed",
    ),
    pytest.param(
        lambda d: fact(d, "tags_per_segment").update(value={"low": -1, "high": 3}),
        "the tags per segment of voice-a cannot start below 0",
        id="tags negative",
    ),
    pytest.param(
        lambda d: fact(d, "endpoint").update(value="tts"),
        "the endpoint of voice-a must be an endpoint path such as owner/model/task, got 'tts'",
        id="endpoint without an owner",
    ),
    pytest.param(
        lambda d: fact(d, "endpoint").update(value=3),
        "facts.endpoint.value must be text, got a number",
        id="endpoint number",
    ),
    pytest.param(
        lambda d: fact(d, "default_voice").update(value=" "),
        "the default voice of voice-a must be a non-empty text, got ' '",
        id="no default voice",
    ),
    pytest.param(
        lambda d: d["rates"].pop("tempo"), "rates is missing ['tempo']", id="no tempo link"
    ),
    pytest.param(
        lambda d: d["rates"].update(lipsync_words="lipsync.words_per_15s"),
        "rates has unknown keys ['lipsync_words']",
        id="link of a generator",
    ),
    pytest.param(
        lambda d: d["rates"].update(tempo="speed.elevenlabs_setting"),
        "tempo of voice-a is speed.elevenlabs_setting, in times the natural tempo; "
        "it must be in words per second",
        id="tempo in the wrong unit",
    ),
    pytest.param(
        lambda d: d["rates"].update(speed="tempo.eleven_v3"),
        "speed of voice-a is tempo.eleven_v3, in words per second; "
        "it must be in times the natural tempo",
        id="speed in the wrong unit",
    ),
]


class TestGeneratorFileFaults:
    def test_the_top_level_must_be_an_object(self, profile_pack: RatePack) -> None:
        assert refused([], profile_pack) == (
            f"{SOURCE} breaks its own rules (1 problem(s)): the file must be an object, got a list"
        )

    @pytest.mark.parametrize(
        ("edit", "fragment"),
        [
            *TOP_LEVEL_FAULTS,
            *ROW_FAULTS,
            *VALUE_FAULTS,
            *REQUEST_ROW_FAULTS,
            *REQUEST_SHAPE_FAULTS,
            *NOTE_AND_RATE_FAULTS,
        ],
    )
    def test_a_fault_is_named_with_its_place(
        self, profile_files: Files, profile_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = profile_files()[0]
        edit(data)

        assert fragment in refused(data, profile_pack)

    def test_a_faulty_row_list_is_one_problem_not_one_for_each_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        data["facts"] = "none"

        assert "(1 problem(s))" in refused(data, profile_pack)

    def test_every_faulty_part_is_reported_not_only_the_first(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        fact(data, "speech_audio")["value"] = "yes"
        fact(data, "beat_price_s").pop("evidence")
        data["notes"]["reference_limits"].pop("what")
        data["rates"]["lipsync_words"] = "nope"

        message = refused(data, profile_pack)

        assert "(4 problem(s))" in message
        assert "facts.speech_audio.value" in message
        assert "facts.beat_price_s is missing ['evidence']" in message
        assert "notes.reference_limits is missing ['what']" in message
        assert "rates.lipsync_words: there is no rate 'nope'" in message

    def test_a_note_with_the_id_of_a_value_row_is_refused_once_whatever_else_is_wrong(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        data["notes"]["clip_window"] = {"what": "A note without its evidence."}

        message = refused(data, profile_pack)

        assert "(1 problem(s))" in message
        assert "notes.clip_window has the id of a value row" in message

    def test_a_refusal_of_the_whole_profile_comes_after_the_faults_of_its_parts(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[0]
        fact(data, "arc_link_max_s")["value"] = 13

        assert "(1 problem(s))" in refused(data, profile_pack)


class TestVoiceFileFaults:
    @pytest.mark.parametrize(("edit", "fragment"), VOICE_FAULTS)
    def test_a_fault_is_named_with_its_place(
        self, profile_files: Files, profile_pack: RatePack, edit: Edit, fragment: str
    ) -> None:
        data = profile_files()[1]
        edit(data)

        assert fragment in refused(data, profile_pack)

    def test_a_faulty_name_is_reported_alone_not_with_the_refusal_of_a_profile_built_from_it(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[1]
        data["name"] = 3

        assert "(1 problem(s))" in refused(data, profile_pack)

    def test_a_note_may_not_take_the_id_of_a_voice_row(
        self, profile_files: Files, profile_pack: RatePack
    ) -> None:
        data = profile_files()[1]
        data["notes"] = {
            "ssml_breaks": {"what": "A note.", "evidence": fact(data, "ssml_breaks")["evidence"]}
        }

        assert "notes.ssml_breaks has the id of a value row" in refused(data, profile_pack)
