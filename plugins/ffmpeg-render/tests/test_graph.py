from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot, stem
from ffkit.cli import _need_filters
from ffkit.errors import PlanError
from ffkit.grade import Cdl, Grade
from ffkit.graph import compile_plan
from ffkit.plan import Planner, RenderPlan

GOLDEN = Path(__file__).parent / "golden" / "small_film.graph.txt"
UPDATE = "FFKIT_UPDATE_GOLDEN"
FONT = Path("/fonts/title.ttf")


def small_film(write_manifest: Write) -> RenderPlan:
    """A take, a hold, a black gap, a title, an own insert, a graded clip, music under a voice."""
    doc = document(
        [
            shot("a", 1, in_s=1, out_s=2, planned_s=1),
            shot("h", 2, status="missing", file=None, fallback="hold", planned_s=0.5),
            shot("k", 3, status="missing", file=None, planned_s=0.5),
            shot("t", 4, origin="title", status="planned", file=None, planned_s=1),
            shot("b", 5, planned_s=2, audio_content="none"),
            shot("i", 6, insert_over="b", at_s=0.5, planned_s=1, insert_sound="own"),
        ],
        [
            stem("m", duck_priority=1, gain_db=-6),
            stem("v", kind="voice", shot_id="b", duration_s=1, duck_priority=3),
        ],
        fit="fit",
    )
    doc["cues"] = [
        {
            "cue_id": "c",
            "kind": "title",
            "text": "Hello: it's",
            "shot_id": "t",
            "start_s": 0,
            "end_s": 1,
        }
    ]
    known = FakeProber(
        facts("/media/a.mp4", color_space="smpte170m"),
        facts("/media/b.mp4", color_range="pc"),
        facts("/media/i.mp4"),
        facts("/media/m.wav", seconds=10, video_codec=None, width=None, height=None, fps=None),
        facts("/media/v.wav", seconds=2, video_codec=None, width=None, height=None, fps=None),
    )
    grades = {"b": Grade(cubes=(Path("/g/look.cube"),))}
    return Planner(known, grades, FONT).plan(write_manifest(doc))


class TestCompile:
    def test_the_graph_of_a_small_film_is_unchanged(self, write_manifest: Write) -> None:
        text = compile_plan(small_film(write_manifest)).script
        if os.environ.get(UPDATE):
            GOLDEN.write_text(text, encoding="utf-8")
        assert text == GOLDEN.read_text(encoding="utf-8")

    def test_every_picture_is_cut_to_its_exact_frames_in_one_format(
        self, write_manifest: Write
    ) -> None:
        plan = small_film(write_manifest)
        graph = compile_plan(plan)
        for piece in plan.pieces:
            assert f"trim=end_frame={piece.frames}" in graph.script
        assert graph.script.count("format=yuv420p[v") == len(plan.pieces)
        assert f"concat=n={len(plan.pieces)}:v=1:a=1" in graph.script

    def test_a_source_is_read_in_its_own_matrix_and_range(self, write_manifest: Write) -> None:
        script = compile_plan(small_film(write_manifest)).script
        assert "in_color_matrix=bt601:in_range=tv" in script
        assert "in_color_matrix=bt709:in_range=pc" in script

    def test_the_film_is_tagged_bt709_before_it_is_split_for_the_two_files(
        self, write_manifest: Write
    ) -> None:
        script = compile_plan(small_film(write_manifest)).script
        assert "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv" in script
        assert script.rstrip().endswith("split=2[vmaster][vreview]")

    def test_a_cube_grade_runs_in_16_bit_rgb_with_explicit_matrices(
        self, write_manifest: Write
    ) -> None:
        script = compile_plan(small_film(write_manifest)).script
        assert (
            "format=gbrp16le,lut3d=file=/g/look.cube:interp=tetrahedral,scale=out_color_matrix=bt709"
            in script
        )
        assert script.count("lut3d") == 1

    def test_a_cdl_grade_becomes_a_curve_and_a_saturation_mix(self, write_manifest: Write) -> None:
        plan = small_film(write_manifest)
        cdl = Grade(cdl=Cdl(slope=(1.25,) * 3, offset=(-0.05,) * 3, saturation=0.0))
        piece = replace(plan.pieces[0], grade=cdl)
        edited = replace(plan, pieces=(piece, *plan.pieces[1:]))
        script = compile_plan(edited).script
        assert "lutrgb=r='maxval*pow(clip(val/maxval*1.25+-0.05\\,0\\,1)\\,1)'" in script
        assert "colorchannelmixer=rr=0.212600" in script

    def test_an_own_insert_silences_the_main_line_under_it(self, write_manifest: Write) -> None:
        plan = small_film(write_manifest)
        bare = compile_plan(replace(plan, cut_fade_s=0)).script
        assert "volume=volume=0:enable='between(t\\,3.500000\\,4.500000)'" in bare
        ramped = compile_plan(plan).script
        assert "clip((t-3.485000)/0.015000,0,1)-clip((t-4.500000)/0.015000,0,1)" in ramped
        assert "enable='between(t\\,3.500000\\,4.500000)'" not in ramped.split("[cut]")[0][-300:]

    def test_the_music_dips_with_an_expression_that_names_the_voice_window(
        self, write_manifest: Write
    ) -> None:
        script = compile_plan(small_film(write_manifest)).script
        assert "asetnsamples=n=256:p=0,volume=volume='1-" in script
        assert ":eval=frame" in script

    def test_a_title_text_is_escaped_for_the_filter_parser(self, write_manifest: Write) -> None:
        script = compile_plan(small_film(write_manifest)).script
        assert "text=Hello\\\\: it\\\\\\'s" in script

    def test_a_hold_reads_one_frame_and_repeats_it(self, write_manifest: Write) -> None:
        graph = compile_plan(small_film(write_manifest))
        assert "trim=end_frame=1" in graph.script
        assert any(spec.options[:2] == ("-ss", "1.958333") for spec in graph.inputs)

    def test_fit_pads_and_fill_crops(self, write_manifest: Write) -> None:
        assert (
            "pad=64:36:(ow-iw)/2:(oh-ih)/2:black" in compile_plan(small_film(write_manifest)).script
        )
        doc = document([shot("a", 1)])
        plan = Planner(FakeProber(facts("/media/a.mp4"))).plan(write_manifest(doc))
        assert "increase" in compile_plan(plan).script
        assert "crop=64:36" in compile_plan(plan).script

    @pytest.mark.parametrize("fps", [24, 23.976])
    def test_the_time_base_is_the_frame_period(self, write_manifest: Write, fps: float) -> None:
        doc = document([shot("a", 1)], timeline_fps=fps)
        plan = Planner(FakeProber(facts("/media/a.mp4"))).plan(write_manifest(doc))
        expected = "settb=1/24" if fps == 24 else "settb=1001/24000"
        assert expected in compile_plan(plan).script


class TestHdrSource:
    def film(
        self,
        write_manifest: Write,
        transfer: str,
        primaries: str | None = None,
        matrix: str | None = None,
    ) -> RenderPlan:
        doc = document([shot("a", 1, in_s=0, out_s=1, planned_s=1)])
        source = facts(
            "/media/a.mp4",
            color_transfer=transfer,
            color_primaries=primaries,
            color_space=matrix,
        )
        known = FakeProber(source)
        return Planner(known, {}, FONT).plan(write_manifest(doc))

    def test_an_hlg_source_is_tone_mapped_with_its_own_tags_stated(
        self, write_manifest: Write
    ) -> None:
        plan = self.film(write_manifest, "arib-std-b67", "bt2020", "bt2020nc")
        script = compile_plan(plan).script
        assert "zscale=tin=arib-std-b67:pin=2020:min=2020_ncl:rin=limited:t=linear" in script
        assert "tonemap=tonemap=hable" in script
        assert "in_color_matrix" not in script
        assert [path.name for path in plan.hdr_sources] == ["a.mp4"]

    def test_an_sdr_source_gets_no_tone_map(self, write_manifest: Write) -> None:
        plan = self.film(write_manifest, "bt709")
        assert "tonemap" not in compile_plan(plan).script
        assert plan.hdr_sources == []

    def test_a_render_without_zscale_is_refused_with_the_reason(
        self, write_manifest: Write, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = self.film(write_manifest, "smpte2084")
        listing = " T.. scale  V->V  Scale\n T.. tonemap  V->V  Tone map\n"
        monkeypatch.setattr(
            "subprocess.run",
            lambda *args, **kwargs: type("Done", (), {"stdout": listing.encode(), "stderr": b""})(),
        )
        with pytest.raises(PlanError, match=r"a\.mp4 is HLG or PQ video.*zscale"):
            _need_filters(plan)


class TestStemProcessing:
    def graph(self, write_manifest: Write, seconds: float = 3, **fields: object) -> str:
        manifest = write_manifest(document([shot("a", 1, planned_s=4)], [stem("m", **fields)]))
        known = FakeProber(
            facts("/media/a.mp4"), facts("/media/m.wav", seconds=seconds, video_codec=None)
        )
        return compile_plan(Planner(known).plan(manifest)).script

    def audio_chain(self, script: str) -> str:
        (chain,) = [line for line in script.split(";") if line.endswith("[p0]")]
        return chain

    def test_a_stem_without_the_fields_has_no_extra_filter(self, write_manifest: Write) -> None:
        chain = self.audio_chain(self.graph(write_manifest))
        assert not [word for word in ("afade", "aloop", "highpass") if word in chain]

    def test_the_phone_filter_comes_before_the_cut_and_the_gain(
        self, write_manifest: Write
    ) -> None:
        chain = self.audio_chain(self.graph(write_manifest, filter="phone", gain_db=-3))
        order = [
            chain.index(each) for each in ("highpass=f=300", "lowpass=f=3400", "atrim", "volume")
        ]
        assert order == sorted(order)
        assert chain.count("highpass=f=300") == 2

    def test_a_trim_is_a_seek_into_the_file(self, write_manifest: Write) -> None:
        manifest = write_manifest(document([shot("a", 1)], [stem("m", trim_from_s=1.25)]))
        known = FakeProber(
            facts("/media/a.mp4"), facts("/media/m.wav", seconds=3, video_codec=None)
        )
        graph = compile_plan(Planner(known).plan(manifest))
        (options,) = [i.options for i in graph.inputs if i.path == "/media/m.wav"]
        assert options[:2] == ("-ss", "1.250000")

    def test_fades_run_at_both_ends_of_the_run(self, write_manifest: Write) -> None:
        chain = self.audio_chain(self.graph(write_manifest, fade_in_s=0.5, fade_out_s=1))
        # 3 s at 48 kHz, so the fade out of 1 s starts 2 s in
        assert "afade=t=in:ss=0:ns=24000" in chain
        assert "afade=t=out:ss=96000:ns=48000" in chain

    def test_a_fade_longer_than_the_run_is_held_to_the_run(self, write_manifest: Write) -> None:
        chain = self.audio_chain(self.graph(write_manifest, fade_in_s=10))
        assert "afade=t=in:ss=0:ns=144000" in chain

    def test_a_loop_repeats_the_trimmed_file_to_fill_the_film(self, write_manifest: Write) -> None:
        chain = self.audio_chain(
            self.graph(write_manifest, seconds=1.5, loop=True, trim_from_s=0.5)
        )
        # 1 s of file repeated over a 4 s film at 48 kHz
        assert "aloop=loop=-1:size=48000:start=0" in chain
        assert "atrim=start_sample=0:end_sample=192000" in chain

    def test_a_looped_part_is_read_without_a_time_limit(self, write_manifest: Write) -> None:
        manifest = write_manifest(document([shot("a", 1, planned_s=4)], [stem("m", loop=True)]))
        known = FakeProber(
            facts("/media/a.mp4"), facts("/media/m.wav", seconds=1, video_codec=None)
        )
        graph = compile_plan(Planner(known).plan(manifest))
        (options,) = [i.options for i in graph.inputs if i.path == "/media/m.wav"]
        assert "-t" not in options
