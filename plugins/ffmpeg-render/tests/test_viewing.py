"""`ffkit viewing`: the plan of the sheets, the checks on the document, and the command with a
stand-in transcriber. The real-model test is marked live_ml and needs a speech sample."""

from __future__ import annotations

import copy
import io
import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from builders import requires_ffmpeg
from ffkit import cli
from ffkit.captionwords import Word
from ffkit.errors import FfkitError
from ffkit.probe import FfprobeProber, MediaFacts
from ffkit.transcribe import Transcriber, Transcript
from ffkit.viewing import (
    CELLS,
    FilmViewer,
    SheetMaker,
    SheetPlan,
    ViewingError,
    ViewingSchema,
    frame_times,
    plan_sheets,
)

EXAMPLE = Path(__file__).resolve().parents[3] / "contracts/film-viewing/examples/viewing.json"
SPEECH = [Word("Every", 0.6, 0.9, 0.97), Word("morning", 0.9, 1.3, 0.95), Word("leaves.", 1.4, 2.0)]


class StandInTranscriber:
    def __init__(self, words: list[Word]) -> None:
        self.words = words

    def transcribe(self, media: Path) -> Transcript:
        return Transcript(self.words, "en", "small", "cpu", "int8", 6.0)


class FixedProber:
    def __init__(self, duration_s: float | None, *, audio: bool = True) -> None:
        self.duration_s, self.audio = duration_s, audio

    def probe(self, path: Path) -> MediaFacts:
        return MediaFacts(
            path,
            self.duration_s,
            False,
            video_codec="h264",
            audio_codec="aac" if self.audio else None,
        )


class SheetRecorder(SheetMaker):
    def __init__(self) -> None:
        super().__init__()
        self.made: list[str] = []

    def make(self, film: Path, plan: SheetPlan, folder: Path) -> None:
        self.made.append(plan.file)
        (folder / plan.file).write_bytes(b"jpeg")


@pytest.fixture(scope="module")
def schema() -> ViewingSchema:
    return ViewingSchema()


@pytest.fixture
def example() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture
def master(tmp_path: Path) -> Path:
    path = tmp_path / "film.mov"
    path.write_bytes(b"not a real film")
    return path


def viewer(schema: ViewingSchema, duration: float | None, words: list[Word] = SPEECH) -> FilmViewer:
    return FilmViewer(StandInTranscriber(words), FixedProber(duration), schema, SheetRecorder())


class TestSheetPlan:
    @pytest.mark.parametrize(
        ("duration", "times"),
        [(0.4, [0.0]), (1.0, [0.0]), (6.0, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]), (2.3, [0.0, 1.0, 2.0])],
    )
    def test_a_frame_is_taken_at_each_whole_second_from_0_and_a_short_film_still_gets_one(
        self, duration: float, times: list[float]
    ) -> None:
        assert frame_times(duration) == pytest.approx(times)

    def test_sheets_follow_each_other_and_span_the_film(self) -> None:
        plans = plan_sheets(30.3)
        assert [(p.start_s, p.end_s) for p in plans] == [(0, 12), (12, 24), (24, 30.3)]
        assert [len(p.frames) for p in plans] == [CELLS, CELLS, 7]
        assert plans[2].frames[-1] == 30.0

    def test_an_exact_multiple_of_the_cells_makes_no_empty_sheet(self) -> None:
        assert [p.end_s for p in plan_sheets(12.0)] == [12.0]

    def test_a_film_just_past_the_cells_gets_a_second_sheet_for_its_frame_at_12_s(self) -> None:
        assert [p.frames[-1] for p in plan_sheets(12.2)] == [11.0, 12.0]

    def test_a_film_without_length_is_refused(self) -> None:
        with pytest.raises(ViewingError, match="longer than 0 s"):
            plan_sheets(0)


class TestSchemaChecks:
    def test_the_example_passes(self, schema: ViewingSchema, example: dict[str, Any]) -> None:
        schema.validate(example)

    def test_a_shape_error_names_the_field(
        self, schema: ViewingSchema, example: dict[str, Any]
    ) -> None:
        example["film"]["sha256"] = "xyz"
        with pytest.raises(ViewingError, match="film/sha256"):
            schema.validate(example)

    @pytest.mark.parametrize(
        ("edit", "message"),
        [
            (lambda d: d["transcript"]["words"][1].update(end_s=0.5), "before it starts"),
            (lambda d: d["transcript"]["words"][2].update(start_s=0.1), "before the one at"),
            (lambda d: d["transcript"]["words"][-1].update(end_s=6.5), "past the film"),
            (lambda d: d["sheets"][0].update(columns=1, rows=1), "6 frames in 1 cells"),
            (lambda d: d["sheets"][0].update(end_s=5.0), "not the film's"),
            (lambda d: d["sheets"][0]["frames"].reverse(), "do not rise"),
            (lambda d: d["sheets"][0]["frames"].append(6.5), "do not rise"),
        ],
    )
    def test_what_json_schema_cannot_say_is_refused(
        self,
        schema: ViewingSchema,
        example: dict[str, Any],
        edit: Callable[[dict[str, Any]], object],
        message: str,
    ) -> None:
        broken = copy.deepcopy(example)
        edit(broken)
        with pytest.raises(ViewingError, match=message):
            schema.validate(broken)

    def test_overlapping_sheets_are_refused(
        self, schema: ViewingSchema, example: dict[str, Any]
    ) -> None:
        example["sheets"] = [
            {**example["sheets"][0], "end_s": 4.0, "frames": [0.5]},
            {**example["sheets"][0], "file": "sheets/sheet-02.jpg", "start_s": 3.0},
        ]
        with pytest.raises(ViewingError, match="after one to"):
            schema.validate(example)


class TestViewer:
    def test_it_writes_a_document_that_validates(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "view"
        out.mkdir()
        done = viewer(schema, 30.3).view(master, out)
        document = json.loads((out / "viewing.json").read_text(encoding="utf-8"))
        schema.validate(document)
        assert (done.words, done.sheets, done.language) == (3, 3, "en")
        assert document["film"]["duration_s"] == 30.3
        assert document["transcript"]["model"] == "faster-whisper small int8"
        assert sorted(p.name for p in (out / "sheets").iterdir()) == [
            "sheet-01.jpg",
            "sheet-02.jpg",
            "sheet-03.jpg",
        ]

    def test_a_word_a_hair_past_the_end_is_cut_but_a_far_one_fails(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        near = viewer(schema, 2.0, [Word("end", 1.5, 2.2)])
        near.view(master, tmp_path)
        words = json.loads((tmp_path / "viewing.json").read_text(encoding="utf-8"))["transcript"]
        assert words["words"][0]["end_s"] == 2.0
        far = viewer(schema, 2.0, [Word("end", 1.5, 3.0)])
        with pytest.raises(ViewingError, match="past the film"):
            far.view(master, tmp_path / "other")

    def test_a_film_with_no_speech_gets_an_empty_transcript(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        viewer(schema, 3.0, []).view(master, tmp_path)
        document = json.loads((tmp_path / "viewing.json").read_text(encoding="utf-8"))
        assert document["transcript"]["words"] == []

    def test_nothing_is_written_when_the_document_is_invalid(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "view"
        bad = viewer(schema, 3.0, [Word("late", 2.0, 1.0)])
        with pytest.raises(ViewingError, match="before it starts"):
            bad.view(master, out)
        assert not out.exists()

    def test_an_existing_document_is_never_replaced(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        (tmp_path / "viewing.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ViewingError, match="never overwrites"):
            viewer(schema, 3.0).view(master, tmp_path)

    def test_a_film_without_sound_is_refused(
        self, schema: ViewingSchema, master: Path, tmp_path: Path
    ) -> None:
        silent = FilmViewer(
            StandInTranscriber(SPEECH), FixedProber(3.0, audio=False), schema, SheetRecorder()
        )
        with pytest.raises(ViewingError, match="audio=False"):
            silent.view(master, tmp_path)


def brightness_film(path: Path, seconds: float) -> Path:
    """Grey that rises 17 levels a second, so a cell's brightness tells when it was taken."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
         f"color=c=black:size=160x90:rate=24:duration={seconds},format=gray,"
         "geq=lum='17*T':cb=128:cr=128,format=yuv420p",
         "-f", "lavfi", "-i", f"sine=duration={seconds}", "-shortest", str(path)],
        check=True, timeout=60,
    )  # fmt: skip
    return path


def cell_level(sheet: Path, column: int, row: int) -> int:
    # The centre of the cell, as a share of the sheet, so the padding does not matter.
    where = f"x=(iw/4)*({column}+0.5):y=(ih/3)*({row}+0.5)"
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(sheet), "-vf",
         f"format=gray,crop=w=1:h=1:{where}", "-f", "rawvideo", "-"],
        capture_output=True, check=True, timeout=30,
    )  # fmt: skip
    return done.stdout[0]


@requires_ffmpeg
class TestRealSheets:
    def test_sheets_cover_the_film_and_each_cell_shows_its_recorded_time(
        self, schema: ViewingSchema, tmp_path: Path
    ) -> None:
        film = brightness_film(tmp_path / "film.mp4", 14.3)
        out = tmp_path / "view"
        out.mkdir()
        FilmViewer(StandInTranscriber(SPEECH), FfprobeProber(), schema).view(film, out)
        document = json.loads((out / "viewing.json").read_text(encoding="utf-8"))
        sheets = document["sheets"]
        assert sheets[0]["start_s"] == 0
        assert sheets[-1]["end_s"] == pytest.approx(document["film"]["duration_s"])
        assert [len(sheet["frames"]) for sheet in sheets] == [12, 3]
        for sheet in sheets:
            for index, time in enumerate(sheet["frames"]):
                level = cell_level(out / sheet["file"], index % 4, index // 4)
                assert level == pytest.approx(17 * time, abs=4), (sheet["file"], time)


class TestCommand:
    def test_help_lists_the_command(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert cli.main(["viewing", "--help"], io.StringIO(), io.StringIO()) == 0
        assert "--out" in capsys.readouterr().out

    def test_a_missing_film_fails_with_its_path(self, tmp_path: Path) -> None:
        err = io.StringIO()
        argv = ["viewing", str(tmp_path / "no.mov"), "--out", str(tmp_path)]
        code = cli.main(argv, io.StringIO(), err)
        assert code == 1
        assert "no.mov" in err.getvalue()


@pytest.mark.live_ml
@requires_ffmpeg
def test_real_whisper_hears_the_words_of_a_short_film(
    schema: ViewingSchema, tmp_path: Path
) -> None:
    sample = os.environ.get("FFKIT_SPEECH_SAMPLE")
    if not sample or not Path(sample).is_file():
        pytest.skip("FFKIT_SPEECH_SAMPLE must name a WAV of about 6 s of spoken words")
    film = tmp_path / "film.mp4"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=24",
         "-i", sample, "-t", "6", "-shortest", "-pix_fmt", "yuv420p", str(film)],
        check=True, timeout=120,
    )  # fmt: skip
    out = tmp_path / "view"
    out.mkdir()
    done = FilmViewer(Transcriber("small"), FfprobeProber(), schema).view(film, out)
    document = json.loads((out / "viewing.json").read_text(encoding="utf-8"))
    assert done.words > 3
    assert document["sheets"][-1]["end_s"] == pytest.approx(document["film"]["duration_s"])
    with pytest.raises(FfkitError):
        FilmViewer(Transcriber("small"), FfprobeProber(), schema).view(film, out)
