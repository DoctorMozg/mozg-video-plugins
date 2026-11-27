"""`series library add` for music, sounds, footage, graphics and voices: each file is hashed and
measured on the owner's words, and a file the library cannot hold is refused."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cut_docs import lavfi_clip
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 11, 0, tzinfo=UTC)
WORDS = "Keep this one for the series."


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def ffmpeg(*arguments: str | Path) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, arguments)]
    subprocess.run(command, check=True, timeout=60)


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def series(bible_path: Path) -> str:
    return str(bible_path.parents[1])


@pytest.fixture
def library(bible_path: Path) -> Path:
    folder = bible_path.parents[1] / "library" / "new"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def tone(library: Path) -> Path:
    path = library / "tune.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:duration=2", path)
    return path


@pytest.fixture
def clip(library: Path) -> Path:
    path = library / "quay.mp4"
    ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1",
        "-f", "lavfi", "-i", "sine=duration=1",
        "-shortest", "-pix_fmt", "yuv420p", path,
    )  # fmt: skip
    return path


@pytest.fixture
def logo(library: Path) -> Path:
    path = library / "mark.png"
    ffmpeg(
        "-f", "lavfi", "-i", "color=c=red@0.5:size=64x32:rate=1:duration=1",
        "-frames:v", "1", "-pix_fmt", "rgba", path,
    )  # fmt: skip
    return path


def add(series: str, kind: str, file: Path, *more: str) -> tuple[int, str, str]:
    return run("library", "add", kind, str(file), *more, "--words", WORDS, "--series", series)


def add_voice(series: str, *options: str | Path) -> tuple[int, str, str]:
    given = [str(each) for each in options]
    return run("library", "add", "voices", *given, "--words", WORDS, "--series", series)


class TestMusic:
    def test_music_is_recorded_with_its_measured_length_and_loudness(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        status, out, _ = add(
            series, "music", tone, "--id", "dock-bed", "--role", "bed", "--rights", "own work"
        )

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["music"][-1]
        assert entry["id"] == "dock-bed"
        assert (entry["file"], entry["sha256"]) == (
            "../library/new/tune.wav",
            sha_of(tone),
        )
        assert (entry["role"], entry["rights"]) == ("bed", "own work")
        assert entry["length_s"] == pytest.approx(2, abs=0.05)
        assert entry["loudness_lufs"] == pytest.approx(-21.8, abs=0.5)
        assert out.startswith("recorded the music dock-bed: ../library/new/tune.wav, bed, 2.0")

    def test_the_owners_words_and_the_command_are_logged(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        add(series, "music", tone, "--id", "dock-bed", "--role", "bed")

        entry = read(bible_path)["log"][-1]
        assert entry["words"] == WORDS
        assert entry["command"].startswith("dramakit series library add music ")
        assert "--role bed" in entry["command"]

    def test_a_silent_file_has_no_loudness_to_record(
        self, bible_path: Path, series: str, library: Path
    ) -> None:
        silence = library / "silence.wav"
        ffmpeg("-f", "lavfi", "-i", "anullsrc=duration=2", silence)
        before = bible_path.read_bytes()

        status, _, err = add(series, "music", silence, "--id", "hush", "--role", "bed")

        assert status == EXIT_USAGE
        assert "is silent" in err
        assert bible_path.read_bytes() == before

    def test_a_picture_is_no_music(self, series: str, logo: Path) -> None:
        status, _, err = add(series, "music", logo, "--id", "mark", "--role", "bed")

        assert status == EXIT_USAGE
        assert "it has no sound" in err

    def test_a_role_outside_the_three_is_refused_by_the_parser(
        self, series: str, tone: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            add(series, "music", tone, "--id", "x", "--role", "jingle")

        assert "invalid choice: 'jingle'" in capsys.readouterr().err


class TestTheOtherKinds:
    def test_a_sound_is_recorded_with_its_length_and_place(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        status, _, _ = add(
            series, "sounds", tone, "--id", "gull", "--kind", "ambience", "--place", "deck"
        )

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["sounds"][-1]
        assert (entry["id"], entry["kind"], entry["place"]) == ("gull", "ambience", "deck")
        assert entry["length_s"] == pytest.approx(2, abs=0.05)

    def test_footage_is_recorded_with_its_size_rate_and_sound(
        self, bible_path: Path, series: str, clip: Path
    ) -> None:
        status, out, _ = add(series, "footage", clip, "--id", "quay", "--shows", "deck")

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["footage"][-1]
        assert entry["size"] == {"width": 160, "height": 120}
        assert (entry["fps"], entry["has_audio"], entry["shows"]) == (25, True, ["deck"])
        assert entry["length_s"] == pytest.approx(1, abs=0.1)
        assert "160x120 at 25 fps, with sound" in out

    def test_footage_that_is_already_graded_says_so(
        self, bible_path: Path, series: str, clip: Path
    ) -> None:
        add(series, "footage", clip, "--id", "graded-quay", "--graded")
        add(series, "footage", clip, "--id", "raw-quay")

        graded, raw = read(bible_path)["library"]["footage"][-2:]
        assert graded["graded"] is True
        assert "graded" not in raw

    def test_a_silent_clip_records_that_it_has_no_sound(
        self, bible_path: Path, series: str, library: Path
    ) -> None:
        plain = lavfi_clip(library / "plain.mp4")

        add(series, "footage", plain, "--id", "plain")

        assert read(bible_path)["library"]["footage"][-1]["has_audio"] is False

    def test_a_logo_is_measured_for_size_and_alpha(
        self, bible_path: Path, series: str, logo: Path
    ) -> None:
        status, _, _ = add(series, "graphics", logo, "--id", "mark", "--kind", "logo")

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["graphics"][-1]
        assert (entry["alpha"], entry["size"]) == (True, {"width": 64, "height": 32})
        assert "fields" not in entry

    def test_a_logo_without_alpha_says_so(
        self, bible_path: Path, series: str, library: Path
    ) -> None:
        flat = library / "flat.png"
        ffmpeg(
            "-f", "lavfi", "-i", "color=c=red:size=8x8:rate=1:duration=1", "-frames:v", "1", flat
        )

        add(series, "graphics", flat, "--id", "flat", "--kind", "logo")

        assert read(bible_path)["library"]["graphics"][-1]["alpha"] is False

    def test_a_title_template_records_its_slots_and_the_frame_it_was_built_for(
        self, bible_path: Path, series: str, library: Path
    ) -> None:
        template = library / "lower.setting"
        template.write_text("{ Tools = ordered() { } }", encoding="utf-8")

        status, out, _ = add(
            series,
            "graphics",
            template,
            "--id",
            "lower",
            "--kind",
            "title_template",
            "--size",
            "1080x1920",
            "--field",
            "name",
            "--field",
            "place",
        )

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["graphics"][-1]
        assert entry["fields"] == ["name", "place"]
        assert (entry["alpha"], entry["size"]) == (True, {"width": 1080, "height": 1920})
        assert entry["sha256"] == sha_of(template)
        assert "slots name, place" in out

    def test_a_voice_keeps_its_embedding_and_an_approved_line(
        self, bible_path: Path, series: str, library: Path, tone: Path
    ) -> None:
        embedding = library / "noor.safetensors"
        embedding.write_bytes(b"speaker embedding")

        status, _, _ = add_voice(
            series,
            *("--id", "noor-voice", "--character", "noor", "--profile", "qwen3_tts"),
            *("--origin", "designed"),
            *("--embedding", embedding, "--reference-line", tone),
        )

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["voices"][-1]
        assert entry["embedding"] == {
            "file": "../library/new/noor.safetensors",
            "sha256": sha_of(embedding),
        }
        assert entry["reference_line"]["sha256"] == sha_of(tone)


class TestRefusals:
    @pytest.mark.parametrize(
        ("kind", "more", "refusal"),
        [
            ("music", ["--id", "ferry-theme", "--role", "theme"], "ferry-theme"),
            ("sounds", ["--id", "ferry-theme", "--kind", "sfx"], "ferry-theme"),
            ("sounds", ["--id", "gull", "--kind", "ambience", "--place", "moon"], "'moon'"),
            ("footage", ["--id", "quay", "--shows", "moon"], "'moon'"),
        ],
        ids=["repeated-id", "id-across-kinds", "unknown-place", "unknown-subject"],
    )
    def test_what_the_bible_does_not_hold_is_refused_and_the_bible_stays(
        self,
        bible_path: Path,
        series: str,
        tone: Path,
        clip: Path,
        kind: str,
        more: list[str],
        refusal: str,
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = add(series, kind, clip if kind == "footage" else tone, *more)

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before

    def test_a_wrong_sha_is_refused_and_the_right_one_accepted(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        wrong = "0" * 64
        before = bible_path.read_bytes()

        status, _, err = add(
            series, "sounds", tone, "--id", "gull", "--kind", "sfx", "--sha256", wrong
        )

        assert status == EXIT_USAGE
        assert f"has the sha256 {sha_of(tone)}, not the {wrong} that was given" in err
        assert bible_path.read_bytes() == before

        status, _, _ = add(
            series, "sounds", tone, "--id", "gull", "--kind", "sfx", "--sha256", sha_of(tone)
        )
        assert status == EXIT_OK

    def test_a_file_that_is_not_media_is_refused(
        self, bible_path: Path, series: str, library: Path
    ) -> None:
        junk = library / "junk.wav"
        junk.write_bytes(b"not a sound")

        status, _, err = add(series, "sounds", junk, "--id", "junk", "--kind", "sfx")

        assert status == EXIT_USAGE
        assert "the sound" in err
        assert "cannot be read by ffprobe" in err

    def test_a_missing_file_is_refused(self, series: str, library: Path) -> None:
        status, _, err = add(series, "sounds", library / "gone.wav", "--id", "g", "--kind", "sfx")

        assert status == EXIT_USAGE
        assert "gone.wav" in err

    def test_footage_that_is_a_still_is_refused(self, series: str, logo: Path) -> None:
        status, _, err = add(series, "footage", logo, "--id", "still")

        assert status == EXIT_USAGE
        assert "it is not a moving picture" in err

    @pytest.mark.parametrize(
        ("more", "refusal"),
        [
            (["--size", "1080x1920"], "needs at least one --field"),
            (["--field", "name"], "needs --size as WIDTHxHEIGHT"),
            (["--field", "name", "--size", "big"], "needs --size as WIDTHxHEIGHT"),
        ],
    )
    def test_a_title_template_needs_its_slots_and_its_frame(
        self, series: str, library: Path, more: list[str], refusal: str
    ) -> None:
        template = library / "lower.setting"
        template.write_text("{ }", encoding="utf-8")

        status, _, err = add(
            series, "graphics", template, "--id", "lower", "--kind", "title_template", *more
        )

        assert status == EXIT_USAGE
        assert refusal in err

    def test_a_logo_has_no_text_slot(self, series: str, logo: Path) -> None:
        status, _, err = add(
            series, "graphics", logo, "--id", "mark", "--kind", "logo", "--field", "name"
        )

        assert status == EXIT_USAGE
        assert "a logo is measured and has no text slot" in err

    def test_a_voice_kept_as_an_approved_line_alone_needs_no_embedding(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        status, _, _ = add_voice(
            series,
            *("--id", "vera-line", "--character", "vera", "--profile", "eleven_v3"),
            *("--origin", "preset"),
            *("--reference-line", tone),
        )

        assert status == EXIT_OK
        entry = read(bible_path)["library"]["voices"][-1]
        assert "embedding" not in entry
        assert entry["reference_line"]["sha256"] == sha_of(tone)
        assert "--embedding" not in read(bible_path)["log"][-1]["command"]

    def test_a_voice_records_its_origin(self, bible_path: Path, series: str, tone: Path) -> None:
        add_voice(
            series,
            *("--id", "vera-line", "--character", "vera", "--profile", "eleven_v3"),
            *("--origin", "preset", "--reference-line", tone),
        )

        entry = read(bible_path)["library"]["voices"][-1]
        assert entry["origin"] == "preset"
        assert "--origin preset" in read(bible_path)["log"][-1]["command"]

    def test_a_clone_of_a_character_with_no_person_is_refused_and_the_bible_stays(
        self, bible_path: Path, series: str, tone: Path
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = add_voice(
            series,
            *("--id", "vera-clone", "--character", "vera", "--profile", "qwen3_tts"),
            *("--origin", "cloned", "--reference-line", tone),
        )

        assert status == EXIT_USAGE
        assert "origin is cloned, and vera carries no person" in err
        assert bible_path.read_bytes() == before

    def test_a_clone_of_a_character_with_a_person_is_recorded(
        self, write_series: WriteSeries, tmp_path: Path, tone: Path
    ) -> None:
        path = write_series(example_bible("footage"), folder="footage-series")

        status, out, _ = add_voice(
            str(path.parents[1]),
            *("--id", "athlete-clone", "--character", "athlete", "--profile", "qwen3_tts"),
            *("--origin", "cloned", "--embedding", tone),
        )

        assert status == EXIT_OK
        assert out.endswith("athlete, qwen3_tts, cloned\n")

    def test_an_origin_is_required(
        self, series: str, tone: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            add_voice(
                series,
                *("--id", "x", "--character", "vera", "--profile", "p", "--reference-line", tone),
            )

        assert "--origin" in capsys.readouterr().err

    def test_a_voice_with_no_file_is_refused(self, bible_path: Path, series: str) -> None:
        before = bible_path.read_bytes()

        status, _, err = add_voice(
            series,
            *(
                "--id",
                "mute",
                "--character",
                "noor",
                "--profile",
                "qwen3_tts",
                "--origin",
                "designed",
            ),
        )

        assert status == EXIT_USAGE
        assert "a voice needs --embedding or --reference-line" in err
        assert bible_path.read_bytes() == before

    def test_a_voice_of_nobody_in_the_cast_is_refused(self, series: str, library: Path) -> None:
        embedding = library / "ghost.safetensors"
        embedding.write_bytes(b"x")

        status, _, err = add_voice(
            series,
            *("--id", "ghost-voice", "--character", "ghost", "--profile", "qwen3_tts"),
            *("--origin", "designed"),
            *("--embedding", embedding),
        )

        assert status == EXIT_USAGE
        assert "names no character: 'ghost'" in err

    def test_a_reference_line_without_sound_is_refused(
        self, series: str, library: Path, logo: Path
    ) -> None:
        embedding = library / "noor.safetensors"
        embedding.write_bytes(b"x")

        status, _, err = add_voice(
            series,
            *("--id", "noor-voice", "--character", "noor", "--profile", "qwen3_tts"),
            *("--origin", "designed"),
            *("--embedding", embedding, "--reference-line", logo),
        )

        assert status == EXIT_USAGE
        assert "the reference line" in err
        assert "it has no sound" in err

    def test_the_owners_words_are_required(self, series: str, tone: Path) -> None:
        status, _, err = run(
            "library", "add", "sounds", str(tone), "--id", "g", "--kind", "sfx", "--words", " ",
            "--series", series,
        )  # fmt: skip

        assert status == EXIT_USAGE
        assert "the owner's words are empty" in err
