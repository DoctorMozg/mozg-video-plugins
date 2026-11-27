"""`dramakit viewer view`: the viewing reader, the arm folders and the blindness of the arms."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main
from dramakit.viewer_round import clock, transcript_lines
from dramakit.viewer_viewing import ViewingError, Word, read_viewing
from fixtures_package import WritePackage

REPO = Path(__file__).resolve().parents[3]
EXAMPLE = REPO / "contracts" / "film-viewing" / "examples" / "viewing.json"
JPEG = b"\xff\xd8\xff\xd9"

Run = Callable[..., tuple[int, str, str]]
MakeViewing = Callable[[list[tuple[str, float, float]] | None], Path]

# Words that share no content word with the answers of the harbour package.
SPOKEN = [("Good", 0.5, 0.8), ("evening", 0.8, 1.3), ("everyone", 1.3, 1.9), ("listen", 3.0, 3.5)]


@pytest.fixture
def run_viewer() -> Run:
    def run(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["viewer", *(str(each) for each in argv)], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def make_viewing(tmp_path: Path) -> MakeViewing:
    def make(words: list[tuple[str, float, float]] | None = None) -> Path:
        folder = tmp_path / "viewing"
        (folder / "sheets").mkdir(parents=True, exist_ok=True)
        (folder / "sheets" / "sheet-01.jpg").write_bytes(JPEG)
        document: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        document["transcript"]["words"] = [
            {"word": w, "start_s": s, "end_s": e, "probability": 0.9}
            for w, s, e in (SPOKEN if words is None else words)
        ]
        path = folder / "viewing.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return make


@pytest.fixture
def key_file(run_viewer: Run, write_package: WritePackage, tmp_path: Path) -> Path:
    out = tmp_path / "key.json"
    assert run_viewer("key", write_package(), "--out", out)[0] == 0
    return out


class TestReadViewing:
    def test_the_contract_example_reads_with_sheets_beside_it(self) -> None:
        viewing = read_viewing(EXAMPLE)

        assert viewing.duration_s == 6.0
        assert [w.text for w in viewing.words][:2] == ["Every", "morning"]
        assert viewing.sheets[0].file == EXAMPLE.parent / "sheets" / "sheet-01.jpg"
        assert viewing.sheets[0].frames_s[0] == 0.5

    def test_a_document_that_breaks_the_contract_is_refused_with_its_path(
        self, make_viewing: MakeViewing
    ) -> None:
        path = make_viewing(None)
        document = json.loads(path.read_text(encoding="utf-8"))
        document["film"]["sha256"] = "nope"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(ViewingError, match=r"film-viewing contract.*sha256"):
            read_viewing(path)

    def test_a_made_at_that_is_no_timestamp_is_refused(self, make_viewing: MakeViewing) -> None:
        path = make_viewing(None)
        document = json.loads(path.read_text(encoding="utf-8"))
        document["made_at"] = "yesterday"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(ViewingError, match="made_at"):
            read_viewing(path)

    def test_a_missing_file_is_a_viewing_error(self, tmp_path: Path) -> None:
        with pytest.raises(ViewingError, match="not found"):
            read_viewing(tmp_path / "none.json")


class TestTranscript:
    def words(self, *spec: tuple[str, float, float]) -> tuple[Word, ...]:
        return tuple(Word(t, s, e) for t, s, e in spec)

    def test_a_gap_of_point_six_seconds_starts_a_new_line(self) -> None:
        lines = transcript_lines(self.words(("a", 0.0, 1.0), ("b", 1.5, 2.0), ("c", 2.6, 3.0)))

        assert lines == ["[00:00.0] a b", "[00:02.6] c"]

    def test_the_clock_rounds_to_a_tenth_before_it_splits_minutes(self) -> None:
        assert clock(59.96) == "01:00.0"
        assert clock(75.04) == "01:15.0"

    def test_a_film_without_speech_has_no_lines(self) -> None:
        assert transcript_lines(()) == []


class TestArmFolders:
    @pytest.fixture
    def round_dir(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> Path:
        out = tmp_path / "round"
        status, _, err = run_viewer("view", key_file, make_viewing(None), out)
        assert (status, err) == (0, "")
        return out

    def test_each_arm_holds_exactly_the_files_of_the_interface(self, round_dir: Path) -> None:
        files = sorted(str(p.relative_to(round_dir)) for p in round_dir.rglob("*") if p.is_file())

        assert files == [
            "control/probes.md",
            "full/open.md",
            "full/probes.md",
            "full/sheets.txt",
            "full/sheets/sheet-01.jpg",
            "full/transcript.txt",
            "narration/open.md",
            "narration/probes.md",
            "narration/transcript.txt",
        ]

    def test_the_transcript_has_a_header_and_timed_lines(self, round_dir: Path) -> None:
        lines = (round_dir / "narration" / "transcript.txt").read_text().splitlines()

        assert lines[0].startswith("# Narration arm:")
        assert lines[1:] == ["[00:00.5] Good evening everyone", "[00:03.0] listen"]

    def test_the_sheets_list_gives_the_frame_time_of_each_cell(self, round_dir: Path) -> None:
        text = (round_dir / "full" / "sheets.txt").read_text()

        assert "sheets/sheet-01.jpg  00:00.0-00:06.0  4 columns by 3 rows" in text
        assert "cells: 00:00.5 00:01.5 00:02.5 00:03.5 00:04.5 00:05.5" in text

    def test_probes_hold_ids_and_questions_and_control_has_no_open_part(
        self, round_dir: Path
    ) -> None:
        probes = (round_dir / "control" / "probes.md").read_text().splitlines()

        assert probes[0].startswith("# Control arm")
        assert probes[1] == "P01: At first, where is the fisherman?"
        assert not (round_dir / "control" / "open.md").exists()
        assert "O3:" in (round_dir / "full" / "open.md").read_text()

    def test_an_existing_arm_folder_is_never_overwritten(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, round_dir: Path
    ) -> None:
        marker = round_dir / "full" / "transcript.txt"
        marker.write_text("kept", encoding="utf-8")

        status, _, err = run_viewer("view", key_file, make_viewing(None), round_dir)

        assert status == 2
        assert "exist" in err
        assert marker.read_text() == "kept"

    def test_a_missing_sheet_file_stops_before_anything_is_written(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        viewing = make_viewing(None)
        (viewing.parent / "sheets" / "sheet-01.jpg").unlink()

        status, _, err = run_viewer("view", key_file, viewing, tmp_path / "r")

        assert status == 2
        assert "missing" in err
        assert not (tmp_path / "r" / "narration").exists()

    def test_a_film_without_speech_still_gets_a_transcript_note(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        out = tmp_path / "silent"
        assert run_viewer("view", key_file, make_viewing([]), out)[0] == 0

        text = (out / "narration" / "transcript.txt").read_text()

        assert "no speech was heard" in text


class TestKeyRefusals:
    def test_a_key_that_is_not_a_key_is_refused(
        self, run_viewer: Run, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        bad = tmp_path / "key.json"
        bad.write_text('{"probes": []}', encoding="utf-8")

        status, _, err = run_viewer("view", bad, make_viewing(None), tmp_path / "r")

        assert status == 2
        assert "package_id" in err

    def test_a_repeated_probe_id_is_refused(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        key = json.loads(key_file.read_text(encoding="utf-8"))
        key["probes"][1]["id"] = key["probes"][0]["id"]
        key_file.write_text(json.dumps(key), encoding="utf-8")

        status, _, err = run_viewer("view", key_file, make_viewing(None), tmp_path / "r")

        assert status == 2
        assert "P01 is used twice" in err

    def test_a_run_count_below_one_is_refused(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        status, _, err = run_viewer(
            "view", key_file, make_viewing(None), tmp_path / "r", "--runs", "0"
        )

        assert status == 2
        assert "--runs" in err


class TestDispatchOrder:
    def test_each_run_opens_first_then_probes_with_their_answer_files(
        self, run_viewer: Run, key_file: Path, make_viewing: MakeViewing, tmp_path: Path
    ) -> None:
        _, out, _ = run_viewer("view", key_file, make_viewing(None), tmp_path / "r", "--runs", "2")
        hints = [line for line in out.splitlines() if line.startswith("next:")]

        assert [h.split(":")[1].strip() for h in hints] == ["narration", "full", "control"]
        steps = hints[0].split("; ")
        assert [s.split(" ->")[0].split(": ")[-1] for s in steps] == [
            "open run 1",
            "probes run 1",
            "open run 2",
            "probes run 2",
        ]
        assert "narration/open.run2.answer.json" in hints[0]
        assert "narration/probes.run2.answer.json" in hints[0]
        assert "run 3" not in hints[0]
        assert "full/open.run1.answer.json" in hints[1]
        assert "full/probes.run1.answer.json" in hints[1]
        assert "open" not in hints[2].replace(str(tmp_path), "")


class TestBlindness:
    def test_no_answer_beat_carrier_package_or_key_appears_in_a_round(
        self,
        run_viewer: Run,
        write_package: WritePackage,
        make_viewing: MakeViewing,
        tmp_path: Path,
    ) -> None:
        package = write_package()
        key_path = tmp_path / "key.json"
        assert run_viewer("key", package, "--out", key_path)[0] == 0
        key = json.loads(key_path.read_text(encoding="utf-8"))
        out = tmp_path / "round"
        assert run_viewer("view", key_path, make_viewing(None), out)[0] == 0
        text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in out.rglob("*")
            if p.is_file() and p.suffix != ".jpg"
        ).lower()
        names = " ".join(str(p.relative_to(out)) for p in out.rglob("*")).lower()
        squashed = re.sub(r"\W+", " ", text)

        assert key["outcome"]
        assert re.sub(r"\W+", " ", key["outcome"].lower()).strip() not in squashed
        for probe in key["probes"]:
            answer = re.sub(r"\W+", " ", probe["answer"].lower()).strip()
            if len(answer.split()) >= 2:
                assert answer not in squashed, probe["id"]
            if probe["beat_id"]:
                assert not re.search(rf"\b{probe['beat_id']}\b", text), probe["beat_id"]
            if probe["carried_by"]:
                assert probe["carried_by"] not in text
        for secret in (key["package_id"], key_path.name, package.name, "carried_by", "beat"):
            assert secret.lower() not in text + names
