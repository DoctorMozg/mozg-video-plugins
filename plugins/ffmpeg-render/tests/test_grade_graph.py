"""The compiled grade chain: matches then look in 16-bit RGB, texture after, grain last."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot
from ffkit.errors import ManifestError
from ffkit.grade import Grade, load_grades
from ffkit.graph import compile_plan
from ffkit.plan import Planner
from ffkit.texture import PRESETS, Texture, parse_texture

GOLDEN = Path(__file__).parent / "golden" / "textured_film.graph.txt"
UPDATE = "FFKIT_UPDATE_GOLDEN"


def textured(write_manifest: Write, texture: Texture | None = None) -> str:
    doc = document([shot("a", 1), shot("b", 2)], fit="fit")
    known = FakeProber(facts("/media/a.mp4"), facts("/media/b.mp4"))
    grade = Grade(
        cubes=(Path("/g/match.cube"), Path("/g/look.cube")),
        texture=Texture(halation=0.25, bloom=0.3, vignette=0.25, grain=5.0, letterbox=2.39),
    )
    plan = Planner(known, {"b": grade}, texture=texture).plan(write_manifest(doc))
    return compile_plan(plan).script


class TestChain:
    def test_the_textured_graph_is_unchanged(self, write_manifest: Write) -> None:
        text = textured(write_manifest, Texture(grain=3.0))
        if os.environ.get(UPDATE):
            GOLDEN.write_text(text, encoding="utf-8")
        assert text == GOLDEN.read_text(encoding="utf-8")

    def test_the_match_is_laid_before_the_look(self, write_manifest: Write) -> None:
        script = textured(write_manifest)
        assert script.index("/g/match.cube") < script.index("/g/look.cube")

    def test_the_glows_are_blended_in_rgb_before_the_picture_returns_to_yuv(
        self, write_manifest: Write
    ) -> None:
        chains = textured(write_manifest).split(";\n")
        blend = next(i for i, c in enumerate(chains) if "blend=all_mode=screen" in c)
        back = next(
            i for i, c in enumerate(chains) if "out_color_matrix=bt709" in c and "noise" in c
        )
        assert blend < back
        assert "all_opacity" not in "".join(chains)  # corrupts 16-bit RGB in ffmpeg 6.1
        assert chains[blend - 1].endswith("format=gbrp16le[gv1r0]")

    def test_grain_comes_after_the_return_to_8_bit_and_nothing_follows_it_but_the_format(
        self, write_manifest: Write
    ) -> None:
        graded = next(c for c in textured(write_manifest).split(";\n") if "noise=" in c)
        tail = graded.split("out_color_matrix=bt709:out_range=tv", 1)[1]
        assert "format=yuv420p,noise=c0s=5:c0f=t+u,format=yuv420p" in tail
        assert graded.index("vignette=") < graded.index("noise=")
        assert graded.index("crop=iw:") < graded.index("noise=")

    def test_a_texture_for_the_whole_film_runs_on_the_finished_picture(
        self, write_manifest: Write
    ) -> None:
        script = textured(write_manifest, Texture(grain=3.0))
        assert "[vbase]format=yuv420p" in script
        assert "[vtex]setparams=colorspace=bt709" in script

    def test_grain_alone_does_not_send_the_picture_through_rgb(self, write_manifest: Write) -> None:
        script = textured(write_manifest, Texture(grain=3.0))
        assert "[vbase]format=yuv420p,noise=c0s=3:c0f=t+u,format=yuv420p[vtex]" in script

    def test_each_take_is_graded_before_a_dissolve_mixes_the_pictures(
        self, write_manifest: Write
    ) -> None:
        doc = document(
            [
                shot("a", 1, in_s=1, out_s=2, planned_s=1),
                shot("b", 2, in_s=1, out_s=2, planned_s=1, transition_in="dissolve"),
            ]
        )
        known = FakeProber(facts("/media/a.mp4"), facts("/media/b.mp4"))
        grades = {"*": Grade(cubes=(Path("/g/look.cube"),), texture=Texture(halation=0.2))}
        script = compile_plan(Planner(known, grades).plan(write_manifest(doc))).script
        assert script.count("lut3d") == 2
        assert script.rindex("lut3d") < script.index("xfade=")
        assert script.rindex("blend=all_mode=screen") < script.index("xfade=")

    def test_no_texture_leaves_the_chain_without_any(self, write_manifest: Write) -> None:
        doc = document([shot("a", 1)])
        plan = Planner(FakeProber(facts("/media/a.mp4")), {"*": Grade(cubes=(Path("/g/x.cube"),))})
        script = compile_plan(plan.plan(write_manifest(doc))).script
        assert not any(word in script for word in ("noise", "vignette", "blend", "pad=iw"))


class TestGradesFile:
    def write(self, tmp_path: Path, text: str) -> Path:
        path = tmp_path / "grades.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_list_of_cubes_keeps_its_order_and_resolves_against_the_file(
        self, tmp_path: Path
    ) -> None:
        path = self.write(tmp_path, '{"s1": {"cube": ["match/s1.cube", "/abs/look.cube"]}}')
        grade = load_grades(path)["s1"]
        assert grade.cubes == (tmp_path / "match/s1.cube", Path("/abs/look.cube"))

    def test_a_texture_by_name_or_by_object(self, tmp_path: Path) -> None:
        path = self.write(
            tmp_path,
            '{"a": {"texture": "film-print"}, "b": {"texture": {"grain": 4, "letterbox": 2.0}}}',
        )
        found = load_grades(path)
        assert found["a"].texture == PRESETS["film-print"]
        assert found["b"].texture == Texture(grain=4.0, letterbox=2.0)

    @pytest.mark.parametrize(
        ("text", "words"),
        [
            ('{"a": {}}', "needs a cube"),
            ('{"a": {"texture": "nope"}}', "no texture preset"),
            ('{"a": {"texture": {"glitter": 1}}}', "unknown texture"),
            ('{"a": {"texture": {"grain": 99}}}', "grain"),
            ('{"a": {"cdl": {"power": 0}}}', "power"),
        ],
    )
    def test_a_bad_entry_is_named(self, tmp_path: Path, text: str, words: str) -> None:
        with pytest.raises(ManifestError, match=words):
            load_grades(self.write(tmp_path, text))

    def test_parse_texture_refuses_a_bool_where_a_number_belongs(self) -> None:
        with pytest.raises(ManifestError, match="number"):
            parse_texture({"grain": True}, "t")
