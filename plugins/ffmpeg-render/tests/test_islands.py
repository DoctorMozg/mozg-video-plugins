"""Speech islands, the output-time voice cut and the round trip to cards,
on synthetic speech-like audio (tone bursts with known gaps) and no speech model."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import ClassVar

import pytest
from builders import requires_ffmpeg
from ffkit.captionwords import Word
from ffkit.cli import main
from ffkit.islands import (
    Detection,
    Island,
    IslandError,
    IslandFinder,
    attach_words,
    load_islands,
)

# Bursts of a 300 Hz tone stand for speech: (start, end) in seconds of the source.
BURSTS = [(1.0, 3.0), (4.0, 5.0), (8.0, 9.5)]
LENGTH = 11.0


def burst_expression(bursts: list[tuple[float, float]]) -> str:
    gate = "+".join(f"between(t,{begin},{end})" for begin, end in bursts)
    return f"0.5*sin(2*PI*300*t)*({gate})"


def make_speech(path: Path, bursts: list[tuple[float, float]] = BURSTS) -> Path:
    """A small clip: a test picture and the bursts as sound."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    command += ["-f", "lavfi", "-i", f"testsrc2=size=64x36:rate=24:duration={LENGTH}"]
    command += ["-f", "lavfi", "-i", f"aevalsrc='{burst_expression(bursts)}':s=16000:d={LENGTH}"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)]
    subprocess.run(command, check=True, timeout=60)
    return path


def words_file(path: Path, rows: list[tuple[str, float, float]]) -> Path:
    document = {
        "schema": "ffkit-words/1",
        "language": "en",
        "source": "talk.mp4",
        "words": [
            {"text": text, "start": start, "end": end, "probability": 0.9}
            for text, start, end in rows
        ],
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def talk(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_speech(tmp_path_factory.mktemp("talk") / "talk.mp4")


@requires_ffmpeg
class TestFinder:
    def test_islands_sit_on_the_bursts(self, talk: Path) -> None:
        found = IslandFinder(Detection()).find(talk, LENGTH)
        assert len(found) == len(BURSTS)
        for island, (begin, end) in zip(found, BURSTS, strict=True):
            assert island.start == pytest.approx(begin, abs=0.12)
            assert island.end == pytest.approx(end, abs=0.12)

    def test_a_gap_shorter_than_the_minimum_does_not_split(self, talk: Path) -> None:
        found = IslandFinder(Detection(min_silence_s=1.2)).find(talk, LENGTH)
        assert [round(each.start) for each in found] == [0, 8]
        assert found[0].end == pytest.approx(5.0, abs=0.12)

    def test_a_file_that_is_not_there_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(IslandError, match=r"nope\.wav"):
            IslandFinder(Detection()).find(tmp_path / "nope.wav", 5.0)


class TestWords:
    ISLANDS: ClassVar[list[Island]] = [Island(1.0, 3.0), Island(4.0, 5.0)]

    def test_words_go_to_the_island_they_overlap_most(self) -> None:
        words = [Word("a", 1.1, 1.5), Word("b", 3.8, 4.4), Word("c", 3.4, 3.8)]
        held, outside = attach_words(self.ISLANDS, words)
        assert [[w.text for w in each.words] for each in held] == [["a"], ["b"]]
        assert [w.text for w in outside] == ["c"]

    def test_a_word_stretched_over_a_silence_stays_with_its_island(self) -> None:
        held, outside = attach_words(self.ISLANDS, [Word("long", 2.0, 4.1)])
        assert [w.text for w in held[0].words] == ["long"]
        assert outside == []


@requires_ffmpeg
class TestCommands:
    def run(self, *argv: str) -> tuple[int, str, str]:
        import io

        out, err = io.StringIO(), io.StringIO()
        status = main(list(argv), out, err)
        return status, out.getvalue(), err.getvalue()

    def test_islands_writes_the_schema_with_words_and_the_outsiders(
        self, talk: Path, tmp_path: Path
    ) -> None:
        words = words_file(
            tmp_path / "w.json",
            [("in", 1.2, 1.6), ("two", 4.2, 4.5), ("ghost", 6.0, 6.4)],
        )
        out = tmp_path / "islands.json"
        status, text, _ = self.run(
            "captions", "islands", str(talk), "--words", str(words), "--out", str(out)
        )
        assert status == 0
        assert "2 of 3 words inside" in text
        document = json.loads(out.read_text(encoding="utf-8"))
        assert document["schema"] == "ffkit-islands/1"
        assert document["detection"]["noise_db"] == -38.0
        assert [len(row["words"]) for row in document["islands"]] == [1, 1, 0]
        assert [row["text"] for row in document["words_outside"]] == ["ghost"]
        assert len(load_islands(out)[0]) == 3

    def test_an_existing_output_is_refused(self, talk: Path, tmp_path: Path) -> None:
        out = tmp_path / "islands.json"
        out.write_text("{}", encoding="utf-8")
        status, _, err = self.run("captions", "islands", str(talk), "--out", str(out))
        assert status == 1
        assert "never overwrites" in err

    def test_a_file_of_another_schema_is_named(self, tmp_path: Path) -> None:
        wrong = tmp_path / "x.json"
        wrong.write_text('{"schema": "other"}', encoding="utf-8")
        with pytest.raises(IslandError, match="ffkit-islands/1"):
            load_islands(wrong)


def write_reel(folder: Path, shots: list[dict[str, object]], source: Path) -> Path:
    path = folder / "reel.json"
    path.write_text(
        json.dumps(
            {
                "schema": "ffkit-reel/1",
                "size": [64, 36],
                "fps": 24,
                "sources": {"a": source.name},
                "shots": shots,
            }
        ),
        encoding="utf-8",
    )
    return path


@requires_ffmpeg
class TestReelFlow:
    SHOTS: ClassVar[list[dict[str, object]]] = [
        {"id": "s1", "source": "a", "in_s": 1.5, "out_s": 2.5},
        {"id": "gap", "source": "a", "in_s": 6.0, "out_s": 7.0, "voice": False},
        {"id": "s2", "source": "a", "in_s": 8.0, "out_s": 9.0},
    ]

    @pytest.fixture
    def reel(self, talk: Path, tmp_path: Path) -> Path:
        copy = tmp_path / talk.name
        copy.write_bytes(talk.read_bytes())
        return write_reel(tmp_path, self.SHOTS, copy)

    def run(self, *argv: str) -> tuple[int, str]:
        import io

        out, err = io.StringIO(), io.StringIO()
        return main(list(argv), out, err), out.getvalue() + err.getvalue()

    def test_voice_cut_puts_speech_at_output_time_and_silence_elsewhere(
        self, reel: Path, tmp_path: Path
    ) -> None:
        stem = tmp_path / "cut.wav"
        assert self.run("captions", "voice", str(reel), "--out", str(stem))[0] == 0
        found = IslandFinder(Detection()).find(stem, 3.0)
        # s1 holds source 1.5-2.5 (1 s of speech), gap 1 s of silence, s2 8.0-9.0 (1 s).
        assert [(round(each.start, 1), round(each.end, 1)) for each in found] == [
            (0.0, 1.0),
            (2.0, 3.0),
        ]

    def test_cards_from_a_transcribed_voice_cut_land_at_the_same_output_times(
        self, reel: Path, tmp_path: Path
    ) -> None:
        source_words = words_file(
            tmp_path / "source.json", [("one", 1.5, 1.9), ("two", 2.0, 2.4), ("three", 8.1, 8.5)]
        )
        output_words = words_file(
            tmp_path / "output.json", [("one", 0.0, 0.4), ("two", 0.5, 0.9), ("three", 2.1, 2.5)]
        )
        from_source = tmp_path / "from_source.ass"
        from_voice = tmp_path / "from_voice.ass"
        assert (
            self.run(
                "captions",
                "cards",
                str(source_words),
                "--reel",
                str(reel),
                "--out",
                str(from_source),
            )[0]
            == 0
        )
        status, text = self.run(
            "captions",
            "cards",
            str(output_words),
            "--reel",
            str(reel),
            "--words-time",
            "output",
            "--out",
            str(from_voice),
        )
        assert status == 0, text

        def dialogue(path: Path) -> list[str]:
            return [
                row
                for row in path.read_text(encoding="utf-8").splitlines()
                if row.startswith("Dialogue")
            ]

        assert dialogue(from_voice) == dialogue(from_source)

    def test_words_heard_in_the_silence_of_a_voice_off_shot_become_no_card(
        self, reel: Path, tmp_path: Path
    ) -> None:
        words = words_file(
            tmp_path / "output.json",
            [("one", 0.0, 0.4), ("to", 1.2, 1.4), ("be", 1.5, 1.7), ("three", 2.1, 2.5)],
        )
        out = tmp_path / "cards.ass"
        status, text = self.run(
            "captions",
            "cards",
            str(words),
            "--reel",
            str(reel),
            "--words-time",
            "output",
            "--out",
            str(out),
        )
        assert status == 0, text
        assert "2 word(s) outside every voiced shot dropped: 'to' at 1.20 s, 'be' at 1.50 s" in text
        events = out.read_text(encoding="utf-8").split("[Events]")[1]
        assert "}THREE{" in events
        assert "}TO{" not in events
        assert "}BE{" not in events

    def test_output_time_words_need_a_reel(self, tmp_path: Path) -> None:
        words = words_file(tmp_path / "w.json", [("one", 0.1, 0.5)])
        status, text = self.run(
            "captions",
            "cards",
            str(words),
            "--words-time",
            "output",
            "--out",
            str(tmp_path / "x.ass"),
        )
        assert status == 1
        assert "--reel" in text
