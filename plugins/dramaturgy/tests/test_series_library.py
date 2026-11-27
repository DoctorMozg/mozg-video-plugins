"""The library records: plates, the look, the intro and the outro, each hashed on the owner's
words; a plate's state must exist and its parent is an earlier plate of the same subject."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cut_docs import lavfi_clip
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.series_handbook import HANDBOOK_FILE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 11, 0, tzinfo=UTC)
WORDS = "Keep this one for the series."


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = build_command_line(now=lambda: NOW, only="series").run(["series", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def series(bible_path: Path) -> str:
    return str(bible_path.parents[1])


@pytest.fixture
def picture(bible_path: Path) -> Path:
    path = bible_path.parents[1] / "library" / "plates" / "noor" / "oilskin" / "profile.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"noor in the oilskin, in profile")
    return path


def add_plate(series: str, picture: Path, *more: str) -> tuple[int, str, str]:
    return run(
        "plates",
        "add",
        str(picture),
        "--view",
        "profile",
        "--words",
        WORDS,
        "--series",
        series,
        *more,
    )


class TestPlates:
    def test_a_plate_is_recorded_hashed_and_shown_in_the_handbook(
        self, bible_path: Path, series: str, picture: Path
    ) -> None:
        status, out, _ = add_plate(
            series,
            picture,
            "--subject",
            "noor",
            "--state",
            "oilskin",
            "--parent",
            "noor-oilskin-front",
            "--made-by",
            "plan last-ferry-e03, request n2",
        )

        assert status == EXIT_OK
        assert out == (
            "recorded the plate noor-oilskin-profile: noor in oilskin, profile, edited from "
            "noor-oilskin-front\n"
        )
        bible = read(bible_path)
        assert bible["library"]["plates"][-1] == {
            "id": "noor-oilskin-profile",
            "subject": "noor",
            "state": "oilskin",
            "view": "profile",
            "file": "../library/plates/noor/oilskin/profile.png",
            "sha256": hashlib.sha256(picture.read_bytes()).hexdigest(),
            "parent_plate": "noor-oilskin-front",
            "made_by": "plan last-ferry-e03, request n2",
        }
        assert bible["log"][-1]["words"] == WORDS
        handbook = (bible_path.parent / HANDBOOK_FILE).read_text(encoding="utf-8")
        assert "noor-oilskin-profile" in handbook
        assert "../library/plates/noor/oilskin/profile.png" in handbook

    @pytest.mark.parametrize(
        ("more", "refusal"),
        [
            (
                ["--subject", "noor", "--state", "oilskin", "--parent", "bo-base-front"],
                "parent_plate names 'bo-base-front', a plate of bo, not of noor",
            ),
            (
                ["--subject", "noor", "--state", "base", "--parent", "noor-oilskin-front"],
                "the parent noor-oilskin-front shows oilskin from day 2 · 2, after base starts on "
                "day 1; a parent is an earlier plate of the subject",
            ),
            (
                ["--subject", "noor", "--state", "oilskin", "--parent", "nobody-front"],
                "parent_plate names no plate: 'nobody-front'",
            ),
            (
                ["--subject", "noor", "--state", "soaked"],
                "noor has no state 'soaked'; its states: base, oilskin",
            ),
            (
                ["--subject", "mara", "--state", "base"],
                "last-ferry has no character, place or prop 'mara' to record a plate of",
            ),
        ],
        ids=["parent-of-another-subject", "later-parent", "unknown-parent", "state", "subject"],
    )
    def test_a_plate_that_cannot_hold_is_refused_and_the_bible_stays(
        self, bible_path: Path, series: str, picture: Path, more: list[str], refusal: str
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = add_plate(series, picture, *more)

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before

    def test_a_view_of_a_place_is_recorded_with_its_side_size_angle_and_target(
        self, bible_path: Path, series: str, picture: Path
    ) -> None:
        status, out, _ = run(
            "plates",
            "add",
            str(picture),
            "--subject",
            "deck",
            "--state",
            "base",
            "--view",
            "reverse",
            "--parent",
            "deck-base-wide",
            "--side",
            "b",
            "--size",
            "medium",
            "--angle",
            "low",
            "--faces",
            "the crates by the rail",
            "--words",
            WORDS,
            "--series",
            series,
        )

        assert status == EXIT_OK
        assert out.startswith("recorded the plate deck-base-reverse: deck in base, reverse")
        assert read(bible_path)["library"]["plates"][-1]["place_view"] == {
            "side": "b",
            "size": "medium",
            "angle": "low",
            "faces": "the crates by the rail",
        }

    @pytest.mark.parametrize(
        "given",
        [
            pytest.param(["--side", "a"], id="only a side"),
            pytest.param(["--side", "a", "--size", "wide", "--angle", "eye"], id="no target"),
        ],
    )
    def test_a_view_needs_all_four_words_or_none(
        self, bible_path: Path, series: str, picture: Path, given: list[str]
    ) -> None:
        before = bible_path.read_bytes()

        status, _, err = add_plate(series, picture, "--subject", "deck", "--state", "base", *given)

        assert status == EXIT_USAGE
        assert "a view of a place needs --side, --size, --angle and --faces together" in err
        assert bible_path.read_bytes() == before

    def test_a_view_of_a_character_is_refused(
        self, bible_path: Path, series: str, picture: Path
    ) -> None:
        status, _, err = add_plate(
            series,
            picture,
            "--subject",
            "noor",
            "--state",
            "oilskin",
            "--side",
            "a",
            "--size",
            "wide",
            "--angle",
            "eye",
            "--faces",
            "the rail",
        )

        assert status == EXIT_USAGE
        assert "noor is not a place; only a plate of a place has a view with a side" in err

    def test_a_prop_that_lists_no_state_has_a_plate_of_its_base(
        self, bible_path: Path, series: str, picture: Path
    ) -> None:
        status, out, _ = add_plate(series, picture, "--subject", "letter", "--state", "base")

        assert status == EXIT_OK
        assert out.startswith("recorded the plate letter-base-profile: letter in base, profile")
        assert read(bible_path)["library"]["plates"][-1]["state"] == "base"

    def test_a_prop_that_lists_no_state_is_told_the_one_it_has(
        self, bible_path: Path, series: str, picture: Path
    ) -> None:
        status, _, err = add_plate(series, picture, "--subject", "letter", "--state", "wet")

        assert status == EXIT_USAGE
        assert "letter has no state 'wet'; its states: base" in err

    def test_a_plate_is_made_once(self, series: str, picture: Path) -> None:
        status, _, err = run(
            "plates",
            "add",
            str(picture),
            "--subject",
            "noor",
            "--state",
            "base",
            "--view",
            "front",
            "--words",
            WORDS,
            "--series",
            series,
        )

        assert status == EXIT_USAGE
        assert "the library has a plate noor-base-front already" in err

    def test_a_missing_file_is_refused(self, series: str, tmp_path: Path) -> None:
        status, _, err = add_plate(
            series, tmp_path / "gone.png", "--subject", "noor", "--state", "oilskin"
        )

        assert status == EXIT_USAGE
        assert "gone.png" in err


class TestLookAndClips:
    def test_a_look_is_recorded_and_a_second_replaces_it(
        self, bible_path: Path, series: str
    ) -> None:
        folder = bible_path.parents[1] / "library" / "look"
        folder.mkdir(parents=True)
        (folder / "night.cube").write_text("LUT_3D_SIZE 2\n", encoding="utf-8")
        (folder / "night-v2.cube").write_text("LUT_3D_SIZE 3\n", encoding="utf-8")
        look = ["--kind", "lut", "--words", WORDS, "--series", series]

        first = run("look", "add", str(folder / "night.cube"), *look)
        second = run("look", "add", str(folder / "night-v2.cube"), *look)

        assert first == (EXIT_OK, "recorded the look: ../library/look/night.cube (lut)\n", "")
        assert second[1] == (
            "recorded the look: ../library/look/night-v2.cube (lut); it replaces "
            "../library/look/night.cube\n"
        )
        assert read(bible_path)["library"]["look"] == {
            "file": "../library/look/night-v2.cube",
            "sha256": hashlib.sha256(b"LUT_3D_SIZE 3\n").hexdigest(),
            "kind": "lut",
        }

    def test_an_intro_is_recorded_with_the_length_ffprobe_reads(
        self, bible_path: Path, series: str
    ) -> None:
        clip = lavfi_clip(bible_path.parents[1] / "intro.mp4")

        status, out, _ = run("intro", "add", str(clip), "--words", WORDS, "--series", series)

        assert status == EXIT_OK
        assert out == "recorded the intro: ../intro.mp4, 1 s\n"
        intro = read(bible_path)["library"]["intro"]
        assert intro["length_s"] == pytest.approx(1.0, abs=0.05)
        assert intro["sha256"] == hashlib.sha256(clip.read_bytes()).hexdigest()
        assert read(bible_path)["log"][-1]["command"] == "dramakit series intro add " + str(clip)

    def test_an_outro_that_is_no_media_is_refused(self, bible_path: Path, series: str) -> None:
        text = bible_path.parents[1] / "outro.mp4"
        text.write_text("not a clip", encoding="utf-8")
        before = bible_path.read_bytes()

        status, _, err = run("outro", "add", str(text), "--words", WORDS, "--series", series)

        assert status == EXIT_USAGE
        assert f"the outro {text} has no length to record" in err
        assert bible_path.read_bytes() == before
