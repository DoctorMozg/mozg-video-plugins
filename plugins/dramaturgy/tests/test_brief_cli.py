"""The `brief` command: a package file in, the open questions of its brief out, or the fields a
song analysis gives its song."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.brief_cli import brief_command
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE, CommandLine
from fixtures_package import SuiteExample
from package_docs import music_video, song_of
from stage_docs import WriteCut, drop_part
from stage_docs import write_cut as write_cut  # the fixture

Answer = tuple[int, str, str]
RunBrief = Callable[..., Answer]

# The four answers that the harbour example leaves out.
LEFT_OPEN: Json = {
    "brief.wordless": False,
    "brief.youngest_viewer_age": 18,
    "brief.palette": "colour",
    "brief.style_family": "live_action",
}


@pytest.fixture
def run_brief() -> RunBrief:
    """Runs `dramakit brief missing` with the arguments given."""

    def run(*argv: str) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        status = CommandLine("dramakit", [brief_command()]).run(
            ["brief", "missing", *argv], out, err
        )
        return status, out.getvalue(), err.getvalue()

    return run


class TestAsking:
    def test_a_brief_with_every_answer_exits_zero(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        status, out, err = run_brief(str(write_cut("brief", edits=LEFT_OPEN)))

        assert (status, err) == (EXIT_OK, "")
        assert (
            out.splitlines()[0]
            == "harbour-morning (social, generated): 28 of 28 questions answered"
        )

    def test_a_brief_with_open_questions_exits_one_and_names_them(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        status, out, err = run_brief(str(write_cut("brief")))

        assert (status, err) == (EXIT_FAILED, "")
        assert out.splitlines()[:5] == [
            "harbour-morning (social, generated): 24 of 28 questions answered",
            "missing: youngest_viewer_age",
            "missing: palette",
            "missing: style_family",
            "missing: wordless",
        ]

    def test_a_footage_brief_is_asked_for_its_family_and_mode(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        _, out, _ = run_brief(str(write_cut("brief", base="kitchen")))

        assert out.splitlines()[0].startswith("kitchen-recap (social, footage): ")
        assert "not asked: generator_profile (footage generates nothing)" in out

    def test_only_the_brief_is_read_so_a_package_written_to_the_end_answers_too(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        early = run_brief(str(write_cut("brief")))
        whole = run_brief(str(write_cut(None)))

        assert early[:2] == whole[:2]

    def test_the_package_is_not_changed(self, run_brief: RunBrief, write_cut: WriteCut) -> None:
        package = write_cut("brief")
        before = package.read_bytes()

        run_brief(str(package))

        assert package.read_bytes() == before

    def test_a_package_id_with_a_control_character_is_shown_on_one_line(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        _, out, _ = run_brief(str(write_cut("brief", edits={"package_id": "x\x1by"})))

        assert out.splitlines()[0].startswith("x?y (social, generated): ")

    def test_the_answer_in_json_sorts_the_questions(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_brief(str(write_cut("brief")), "--json")

        report = json.loads(out)
        assert status == EXIT_FAILED
        assert report["missing"] == ["youngest_viewer_age", "palette", "style_family", "wordless"]
        assert (report["family"], report["mode"], report["asked"]) == ("social", "generated", 28)

    def test_the_answer_in_json_of_a_complete_brief_has_none_missing(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_brief(str(write_cut("brief", edits=LEFT_OPEN)), "--json")

        assert (status, json.loads(out)["missing"]) == (EXIT_OK, [])


class TestRefusals:
    def test_a_package_without_a_brief_is_sent_back_to_the_brief_stage(
        self, run_brief: RunBrief, write_cut: WriteCut
    ) -> None:
        headless = drop_part(write_cut("brief"), "brief")

        status, out, err = run_brief(str(headless))

        assert (status, out) == (EXIT_USAGE, "")
        assert f"{headless}: brief is missing: the stage brief (skill drama-brief) writes it" in err

    @pytest.mark.parametrize("text", ["", "{", "[]", '{"brief": []}'])
    def test_a_file_that_is_no_package_is_refused_with_its_name(
        self, run_brief: RunBrief, tmp_path: Path, text: str
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text(text, encoding="utf-8")

        status, out, err = run_brief(str(broken))

        assert (status, out) == (EXIT_USAGE, "")
        assert str(broken) in err

    def test_a_file_that_is_not_there_is_refused(self, run_brief: RunBrief, tmp_path: Path) -> None:
        status, _, err = run_brief(str(tmp_path / "gone.json"))

        assert status == EXIT_USAGE
        assert "package file not found" in err

    def test_a_package_is_required(self, run_brief: RunBrief) -> None:
        with pytest.raises(SystemExit) as stop:
            run_brief()

        assert stop.value.code == EXIT_USAGE


SONG_BYTES = b"the bytes of a song file"


@pytest.fixture
def run_song(suite_example: SuiteExample, write_cut: WriteCut) -> RunBrief:
    """Runs `dramakit brief song` on a music video whose song.wav lies beside it, with the contract
    example as the analysis, its song.sha256 that of song.wav unless `sha256` is given.
    """

    def run(*, package: Json | None = None, sha256: str | None = None) -> Answer:
        cut = write_cut("brief", edits=music_video(song_of(12)) if package is None else package)
        (cut.parent / "song.wav").write_bytes(SONG_BYTES)
        analysis = suite_example("song-analysis", "song")
        analysis["song"]["sha256"] = sha256 or hashlib.sha256(SONG_BYTES).hexdigest()
        analysis_file = cut.parent / "analysis.json"
        analysis_file.write_text(json.dumps(analysis), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        status = CommandLine("dramakit", [brief_command()]).run(
            ["brief", "song", str(cut), "--analysis", str(analysis_file)], out, err
        )
        return status, out.getvalue(), err.getvalue()

    return run


class TestSongAnalysis:
    def test_the_fields_of_the_example_are_printed_as_json(self, run_song: RunBrief) -> None:
        status, out, err = run_song()

        assert (status, err) == (EXIT_OK, "")
        assert json.loads(out) == {
            "vocal_activity": [{"from_s": 1.02, "to_s": 4.6}, {"from_s": 6.2, "to_s": 11.4}],
            "downbeats_s": [0.42, 2.82, 5.22, 7.62, 10.02],
            "hits_s": [2.82, 7.62],
        }

    def test_an_analysis_of_another_song_is_refused(self, run_song: RunBrief) -> None:
        status, out, err = run_song(sha256="0" * 64)

        assert (status, out) == (EXIT_USAGE, "")
        assert "and brief.song.file song.wav has sha256 " in err

    def test_a_brief_without_a_song_is_refused(self, run_song: RunBrief) -> None:
        status, out, err = run_song(package={})

        assert (status, out) == (EXIT_USAGE, "")
        assert "records no song to analyse" in err
