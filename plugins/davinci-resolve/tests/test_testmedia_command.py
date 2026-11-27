"""What the recipe hands to ffmpeg: the sources, the filter graph, the audio filter and the argv."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.testmedia_kinds import KINDS, ClipKind, Scale, kind_named, plan_clip
from dvrkit.testmedia_recipe import (
    DEFAULT_FONTS,
    CardText,
    FontPaths,
    TextLine,
    audio_filter,
    audio_source,
    background_source,
    bar_source,
    build_command,
    drawtext_filter,
    escape_option,
    ffmpeg_timeout,
    layout_card,
    plan_layout,
    video_graph,
)
from testmedia_docs import plan_of, values_after

PLAIN = kind_named("plain-24n1")
SMALL_PLAIN = plan_clip(PLAIN, Scale.SMALL)
FULL_PLAIN = plan_clip(PLAIN, Scale.FULL)
SMALL_LAYOUT = plan_layout(SMALL_PLAIN)
OUT = Path("/work/out.mp4")


def _pad(hertz: tuple[str, str, str]) -> str:
    levels = ("0.50", "0.35", "0.20")
    tremolos = (("0.21", "0"), ("0.33", "1"), ("0.13", "2"))
    return "+".join(
        f"{level}*sin(2*PI*{freq}*t)*(0.7+0.3*sin(2*PI*{rate}*t+{phase}))"
        for level, freq, (rate, phase) in zip(levels, hertz, tremolos, strict=True)
    )


# C3, G3 and D4 under slow tremolo; the right channel is each frequency plus a small detune.
LEFT_PAD = _pad(("130.810", "196.000", "293.660"))
RIGHT_PAD = _pad(("131.160", "196.525", "294.448"))


def drawtexts(graph: str) -> list[str]:
    """The option list of every drawtext in the graph, in the order they are applied."""
    return graph.split("drawtext=")[1:]


class TestSources:
    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            background_source(plan)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            bar_source(plan, SMALL_LAYOUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("layout", [None, "layout", SMALL_LAYOUT.bar])
    def test_something_that_is_no_layout_is_refused(self, layout: object) -> None:
        with pytest.raises(ValueError, match="layout must be a CardLayout"):
            bar_source(SMALL_PLAIN, layout)  # type: ignore[arg-type]

    def test_the_background_is_a_seeded_slow_gradient_of_the_exact_length(self) -> None:
        assert background_source(SMALL_PLAIN) == (
            "gradients=s=144x256:r=24:c0=0x1b3b46:c1=0x4f8296:x0=0:y0=0:x1=144:y1=256"
            ":speed=0.008:seed=7:nb_colors=2:d=1.020833"
        )

    def test_the_background_of_a_camera_clip_runs_at_30_fps(self) -> None:
        source = background_source(plan_of("footage-like", Scale.SMALL))

        assert source.startswith("gradients=s=144x256:r=30:c0=0x4a4338:c1=0x8c7a5e:")
        assert source.endswith(":d=0.983333")

    def test_the_source_stops_half_a_frame_before_the_end_of_the_last_one(self) -> None:
        # 97 frames at 24 fps end at 4.041667 s; ffmpeg must not be able to round to 98 or 96.
        assert background_source(FULL_PLAIN).endswith(":d=4.020833")

    def test_the_progress_strip_is_full_on_the_last_frame_and_empty_on_the_first(self) -> None:
        strip = bar_source(SMALL_PLAIN, plan_layout(SMALL_PLAIN))

        assert strip == (
            "nullsrc=s=115x2:r=24:d=1.020833,format=gray,geq=lum='if(lt(X,W*N/24),235,70)'"
        )

    @pytest.mark.parametrize("name", ["plain-24n1", "footage-like"])
    def test_the_progress_strip_runs_at_the_frame_rate_of_its_kind(self, name: str) -> None:
        plan = plan_of(name, Scale.SMALL)

        strip = bar_source(plan, plan_layout(plan))

        assert f":r={plan.kind.fps}:d=" in strip

    def test_the_progress_strip_follows_the_frame_count(self) -> None:
        plan = plan_of("plain-24n1", Scale.FULL)

        assert "W*N/96" in bar_source(plan, plan_layout(plan))
        assert "W*N/119" in bar_source(
            plan_of("footage-like"), plan_layout(plan_of("footage-like"))
        )


class TestVideoGraph:
    def test_a_plain_card_is_vignette_text_overlay_and_a_8_bit_format(self) -> None:
        graph = video_graph(SMALL_PLAIN, SMALL_LAYOUT)
        bar = SMALL_LAYOUT.bar

        assert graph.startswith("[0:v]vignette=angle=PI/6:eval=init,drawtext=fontfile=")
        assert graph.endswith(f"[card];[card][1:v]overlay=x={bar.x}:y={bar.y},format=yuv420p[v]")
        assert graph.count(";") == 1
        assert "crop" not in graph

    def test_there_is_one_drawtext_for_each_line_of_the_layout(self) -> None:
        assert len(drawtexts(video_graph(SMALL_PLAIN, SMALL_LAYOUT))) == len(SMALL_LAYOUT.lines)

    def test_every_text_is_drawn_literally_centred_and_with_a_shadow(self) -> None:
        parts = drawtexts(video_graph(SMALL_PLAIN, SMALL_LAYOUT))

        assert all(
            ":expansion=none:" in part
            and ":x=(w-text_w)/2:" in part
            and ":shadowx=1:shadowy=1:shadowcolor=black@0.35" in part
            for part in parts
        )

    def test_each_line_carries_its_size_colour_and_position_in_order(self) -> None:
        parts = drawtexts(video_graph(SMALL_PLAIN, SMALL_LAYOUT))
        expected = [
            f":fontsize={line.size}:fontcolor={line.colour}@{line.alpha:g}:x=(w-text_w)/2:y={line.y}:"
            for line in SMALL_LAYOUT.lines
        ]

        assert all(option in part for option, part in zip(expected, parts, strict=True))

    def test_bold_lines_use_the_bold_font_and_the_others_the_regular_one(self) -> None:
        parts = drawtexts(video_graph(SMALL_PLAIN, SMALL_LAYOUT))

        assert [part.split(":")[0] for part in parts] == [
            f"fontfile={DEFAULT_FONTS.bold if line.bold else DEFAULT_FONTS.regular}"
            for line in SMALL_LAYOUT.lines
        ]
        assert any(line.bold for line in SMALL_LAYOUT.lines)
        assert not all(line.bold for line in SMALL_LAYOUT.lines)

    def test_a_hevc_card_is_converted_with_the_bt709_matrix_into_ten_bits(self) -> None:
        plan = plan_of("hevc-10bit", Scale.SMALL)

        graph = video_graph(plan, plan_layout(plan))

        assert graph.endswith(
            "overlay=x=14:y=232,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p10le[v]"
        )
        assert "format=yuv420p[" not in graph

    def test_a_camera_card_is_zoomed_and_swayed_after_the_overlay(self) -> None:
        plan = plan_of("footage-like", Scale.SMALL)

        graph = video_graph(plan, plan_layout(plan))

        assert graph.count(";") == 2
        assert (
            ",format=yuv420p[still];[still]scale=iw*1.06:ih*1.06,crop=144:256:x=(iw-ow)/2+" in graph
        )
        assert graph.endswith("[v]")

    def test_the_camera_sways_by_two_unrelated_sines_on_each_axis(self) -> None:
        plan = plan_of("footage-like", Scale.SMALL)

        graph = video_graph(plan, plan_layout(plan))

        assert graph.endswith(
            "crop=144:256:x=(iw-ow)/2+0.010*ow*sin(2*PI*0.55*t)+0.005*ow*sin(2*PI*1.7*t+1.3)"
            ":y=(ih-oh)/2+0.008*oh*sin(2*PI*0.43*t+0.7)+0.004*oh*sin(2*PI*1.3*t+2.1),setsar=1[v]"
        )

    def test_only_the_camera_zoom_needs_its_pixels_made_square_again(self) -> None:
        camera = plan_of("footage-like", Scale.SMALL)

        assert video_graph(camera, plan_layout(camera)).endswith(",setsar=1[v]")
        assert "setsar" not in video_graph(SMALL_PLAIN, SMALL_LAYOUT)

    def test_the_text_reaches_the_graph_escaped(self) -> None:
        layout = layout_card((144, 256), CardText("it's: a,b;[c]", "100% %{n} \\ x=y"))
        parts = drawtexts(video_graph(SMALL_PLAIN, layout))

        assert all(
            f":text={escape_option(line.text)}:" in part
            for line, part in zip(layout.lines, parts, strict=True)
        )
        assert ":text=it\\\\\\'s\\\\: a\\,b\\;\\[c\\]:" in parts[0]

    def test_a_font_path_with_special_characters_is_escaped_as_well(self) -> None:
        odd = FontPaths(Path("/tmp/odd 'dir:x/b,old.ttf"), Path("/tmp/odd 'dir:x/r;eg.ttf"))

        parts = drawtexts(video_graph(SMALL_PLAIN, SMALL_LAYOUT, odd))

        assert parts[0].startswith(f"fontfile={escape_option(str(odd.bold))}:")
        assert parts[-1].startswith(f"fontfile={escape_option(str(odd.regular))}:")
        assert "odd 'dir" not in "".join(parts)

    def test_a_card_without_text_is_the_vignette_and_the_bar_only(self) -> None:
        graph = video_graph(SMALL_PLAIN, replace(SMALL_LAYOUT, lines=()))

        assert graph == (
            "[0:v]vignette=angle=PI/6:eval=init[card];"
            f"[card][1:v]overlay=x={SMALL_LAYOUT.bar.x}:y={SMALL_LAYOUT.bar.y},format=yuv420p[v]"
        )

    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            video_graph(plan, SMALL_LAYOUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("layout", [None, "layout", SMALL_LAYOUT.lines])
    def test_something_that_is_no_layout_is_refused(self, layout: object) -> None:
        with pytest.raises(ValueError, match="layout must be a CardLayout"):
            video_graph(SMALL_PLAIN, layout)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "fonts", [None, "DejaVuSans.ttf", (DEFAULT_FONTS.bold, DEFAULT_FONTS.regular)]
    )
    def test_something_that_is_no_font_pair_is_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            video_graph(SMALL_PLAIN, SMALL_LAYOUT, fonts)  # type: ignore[arg-type]


class TestDrawtextFilter:
    LINE = TextLine("Hello", bold=True, size=20, y=100, colour="0xF6F2E9", alpha=1.0)

    def test_a_line_becomes_one_filter_with_every_option_in_order(self) -> None:
        assert drawtext_filter(self.LINE) == (
            f"drawtext=fontfile={escape_option(str(DEFAULT_FONTS.bold))}:text=Hello"
            ":expansion=none:fontsize=20:fontcolor=0xF6F2E9@1:x=(w-text_w)/2:y=100"
            ":shadowx=1:shadowy=1:shadowcolor=black@0.35"
        )

    def test_a_regular_line_uses_the_regular_font(self) -> None:
        line = replace(self.LINE, bold=False)

        assert f"fontfile={escape_option(str(DEFAULT_FONTS.regular))}:" in drawtext_filter(line)

    def test_the_fonts_may_be_other_ones(self) -> None:
        odd = FontPaths(Path("/tmp/b.ttf"), Path("/tmp/r.ttf"))

        assert drawtext_filter(self.LINE, odd).startswith("drawtext=fontfile=/tmp/b.ttf:")

    def test_a_translucent_line_says_how_much(self) -> None:
        assert ":fontcolor=0xF6F2E9@0.75:" in drawtext_filter(replace(self.LINE, alpha=0.75))

    def test_the_text_is_escaped_for_both_layers(self) -> None:
        line = replace(self.LINE, text="it's: 100%")

        assert f":text={escape_option(line.text)}:" in drawtext_filter(line)

    @pytest.mark.parametrize("line", [None, "Hello", ("Hello", True)])
    def test_something_that_is_no_line_is_refused(self, line: object) -> None:
        with pytest.raises(ValueError, match="line must be a TextLine"):
            drawtext_filter(line)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fonts", [None, "DejaVuSans.ttf", (DEFAULT_FONTS.bold,)])
    def test_something_that_is_no_font_pair_is_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            drawtext_filter(self.LINE, fonts)  # type: ignore[arg-type]


class TestAudioSource:
    def test_a_stereo_pad_is_two_channels_of_three_sines_a_fifth_apart(self) -> None:
        assert audio_source(FULL_PLAIN) == (
            "aevalsrc=exprs='" + LEFT_PAD + "|" + RIGHT_PAD + "':s=48000:d=4.041667:c=stereo"
        )

    def test_a_mono_pad_is_the_left_channel_alone(self) -> None:
        assert audio_source(plan_of("aac-32k-mono")) == (
            "aevalsrc=exprs='" + LEFT_PAD + "':s=32000:d=4.041667:c=mono"
        )

    def test_the_length_follows_the_offset_of_the_kind(self) -> None:
        assert audio_source(plan_of("audio-long")).endswith(":d=4.240667:c=stereo")
        assert audio_source(plan_of("audio-short")).endswith(":d=3.954667:c=stereo")

    def test_the_sample_rate_follows_the_kind(self) -> None:
        assert ":s=44100:" in audio_source(plan_of("aac-44k-stereo"))

    def test_a_silent_kind_has_nothing_to_play(self) -> None:
        with pytest.raises(ValueError, match="the kind silent has no audio"):
            audio_source(plan_of("silent"))

    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            audio_source(plan)  # type: ignore[arg-type]


class TestAudioFilter:
    def test_a_stereo_pad_is_low_passed_faded_and_set_to_the_calibrated_level(self) -> None:
        assert audio_filter(FULL_PLAIN) == (
            "lowpass=f=1200,afade=t=in:st=0:d=0.4,afade=t=out:st=3.641667:d=0.4,volume=-18.3dB"
        )

    def test_a_mono_pad_is_three_decibels_louder_to_land_on_the_same_loudness(self) -> None:
        assert audio_filter(plan_of("aac-32k-mono")).endswith(",volume=-15.3dB")

    def test_the_fade_out_starts_four_tenths_of_a_second_before_the_audio_ends(self) -> None:
        assert "afade=t=out:st=3.840667:d=0.4" in audio_filter(plan_of("audio-long"))
        assert "afade=t=out:st=3.554667:d=0.4" in audio_filter(plan_of("audio-short"))

    def test_the_shortest_clip_still_fades_out_after_it_has_faded_in(self) -> None:
        plan = plan_of("audio-short", Scale.SMALL, 0.5)

        assert "afade=t=out:st=0.054667:d=0.4" in audio_filter(plan)

    def test_a_silent_kind_has_nothing_to_filter(self) -> None:
        with pytest.raises(ValueError, match="the kind silent has no audio"):
            audio_filter(plan_of("silent"))

    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            audio_filter(plan)  # type: ignore[arg-type]


class TestBuildCommand:
    def test_it_starts_with_flags_that_keep_ffmpeg_quiet_and_off_the_terminal(self) -> None:
        command = build_command(FULL_PLAIN, OUT)

        assert command[:6] == ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n"]

    def test_an_existing_output_is_never_overwritten_and_no_frame_flag_is_used(self) -> None:
        command = build_command(FULL_PLAIN, OUT)

        assert "-y" not in command
        assert "-vsync" not in command
        assert "-frames:v" not in command

    def test_the_output_is_written_as_an_mp4_whatever_its_name(self) -> None:
        command = build_command(FULL_PLAIN, Path("/work/out.mp4.part"))

        assert command[-3:] == ["-f", "mp4", "/work/out.mp4.part"]

    def test_a_path_with_spaces_and_unicode_is_one_argument(self) -> None:
        command = build_command(FULL_PLAIN, Path("/work/séquence one/clip 1.mp4"))

        assert command[-1] == "/work/séquence one/clip 1.mp4"

    def test_a_relative_output_that_looks_like_an_option_is_made_absolute(self) -> None:
        command = build_command(FULL_PLAIN, Path("-odd.mp4.part"))

        assert command[-1] == str(Path("-odd.mp4.part").absolute())
        assert Path(command[-1]).is_absolute()

    def test_a_clip_with_sound_has_three_inputs_and_maps_the_third_one(self) -> None:
        command = build_command(FULL_PLAIN, OUT)
        inputs = values_after(command, "-i")

        assert len(inputs) == 3
        assert inputs[0] == background_source(FULL_PLAIN)
        assert inputs[1] == bar_source(FULL_PLAIN, plan_layout(FULL_PLAIN))
        assert inputs[2] == audio_source(FULL_PLAIN)
        assert values_after(command, "-f")[:3] == ["lavfi", "lavfi", "lavfi"]
        assert values_after(command, "-map") == ["[v]", "2:a"]
        assert values_after(command, "-af") == [audio_filter(FULL_PLAIN)]
        assert "-an" not in command

    def test_a_silent_clip_has_two_inputs_and_no_audio_at_all(self) -> None:
        command = build_command(plan_of("silent"), OUT)

        assert len(values_after(command, "-i")) == 2
        assert values_after(command, "-map") == ["[v]"]
        assert "-an" in command
        assert "-af" not in command
        assert "-c:a" not in command

    @pytest.mark.parametrize(
        ("name", "rate", "channels"),
        [
            ("plain-24n1", "48000", "2"),
            ("aac-32k-mono", "32000", "1"),
            ("aac-44k-stereo", "44100", "2"),
        ],
    )
    def test_the_audio_is_encoded_as_aac_at_the_rate_and_channels_of_the_kind(
        self, name: str, rate: str, channels: str
    ) -> None:
        command = build_command(plan_of(name), OUT)

        assert values_after(command, "-c:a") == ["aac"]
        assert values_after(command, "-b:a") == ["128k"]
        assert values_after(command, "-ar") == [rate]
        assert values_after(command, "-ac") == [channels]

    def test_the_picture_is_x264_at_a_fast_preset_in_8_bits(self) -> None:
        command = build_command(FULL_PLAIN, OUT)

        assert values_after(command, "-c:v") == ["libx264"]
        assert values_after(command, "-preset") == ["veryfast"]
        assert values_after(command, "-crf") == ["23"]
        assert values_after(command, "-pix_fmt") == ["yuv420p"]
        assert "-bf" not in command
        assert "-bsf:v" not in command
        assert "-fps_mode" not in command

    def test_the_hevc_kind_is_x265_main10_tagged_hvc1_with_bt709_tv_colour(self) -> None:
        command = build_command(plan_of("hevc-10bit"), OUT)

        assert values_after(command, "-c:v") == ["libx265"]
        assert values_after(command, "-preset") == ["veryfast"]
        assert values_after(command, "-crf") == ["26"]
        assert values_after(command, "-profile:v") == ["main10"]
        assert values_after(command, "-pix_fmt") == ["yuv420p10le"]
        assert values_after(command, "-tag:v") == ["hvc1"]
        assert values_after(command, "-x265-params") == ["log-level=error"]
        assert values_after(command, "-color_primaries") == ["bt709"]
        assert values_after(command, "-color_trc") == ["bt709"]
        assert values_after(command, "-colorspace") == ["bt709"]
        assert values_after(command, "-color_range") == ["tv"]
        assert "libx264" not in command

    @pytest.mark.parametrize("name", [kind.name for kind in KINDS if kind.name != "hevc-10bit"])
    def test_only_the_hevc_kind_is_tagged_with_colour(self, name: str) -> None:
        command = build_command(plan_of(name), OUT)

        assert "-colorspace" not in command
        assert "-color_range" not in command

    @pytest.mark.parametrize(
        ("seconds", "scale", "last", "extra"),
        [
            (None, Scale.FULL, 96, 124),
            (None, Scale.SMALL, 24, 32),
            (0.5, Scale.SMALL, 12, 17),
            (24, Scale.FULL, 576, 740),
            (120, Scale.FULL, 2880, 3697),
        ],
    )
    def test_the_drift_kind_stretches_only_the_last_packet_on_a_fine_time_base(
        self, seconds: float | None, scale: Scale, last: int, extra: int
    ) -> None:
        command = build_command(plan_of("drift", scale, seconds), OUT)

        assert values_after(command, "-bf") == ["0"]
        assert values_after(command, "-fps_mode") == ["passthrough"]
        assert values_after(command, "-enc_time_base") == ["1/12288"]
        assert values_after(command, "-bsf:v") == [
            f"setts=duration='if(eq(N,{last}),DURATION+{extra},DURATION)'"
        ]

    @pytest.mark.parametrize("name", [kind.name for kind in KINDS if kind.name != "drift"])
    def test_no_other_kind_touches_the_timing(self, name: str) -> None:
        command = build_command(plan_of(name), OUT)

        assert "-bsf:v" not in command
        assert "-fps_mode" not in command
        assert "-enc_time_base" not in command

    def test_the_container_keeps_the_index_in_front_so_a_cut_file_still_opens(self) -> None:
        assert values_after(build_command(FULL_PLAIN, OUT), "-movflags") == ["+faststart"]

    def test_the_aigc_kind_writes_its_tag_and_asks_the_muxer_to_keep_it(self) -> None:
        command = build_command(plan_of("aigc-tag"), OUT)

        assert values_after(command, "-movflags") == ["+faststart+use_metadata_tags"]
        assert values_after(command, "-metadata") == [
            'AIGC={"Label":"1","ContentProducer":"dvr-testmedia","ProduceID":"dvr-testmedia-aigc"}'
        ]

    @pytest.mark.parametrize("name", [kind.name for kind in KINDS if kind.name != "aigc-tag"])
    def test_no_other_kind_writes_a_tag(self, name: str) -> None:
        command = build_command(plan_of(name), OUT)

        assert "-metadata" not in command
        assert "+use_metadata_tags" not in " ".join(command)

    def test_the_filter_graph_is_the_one_of_the_plan(self) -> None:
        command = build_command(FULL_PLAIN, OUT)

        assert values_after(command, "-filter_complex") == [
            video_graph(FULL_PLAIN, plan_layout(FULL_PLAIN))
        ]

    def test_other_fonts_reach_the_graph(self) -> None:
        odd = FontPaths(Path("/tmp/b.ttf"), Path("/tmp/r.ttf"))

        command = build_command(FULL_PLAIN, OUT, odd)

        assert "/tmp/b.ttf" in values_after(command, "-filter_complex")[0]
        assert "DejaVu" not in values_after(command, "-filter_complex")[0]

    @pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.name)
    def test_the_same_call_gives_the_same_command(self, kind: ClipKind) -> None:
        plan = plan_clip(kind, Scale.SMALL)

        assert build_command(plan, OUT) == build_command(plan, OUT)

    @pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.name)
    def test_every_word_is_text_so_that_no_shell_is_needed(self, kind: ClipKind) -> None:
        command = build_command(plan_clip(kind, Scale.SMALL), OUT)

        assert all(isinstance(word, str) and word for word in command)

    @pytest.mark.parametrize("output", ["/work/out.mp4", None, 3])
    def test_an_output_that_is_no_path_is_refused(self, output: object) -> None:
        with pytest.raises(ValueError, match="output must be a Path"):
            build_command(FULL_PLAIN, output)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fonts", [None, "DejaVuSans.ttf"])
    def test_fonts_that_are_no_font_pair_are_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            build_command(FULL_PLAIN, OUT, fonts)  # type: ignore[arg-type]

    @pytest.mark.parametrize("plan", [None, "plain-24n1", PLAIN])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            build_command(plan, OUT)  # type: ignore[arg-type]


class TestFfmpegTimeout:
    @pytest.mark.parametrize(
        ("seconds", "limit"), [(4, 76.0), (1, 64.0), (0.5, 62.0), (120, 540.0)]
    )
    def test_the_limit_is_a_minute_and_four_seconds_for_each_second_of_clip(
        self, seconds: float, limit: float
    ) -> None:
        assert ffmpeg_timeout(plan_clip(PLAIN, seconds=seconds)) == limit

    @pytest.mark.parametrize("plan", [None, 4, "plan"])
    def test_something_that_is_no_plan_is_refused(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            ffmpeg_timeout(plan)  # type: ignore[arg-type]
