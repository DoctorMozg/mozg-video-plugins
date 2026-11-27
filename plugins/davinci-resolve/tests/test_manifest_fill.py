"""dvr-manifest fill: a planned fill is added to a skeleton or a bound manifest, so that the cut
keeps its places before the fill's take exists."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conform_docs import Rig, segment_of
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_cli import main
from manifest_docs import Doc, manifest, shot, stem

CHECKER = ManifestChecker.bundled()


def skeleton() -> Doc:
    return manifest(
        [shot("a", 1, planned_s=4), shot("b", 2, planned_s=3), shot("c", 3, planned_s=2)],
        stems=[stem("v", shot_id="b")],
    )


def written(folder: Path, document: Doc, name: str = "skeleton.json") -> Path:
    path = folder / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def fill(
    capsys: pytest.CaptureFixture[str], source: Path, out: Path, *flags: str
) -> tuple[int, str, str]:
    argv = ["fill", str(source), "--out", str(out), *flags]
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def shots_of(path: Path) -> list[Doc]:
    shots: list[Doc] = json.loads(path.read_text(encoding="utf-8"))["shots"]
    return shots


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return written(tmp_path, skeleton())


class TestAddingAFill:
    def test_the_fill_is_a_planned_generated_shot_of_the_shortfall_after_its_parent(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        code, _, err = fill(capsys, source, out, "--after", "a", "--seconds", "2")

        assert (code, err) == (0, "")
        added = shots_of(out)[1]
        assert added["shot_id"] == "a-fill"
        assert added["fills"] == "a"
        assert (added["status"], added["origin"], added["planned_s"]) == ("planned", "generated", 2)
        assert (added["scene_id"], added["fallback"]) == ("sc1", "black")

    def test_the_shots_after_it_move_one_place_and_the_rest_stay(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        fill(capsys, source, out, "--after", "a", "--seconds", "2")

        assert [(each["shot_id"], each["order"]) for each in shots_of(out)] == [
            ("a", 1),
            ("a-fill", 2),
            ("b", 3),
            ("c", 4),
        ]

    def test_stems_still_name_their_shots(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        fill(capsys, source, out, "--after", "a", "--seconds", "2")

        assert json.loads(out.read_text(encoding="utf-8"))["stems"][0]["shot_id"] == "b"

    def test_the_result_passes_the_checker_and_has_an_id_of_its_own(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        fill(capsys, source, out, "--after", "a", "--seconds", "2")

        document = json.loads(out.read_text(encoding="utf-8"))
        assert not CHECKER.check_document(document, tmp_path).failed
        assert document["manifest_id"] != "demo"

    def test_the_source_is_left_as_it_was(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        before = source.read_bytes()

        fill(capsys, source, tmp_path / "filled.json", "--after", "a", "--seconds", "2")

        assert source.read_bytes() == before

    def test_a_second_fill_of_a_shot_plays_after_the_first(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        first, second = tmp_path / "one.json", tmp_path / "two.json"
        fill(capsys, source, first, "--after", "a", "--seconds", "2")

        code, _, _ = fill(capsys, first, second, "--after", "a", "--seconds", "1.5")

        assert code == 0
        assert [(each["shot_id"], each["order"]) for each in shots_of(second)] == [
            ("a", 1),
            ("a-fill", 2),
            ("a-fill-2", 3),
            ("b", 4),
            ("c", 5),
        ]

    def test_the_id_can_be_chosen(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        fill(capsys, source, out, "--after", "b", "--seconds", "1", "--id", "tail")

        assert [each["shot_id"] for each in shots_of(out)] == ["a", "b", "tail", "c"]

    def test_json_names_the_fill_and_the_file(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "filled.json"

        _, text, _ = fill(capsys, source, out, "--after", "a", "--seconds", "2", "--json")

        report = json.loads(text)
        assert (report["fill_id"], report["after"], report["seconds"]) == ("a-fill", "a", 2)
        assert report["out"] == str(out)

    def test_the_summary_says_what_was_added(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        _, text, _ = fill(
            capsys, source, tmp_path / "filled.json", "--after", "a", "--seconds", "2"
        )

        assert "a-fill" in text
        assert "2 s" in text


class TestWhatItRefuses:
    @pytest.mark.parametrize(
        ("flags", "reason"),
        [
            (["--after", "zz", "--seconds", "2"], "names no shot"),
            (["--after", "a", "--seconds", "2", "--id", "b"], "already a shot"),
        ],
    )
    def test_a_request_the_manifest_cannot_take_writes_nothing(
        self,
        capsys: pytest.CaptureFixture[str],
        source: Path,
        tmp_path: Path,
        flags: list[str],
        reason: str,
    ) -> None:
        out = tmp_path / "filled.json"

        code, _, err = fill(capsys, source, out, *flags)

        assert code == 2
        assert reason in err
        assert not out.exists()

    @pytest.mark.parametrize("flags", [["--seconds", "0"], ["--seconds", "-1"], ["--id", "bad id"]])
    def test_a_length_or_id_that_is_no_value_is_refused_by_the_parser(
        self,
        capsys: pytest.CaptureFixture[str],
        source: Path,
        tmp_path: Path,
        flags: list[str],
    ) -> None:
        out = tmp_path / "filled.json"
        base = ["--after", "a", "--seconds", "2"]
        argv = [*base[:2], *flags] if flags[0] == "--seconds" else [*base, *flags]

        with pytest.raises(SystemExit) as stopped:
            fill(capsys, source, out, *argv)

        assert stopped.value.code == 2
        assert not out.exists()

    def test_a_shot_that_is_a_fill_cannot_be_filled(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        document = manifest([shot("a", 1), shot("a-fill", 2, fills="a", planned_s=1), shot("b", 3)])
        out = tmp_path / "filled.json"

        code, _, err = fill(
            capsys, written(tmp_path, document), out, "--after", "a-fill", "--seconds", "1"
        )

        assert code == 2
        assert "fills_parent" in err
        assert not out.exists()

    def test_footage_has_no_kept_picture_to_run_short(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        document = manifest(
            [shot("a", 1, origin="footage", clip_id="c1", in_s=0, out_s=4), shot("b", 2)]
        )
        out = tmp_path / "filled.json"

        code, _, err = fill(
            capsys, written(tmp_path, document), out, "--after", "a", "--seconds", "1"
        )

        assert code == 2
        assert "fills_parent" in err
        assert not out.exists()

    def test_an_existing_output_is_never_overwritten(
        self, capsys: pytest.CaptureFixture[str], source: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "taken.json"
        out.write_text("keep", encoding="utf-8")

        code, _, err = fill(capsys, source, out, "--after", "a", "--seconds", "2")

        assert code == 2
        assert "already exists" in err
        assert out.read_text(encoding="utf-8") == "keep"

    def test_a_manifest_that_fails_its_checks_is_not_touched(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        broken = manifest([shot("a", 1), shot("a", 2)])
        out = tmp_path / "filled.json"

        code, _, err = fill(
            capsys, written(tmp_path, broken), out, "--after", "a", "--seconds", "1"
        )

        assert code == 2
        assert "duplicate_id" in err
        assert not out.exists()

    def test_a_file_that_is_no_json_is_refused(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        bad = tmp_path / "bad.json"
        bad.write_text("{", encoding="utf-8")

        code, _, err = fill(capsys, bad, tmp_path / "out.json", "--after", "a", "--seconds", "1")

        assert code == 2
        assert "not valid JSON" in err


class TestTheCutKeepsItsPlaces:
    def test_the_conform_lays_black_for_the_fill_and_the_later_shots_keep_their_frames(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        rig = Rig(tmp_path)
        short = rig.ok_shot("a", 1, frames=97, in_s=0, out_s=2, planned_s=4)
        document = manifest([short, rig.ok_shot("b", 2)])
        out = tmp_path / "filled.json"

        code, _, _ = fill(
            capsys, written(tmp_path, document), out, "--after", "a", "--seconds", "2"
        )
        plan = rig.plan(json.loads(out.read_text(encoding="utf-8")))

        assert code == 0
        assert segment_of(plan, "a-fill").kind == "gap"
        assert segment_of(plan, "b").start_frame == 96
        assert "fill_needed" not in [finding.code for finding in plan.findings]
