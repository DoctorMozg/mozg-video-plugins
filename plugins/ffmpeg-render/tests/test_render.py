from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot
from ffkit.errors import RenderError
from ffkit.graph import Graph, compile_plan
from ffkit.plan import Planner, RenderPlan
from ffkit.render import (
    Outputs,
    Renderer,
    build_argv,
    choose_outputs,
    series_folder,
    timeout_for,
)


def tiny_plan(write_manifest: Write) -> RenderPlan:
    manifest = write_manifest(document([shot("a", 1)]))
    return Planner(FakeProber(facts("/media/a.mp4"))).plan(manifest)


class TestChooseOutputs:
    def test_a_free_name_is_used_as_it_is(self, tmp_path: Path) -> None:
        found = choose_outputs(tmp_path, "film")
        assert found.master is not None
        assert found.master.name == "film_master.mov"
        assert found.review.name == "film_review.mp4"
        assert found.graph.name == "film.graph.txt"

    def test_a_taken_name_gets_the_next_free_revision_and_the_old_files_stay(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "film_review.mp4").write_text("old")
        (tmp_path / "film-r2.graph.txt").write_text("old")
        master = choose_outputs(tmp_path, "film").master
        assert master is not None
        assert master.name == "film-r3_master.mov"
        assert (tmp_path / "film_review.mp4").read_text() == "old"

    def test_a_name_with_a_slash_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="plain file name"):
            choose_outputs(tmp_path, "a/b")


class TestReviewCrf:
    def test_the_review_file_is_encoded_at_the_asked_crf(self, write_manifest: Write) -> None:
        plan = tiny_plan(write_manifest)
        argv = build_argv(
            plan, compile_plan(plan), Path("g.txt"), None, Path("r.part"), "ffmpeg", "prores", 9
        )
        assert argv[argv.index("-crf") + 1] == "9"

    def test_the_default_is_18_and_travels_with_the_outputs(self, tmp_path: Path) -> None:
        assert choose_outputs(tmp_path, "film").review_crf == 18
        assert choose_outputs(tmp_path, "film", review_crf=30).review_crf == 30

    @pytest.mark.parametrize("crf", [-1, 52])
    def test_a_crf_outside_0_to_51_is_refused(self, tmp_path: Path, crf: int) -> None:
        with pytest.raises(ValueError, match="review_crf must be 0 to 51"):
            choose_outputs(tmp_path, "film", review_crf=crf)


class TestSeriesFolder:
    def test_an_episode_goes_to_a_folder_named_for_its_series(self, tmp_path: Path) -> None:
        assert series_folder(tmp_path, "harbour-tales") == tmp_path / "harbour-tales"

    def test_a_folder_of_that_name_already_in_the_path_is_kept(self, tmp_path: Path) -> None:
        inside = tmp_path / "harbour-tales" / "ep2"
        assert series_folder(inside, "harbour-tales") == inside

    def test_a_film_outside_any_series_stays_where_it_was_sent(self, tmp_path: Path) -> None:
        assert series_folder(tmp_path, None) == tmp_path

    @pytest.mark.parametrize("series_id", ["", "a/b", ".."])
    def test_a_series_id_that_is_no_folder_name_is_refused(
        self, tmp_path: Path, series_id: str
    ) -> None:
        with pytest.raises(ValueError, match="plain folder name"):
            series_folder(tmp_path, series_id)

    def test_the_manifest_names_its_series(self, write_manifest: Write) -> None:
        doc = document([shot("a", 1)])
        doc["project"]["series"] = {"series_id": "harbour-tales", "episode": 3}
        assert write_manifest(doc).project.series_id == "harbour-tales"
        assert write_manifest(document([shot("a", 1)])).project.series_id is None


class TestMasterChoice:
    def test_none_names_no_master_and_the_run_owns_two_files(self, tmp_path: Path) -> None:
        found = choose_outputs(tmp_path, "film", "none")
        assert found.master is None
        assert [p.name for p in found.all()] == ["film_review.mp4", "film.graph.txt"]

    def test_an_unknown_master_is_refused_with_the_choices(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match=r"prores, dnxhr_lb, none.*'raw'"):
            choose_outputs(tmp_path, "film", "raw")


class TestArgv:
    def test_one_command_writes_both_files_from_one_graph_file(self, write_manifest: Write) -> None:
        plan = tiny_plan(write_manifest)
        graph = compile_plan(plan)
        argv = build_argv(plan, graph, Path("g.txt"), Path("m.part"), Path("r.part"))
        assert argv[argv.index("-filter_complex_script") + 1] == "g.txt"
        assert argv.count("-map") == 4
        assert argv[-1] == "r.part"
        assert argv[argv.index("m.part") - 1] == "mov"
        text = " ".join(argv)
        assert "prores_ks -profile:v 3" in text
        assert "pcm_s24le" in text
        assert "libx264" in text
        assert (
            text.count("-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv")
            == 2
        )

    def test_dnxhr_lb_swaps_the_master_codec_only(self, write_manifest: Write) -> None:
        plan = tiny_plan(write_manifest)
        argv = build_argv(
            plan,
            compile_plan(plan),
            Path("g.txt"),
            Path("m.part"),
            Path("r.part"),
            "ffmpeg",
            "dnxhr_lb",
        )
        text = " ".join(argv)
        assert "dnxhd -profile:v dnxhr_lb" in text
        assert "prores_ks" not in text
        assert argv[argv.index("m.part") - 1] == "mov"

    def test_without_a_master_the_master_branch_goes_to_nothing_and_the_review_stays(
        self, write_manifest: Write
    ) -> None:
        plan = tiny_plan(write_manifest)
        graph = compile_plan(plan)
        argv = build_argv(plan, graph, Path("g.txt"), None, Path("r.part"))
        assert argv.count("-map") == 4
        assert argv[argv.index("-f") + 1 : argv.index("-f") + 3] == ["null", "-"]
        assert "prores_ks" not in argv
        assert argv[-1] == "r.part"

    def test_the_time_limit_grows_with_the_film(self) -> None:
        assert timeout_for(60) > timeout_for(10) > 0


class TestRenderer:
    def test_a_run_without_a_master_leaves_no_master_file(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        script = tmp_path / "ffmpeg"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        done = Renderer(program=str(script)).render(
            tiny_plan(write_manifest),
            Graph((), "x"),
            choose_outputs(tmp_path / "out", "film", "none"),
        )
        assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
            "film.graph.txt",
            "film_review.mp4",
        ]
        assert done.master is None

    def outputs(self, folder: Path) -> Outputs:
        return choose_outputs(folder, "film")

    def test_it_never_takes_over_a_file_that_exists(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        plan = tiny_plan(write_manifest)
        outputs = self.outputs(tmp_path)
        outputs.review.write_text("precious")
        with pytest.raises(RenderError, match="never overwrites"):
            Renderer(program="/bin/true").render(plan, Graph((), ""), outputs)
        assert outputs.review.read_text() == "precious"
        assert not list(tmp_path.glob("*.part"))

    def test_a_failed_run_leaves_no_part_file_and_says_why(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        plan = tiny_plan(write_manifest)
        script = tmp_path / "ffmpeg"
        script.write_text("#!/bin/sh\necho 'boom: no such filter' >&2\nexit 3\n")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        outputs = self.outputs(tmp_path / "out")
        with pytest.raises(RenderError, match=r"status 3.*boom: no such filter"):
            Renderer(program=str(script)).render(plan, Graph((), ""), outputs)
        assert not list((tmp_path / "out").iterdir())

    def test_a_run_over_its_time_limit_is_stopped(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        plan = tiny_plan(write_manifest)
        script = tmp_path / "ffmpeg"
        script.write_text("#!/bin/sh\nsleep 5\n")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        with pytest.raises(RenderError, match="did not finish"):
            Renderer(program=str(script), timeout_s=0.2).render(
                plan, Graph((), ""), self.outputs(tmp_path / "out")
            )
        assert not os.listdir(tmp_path / "out")

    def test_a_good_run_gives_every_file_its_name_only_at_the_end(
        self, tmp_path: Path, write_manifest: Write
    ) -> None:
        plan = tiny_plan(write_manifest)
        script = tmp_path / "ffmpeg"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        done = Renderer(program=str(script)).render(
            plan, Graph((), "x"), self.outputs(tmp_path / "out")
        )
        assert all(path.exists() for path in done.all())
        assert done.graph.read_text() == "x"
        assert not list((tmp_path / "out").glob("*.part"))
