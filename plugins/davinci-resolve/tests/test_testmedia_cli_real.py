"""dvr-testmedia run for real: ffmpeg renders, and the files are judged by a second reader."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from dvrkit import testmedia_cli
from dvrkit.strict_json import loads_strict
from dvrkit.testmedia_cli import PROG, Workshop, main
from dvrkit.testmedia_dataset import DatasetWriter
from dvrkit.testmedia_kinds import kind_names
from dvrkit.testmedia_maker import ClipMaker
from dvrkit.testmedia_sheet import SheetMaker
from PIL import Image
from testmedia_cli_docs import Outcome, refusal
from testmedia_docs import PROGRAM_TIMEOUT_S, Probed, leftovers, probe_clip, requires_render

BIN = Path(__file__).resolve().parents[1] / "bin"
HOSTILE_NAMES = [
    "it's [a];b,c.mp4",
    "100% %{n} 'x'.mp4",
    "ünï cödé клип.mp4",
    "back\\slash.mp4",
    "colon:equals=sign.mp4",
    "new\nline.mp4",
]


class NarrowerPicture:
    """Runs the real programs, but ffprobe reports every picture one pixel narrower than it is."""

    def __call__(
        self, argv: Sequence[str], *, capture_output: bool, timeout: float, check: bool
    ) -> subprocess.CompletedProcess[bytes]:
        done = subprocess.run(argv, capture_output=capture_output, timeout=timeout, check=check)
        if argv[0] != "ffprobe":
            return done
        document = json.loads(done.stdout)
        document["streams"][0]["width"] -= 1
        return subprocess.CompletedProcess(
            done.args, done.returncode, json.dumps(document).encode(), done.stderr
        )


@pytest.fixture(autouse=True)
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Keeps the real logging set-up out of these runs."""
    calls: list[bool] = []
    monkeypatch.setattr(testmedia_cli, "configure_logging", calls.append)
    return calls


def run(
    capsys: pytest.CaptureFixture[str], *argv: str, workshop: Workshop | None = None
) -> Outcome:
    code = main(list(argv), workshop)
    shown = capsys.readouterr()
    return Outcome(code, shown.out, shown.err)


def run_script(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(BIN / "dvr-testmedia"), *argv],
        capture_output=True,
        text=True,
        timeout=PROGRAM_TIMEOUT_S,
        check=False,
    )


def sha256_of_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def claimed_audio(claims: dict[str, Any]) -> tuple[int, int] | None:
    audio = claims["audio"]
    return None if audio is None else (audio["sample_rate"], audio["channels"])


def measured_audio(probed: Probed) -> tuple[int, int] | None:
    audio = probed.audio
    return None if audio is None else (int(audio["sample_rate"]), audio["channels"])


@requires_render
class TestClip:
    def test_the_result_describes_the_file_that_is_on_disk(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "a.mp4"

        outcome = run(capsys, "clip", "drift", "--scale", "small", "--json", "--out", str(target))

        document = outcome.document()
        assert (outcome.code, outcome.err) == (0, "")
        assert document["path"] == str(target)
        assert document["size"] == target.stat().st_size
        assert document["sha256"] == sha256_of_file(target)
        assert leftovers(tmp_path) == ["a.mp4"]

    @pytest.mark.parametrize("kind", kind_names())
    def test_the_claims_printed_for_a_kind_are_true_of_its_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
    ) -> None:
        target = tmp_path / "a.mp4"
        claims = run(
            capsys, "clip", kind, "--scale", "small", "--json", "--out", str(target)
        ).document()["claims"]

        probed = probe_clip(target)
        video = claims["video"]
        assert (
            probed.video["codec_name"],
            probed.video["width"],
            probed.video["height"],
            probed.video["pix_fmt"],
            probed.video["r_frame_rate"],
        ) == (
            video["codec"],
            video["width"],
            video["height"],
            video["pix_fmt"],
            video["r_frame_rate"],
        )
        assert measured_audio(probed) == claimed_audio(claims)
        assert (int(probed.video["nb_read_frames"]) == video["frames"]) is claims["decodes_fully"]

    def test_a_second_clip_over_the_same_name_is_refused_and_the_first_stays_as_it_was(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "a.mp4"
        run(capsys, "clip", "drift", "--scale", "small", "--out", str(target))
        first = target.read_bytes()

        outcome = run(capsys, "clip", "silent", "--scale", "small", "--out", str(target))

        assert outcome == refusal(f"refusing to overwrite {target}")
        assert target.read_bytes() == first
        assert leftovers(tmp_path) == ["a.mp4"]

    @pytest.mark.parametrize("name", HOSTILE_NAMES, ids=range(len(HOSTILE_NAMES)))
    def test_a_name_full_of_special_characters_is_made_as_asked(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
    ) -> None:
        outcome = run(
            capsys, "clip", "plain-24n1", "--scale", "small", "--out", str(tmp_path / name)
        )

        assert (outcome.code, outcome.err) == (0, "")
        assert leftovers(tmp_path) == [name]
        assert probe_clip(tmp_path / name).returncode == 0

    def test_a_name_that_looks_like_an_option_is_made_in_the_current_folder(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)

        outcome = run(capsys, "clip", "plain-24n1", "--scale", "small", "--out=-dash.mp4")

        assert outcome.code == 0
        assert leftovers(tmp_path) == ["-dash.mp4"]

    def test_a_picture_that_is_not_what_the_kind_claims_ends_with_status_one_and_no_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "a.mp4"
        workshop = Workshop(ClipMaker(run=NarrowerPicture()), DatasetWriter(), SheetMaker())

        outcome = run(
            capsys, "clip", "drift", "--scale", "small", "--out", str(target), workshop=workshop
        )

        assert outcome == Outcome(
            1, "", f"{PROG}: a.mp4 (drift) breaks its claims: width is 143, expected 144\n"
        )
        assert leftovers(tmp_path) == []


@requires_render
class TestDatasetAndSheet:
    def test_the_listing_is_what_is_on_disk(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder = tmp_path / "set"

        document = run(
            capsys, "dataset", "ai-batch", "--scale", "small", "--json", "--out", str(folder)
        ).document()

        files = document["files"]
        assert leftovers(folder) == sorted(file["name"] for file in files)
        assert all((folder / file["name"]).stat().st_size == file["size"] for file in files)
        assert document["size"] == sum(file["size"] for file in files)

    def test_a_dataset_that_is_there_is_refused_and_left_as_it_was(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder = tmp_path / "set"
        run(capsys, "dataset", "footage", "--scale", "small", "--out", str(folder))
        before = {name: (folder / name).read_bytes() for name in leftovers(folder)}

        outcome = run(capsys, "dataset", "footage", "--scale", "small", "--out", str(folder))

        assert outcome == refusal(f"refusing to overwrite {folder}")
        assert {name: (folder / name).read_bytes() for name in leftovers(folder)} == before

    def test_a_picture_that_is_not_what_the_kind_claims_leaves_no_dataset_folder_behind(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        writer = DatasetWriter(ClipMaker(run=NarrowerPicture()))
        workshop = Workshop(ClipMaker(), writer, SheetMaker())

        outcome = run(
            capsys,
            "dataset",
            "footage",
            "--scale",
            "small",
            "--out",
            str(tmp_path / "set"),
            workshop=workshop,
        )

        assert outcome.code == 1
        assert outcome.err.startswith(f"{PROG}: cam_a01.mp4 (footage-like) breaks its claims: ")
        assert leftovers(tmp_path) == []

    def test_the_sheet_of_a_dataset_is_a_picture_of_the_size_it_says(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder, sheet = tmp_path / "set", tmp_path / "sheet.png"
        run(capsys, "dataset", "ai-batch", "--scale", "small", "--out", str(folder))

        document = run(capsys, "sheet", str(folder), "--out", str(sheet), "--json").document()

        with Image.open(sheet) as picture:
            assert picture.size == (document["width"], document["height"])
        assert document["tiles"] == sorted(path.name for path in folder.glob("*.mp4"))
        assert document["sha256"] == sha256_of_file(sheet)
        assert document["size"] == sheet.stat().st_size

    def test_a_sheet_over_a_file_that_is_there_is_refused_and_the_file_stays(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        folder, sheet = tmp_path / "set", tmp_path / "sheet.png"
        run(capsys, "dataset", "footage", "--scale", "small", "--out", str(folder))
        sheet.write_bytes(b"mine")

        outcome = run(capsys, "sheet", str(folder), "--out", str(sheet))

        assert outcome == refusal(f"refusing to overwrite {sheet}")
        assert sheet.read_bytes() == b"mine"


@requires_render
class TestThroughTheScript:
    """The wrapper in bin/, which is how a skill starts the tool."""

    def test_a_clip_is_made_and_the_result_is_clean_json(self, tmp_path: Path) -> None:
        target = tmp_path / "a.mp4"

        done = run_script("clip", "drift", "--scale", "small", "--json", "--out", str(target))

        document = loads_strict(done.stdout)
        assert isinstance(document, dict)
        assert (done.returncode, done.stderr) == (0, "")
        assert document["sha256"] == sha256_of_file(target)

    def test_verbose_logs_to_standard_error_and_leaves_the_result_alone(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "a.mp4"

        done = run_script("-v", "clip", "drift", "--scale", "small", "--json", "--out", str(target))

        document = loads_strict(done.stdout)
        assert isinstance(document, dict)
        assert document["ok"] is True
        assert done.stderr.splitlines()[0] == "INFO dvrkit.testmedia_cli: running clip"
        assert "INFO dvrkit.testmedia_maker: making a.mp4 as drift, small" in done.stderr

    def test_a_refusal_ends_with_status_two_and_the_reason(self, tmp_path: Path) -> None:
        taken = tmp_path / "a.mp4"
        taken.write_bytes(b"mine")

        done = run_script("clip", "drift", "--out", str(taken))

        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr == f"{PROG}: refusing to overwrite {taken}\n"
        assert taken.read_bytes() == b"mine"

    def test_a_mistake_in_the_arguments_ends_with_status_two_and_the_usage(self) -> None:
        done = run_script("clip", "drift")

        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr.startswith(f"usage: {PROG} clip ")
        assert "the following arguments are required: --out" in done.stderr
